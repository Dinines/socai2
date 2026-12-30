"""Optional historical references for selected members of one frozen investigation."""

import os
from math import isfinite
from uuid import UUID

import httpx
from sqlalchemy.exc import SQLAlchemyError

from app.core.airgap import AirgapViolation

from . import investigation_alert_reference as references
from . import knowledge_config, knowledge_history, knowledge_source
from .baseline_context import Context
from .baseline_optional_sources import SourceUnavailable
from .baseline_store import digest
from .knowledge_applicability import normalize


def _observations(card, applicability, profile):
    """Pick comparable leaves from history cards that can contain whole objects."""
    observations = []
    for name in applicability["matched"]:
        facet = profile.applicability.facets[name]
        for path in facet.paths:
            if (
                profile.history.source == references.MODE
                and path not in references.OBSERVATIONS
            ):
                continue
            for saved in card["observations"]:
                root = saved["source_path"]
                if path == root:
                    value = saved["value"]
                elif path.startswith(root + "."):
                    value = knowledge_config.at(saved["value"], path[len(root) + 1 :])
                else:
                    continue
                if normalize(value, facet) in applicability["query_facets"][name]:
                    field = {"field": name, "value": value}
                    if field not in observations:
                        observations.append(field)
    return observations


def _reference(row, key, profile):
    record = row["record"]
    card = record["history"]
    if (
        row["purpose"] != knowledge_history.PURPOSE
        or row["query_alert_ids"] != key["alert_ids"]
        or card["source_version_state"] != "current"
        or not knowledge_history.in_scope(card, key["filters"])
        or row["applicability"]["state"] != "applicable"
    ):
        raise SourceUnavailable("history_hit_outside_scope")
    score = row["similarity"]
    if type(score) not in (int, float) or not isfinite(score):
        raise SourceUnavailable("knowledge_vector_response_invalid")
    observations = _observations(card, row["applicability"], profile)
    if "network_observation" in row:
        observations.append(row["network_observation"])
    view = {
        "role": "historical_reference",
        "event_time": card["event"]["event_time"],
        "observations": observations,
    }
    for kind in ("triage", "feedback"):
        if card["assessment_usability"].get(kind) == "usable_saved_judgment":
            assessment = record[kind]
            view[kind] = {
                "verdict": assessment["verdict"],
                "rationale": assessment["rationale"],
            }
    if not observations or not ("triage" in view or "feedback" in view):
        raise SourceUnavailable("history_reference_incomplete")
    return {
        "alert_ids": key["alert_ids"],
        "reference": {
            "document_id": row["record_id"],
            "purpose":row["purpose"],
            **({"binding":row["binding"]} if "binding" in row else {}),
            "content_sha256": row["content_sha256"],
            **(
                {
                    "source_mode": references.MODE,
                    "limitations": knowledge_history.LIMITATIONS,
                }
                if row.get("source_mode") == references.MODE
                else {}
            ),
            "source": card["source"],
            "similarity": score,
            "matches": [
                {
                    "alert_ids": key["alert_ids"],
                    "similarity": score,
                    "facets": (
                        sorted(key["facets"])
                        if "network_observation" in row
                        else row["applicability"]["matched"]
                    ),
                }
            ],
        },
        "view": view,
    }


def _collect(items, item):
    ref = item["reference"]
    # Different selectors can match different leaves of one card. Merge only
    # when exactly the same projected observations apply to each member.
    identity = (ref["document_id"], ref["content_sha256"], digest(item["view"]))
    prior = items.setdefault(identity, item)
    if prior is item:
        return
    prior["alert_ids"] = sorted(set(prior["alert_ids"]) | set(item["alert_ids"]))
    previous = prior["reference"]
    previous["matches"].extend(ref["matches"])
    previous["similarity"] = max(previous["similarity"], ref["similarity"])


async def recall_history(
    service,
    tenant_id: UUID,
    context: Context,
    materials: dict[str, dict],
    member_ids: set[str],
) -> dict:
    """Choose one history source for all selectors, including their fingerprint checks."""
    gaps = []
    items = {}
    result = {"status": "not_queried", "items": [], "gaps": gaps}
    path = os.environ.get("SOCAI2_INVESTIGATION_HISTORY_PROFILE")
    if path is None:
        gaps.append({"reason": "knowledge_profile_missing"})
        return result
    try:
        profile, fingerprint = knowledge_config.load(profile_path=path)
    except SourceUnavailable:
        result["status"] = "failed"
        gaps.append({"reason": "knowledge_profile_missing_or_invalid"})
        return result
    result["profile_sha256"] = fingerprint
    if not profile.history or knowledge_history.PURPOSE not in profile.purposes:
        gaps.append({"reason": "history_purpose_unavailable"})
        return result
    if context.scope.window_start is None:
        gaps.append({"reason": "history_window_not_defined"})
        return result
    alerts = {
        aid: context.alerts[aid]
        for aid in member_ids
        if aid in context.alerts and aid in materials
    }
    manifest = None
    try:
        if profile.history.source == references.MODE:
            result["source_mode"] = references.MODE
            if schedule_path := os.environ.get("SOCAI2_INVESTIGATION_HISTORY_SCHEDULE"):
                from .investigation_history_jobs import selected_manifest

                manifest = selected_manifest(schedule_path)
            else:
                manifest = references.load_manifest()
            manifest.authorized(tenant_id, profile, fingerprint)
            result["manifest_sha256"] = digest(manifest.model_dump(mode="json"))
            keys = references.selectors(
                {aid: materials[aid] for aid in alerts},
                context.scope.window_start,
                profile,
                gaps,
            )
        else:
            if references.MANIFEST in os.environ or "SOCAI2_INVESTIGATION_HISTORY_SCHEDULE" in os.environ:
                raise SourceUnavailable("history_manifest_mismatch")
            scoped = context.model_copy(update={"alerts": alerts})
            purpose = knowledge_history.PURPOSE
            history_only = profile.model_copy(
                update={"purposes": {purpose: profile.purposes[purpose]}}
            )
            keys = knowledge_config.selectors(scoped, materials, history_only)
    except SourceUnavailable as exc:
        result["status"] = "failed"
        gaps.append({"reason": str(exc)})
        return result
    except (KeyError, OverflowError, TypeError, ValueError):
        result["status"] = "failed"
        gaps.append({"reason": "history_selector_invalid"})
        return result
    missing = (
        member_ids
        - {aid for key in keys for aid in key["alert_ids"]}
        - {aid for gap in gaps for aid in gap.get("alert_ids", [])}
    )
    if missing or (not keys and not gaps):
        gaps.append({"reason": "history_topic_missing", "alert_ids": sorted(missing)})
    if not keys:
        return result
    result.update(tenant_id=str(tenant_id), case_id=str(context.case_id),
                  source_mode=profile.history.source, as_of=context.captured_at.isoformat())
    budget = profile.topics.max_queries
    for key in keys[budget:]:
        gaps.append({"reason": "knowledge_query_budget", "alert_ids": key["alert_ids"]})
    completed, unknown = 0, False
    # A failed selector should not discard a successful lookup for another member.
    excluded = sorted(context.alerts)
    for key in keys[:budget]:
        key["filters"]["exclude_alert_ids"] = excluded
        key["profile_sha256"] = fingerprint
        key["as_of"] = result["as_of"]
        try:
            if manifest is not None:
                rows, receipt = await references.query(
                    service, tenant_id, key, path, manifest
                )
            else:
                rows, _, metadata = await knowledge_source.query(
                    service,
                    tenant_id,
                    {"parameters": {"selectors": [key], "as_of":result["as_of"]}},
                    history_profile_path=path,
                )
                receipt = metadata["queries"][0]
            refs = []
            for row in rows:
                try:
                    refs.append(_reference(row, key, profile))
                except SourceUnavailable as exc:
                    gaps.append({"reason":str(exc),"alert_ids":key["alert_ids"]})
        except (httpx.TransportError, TimeoutError):
            unknown = True
            gaps.append(
                {"reason": "history_result_unknown", "alert_ids": key["alert_ids"]}
            )
            continue
        except SourceUnavailable as exc:
            gaps.append({"reason": str(exc), "alert_ids": key["alert_ids"]})
            continue
        except (
            AirgapViolation,
            SQLAlchemyError,
            TypeError,
            ValueError,
            OverflowError,
            KeyError,
            IndexError,
            AttributeError,
        ):
            gaps.append(
                {"reason": "history_query_failed", "alert_ids": key["alert_ids"]}
            )
            continue
        completed += 1
        if receipt["truncated"]:
            gaps.append(
                {"reason": "history_result_truncated", "alert_ids": key["alert_ids"]}
            )
        for candidate in receipt["candidates"]:
            reason = candidate.get("reason") or ""
            if (
                reason.startswith(("history_", "knowledge_"))
            ):
                gaps.append({"reason": reason, "alert_ids": key["alert_ids"]})
        for ref in refs:
            _collect(items, ref)
    if not completed:
        result["status"] = "unknown" if unknown else "failed"
    elif gaps:
        result["status"] = "partial"
    else:
        result["status"] = "matched" if items else "empty"
    result["items"] = list(items.values())
    return result


def _authorized(context, tenant, path):
    """Bind a frozen reference to the currently selected, independent source."""
    saved = context.history
    if (not path or not context.profile.use_history or str(tenant)!=saved.get("tenant_id")
            or str(context.case_id)!=saved.get("case_id")):
        raise SourceUnavailable("history_scope_changed")
    profile, fingerprint = knowledge_config.load(profile_path=path)
    if (fingerprint!=saved["profile_sha256"] or not profile.history
            or profile.history.source!=saved["source_mode"]):
        raise SourceUnavailable("history_source_changed")
    schedule_path = os.environ.get("SOCAI2_INVESTIGATION_HISTORY_SCHEDULE")
    if profile.history.source==references.MODE:
        if schedule_path:
            from .investigation_history_jobs import selected_manifest
            manifest = selected_manifest(schedule_path)
        else:
            manifest = references.load_manifest()
        if digest(manifest.model_dump(mode="json"))!=saved.get("manifest_sha256"):
            raise SourceUnavailable("history_manifest_changed")
        return profile,manifest.authorized(tenant,profile,fingerprint)
    if references.MANIFEST in os.environ or schedule_path or saved.get("manifest_sha256"):
        raise SourceUnavailable("history_source_changed")
    return profile,None


async def _available(store,context,profile,approved,ref,view):
    from . import knowledge_lifecycle as life

    tenant = store.tenant_id
    cutoff = life.instant(context.history["as_of"])
    if cutoff > context.captured_at or ref["purpose"]!=knowledge_history.PURPOSE:
        return False
    source = ref["source"]
    if approved is not None:
        allowed = approved.get(source["alert_id"])
        if not allowed or allowed.model_dump(mode="json")!=source:
            return False
    row = await knowledge_history.source_row(store.db,tenant,source["alert_id"])
    if not row or str(row["alert"]["tenant_id"])!=str(tenant):
        return False
    card = knowledge_history.card_from(row,profile)
    if (card["source"]!=source or str(knowledge_history.document_id(tenant,card))!=ref["document_id"]
            or any(row["alert"].get(f"latest_{k}_id")!=source[k+"_id"]
                   for k in ("triage","feedback","material"))):
        return False
    usability = knowledge_history.eligible_at(row,cutoff)
    for key in ("triage","feedback"):
        if key in view and (usability[key]!="usable_saved_judgment" or
                            view[key]!={k:card[key][k] for k in ("verdict","rationale")}):
            return False
    if approved is not None:
        return ref.get("source_mode")==references.MODE and digest(card)==ref["content_sha256"]
    doc = (await life.documents(store.db,tenant,[UUID(ref["document_id"])] )).get(ref["document_id"])
    return not life.unavailable(doc,tenant,cutoff) and (
        knowledge_config.content_hash(doc)==ref["content_sha256"]
        and knowledge_history.parse(doc,profile)==card
        and life.binding(doc,context.history["profile_sha256"],ref["purpose"],cutoff)==ref["binding"]
    )


async def current_history(store,context,question=None):
    """No external calls. Deferred and other-question hits cannot invalidate this candidate."""
    try:
        items = [item for packet in context.packets for item in packet.view.get("history",[])
                 if question is None or item["question"]==question]
        if not items:
            return True
        profile,approved = _authorized(context,store.tenant_id,os.environ.get(references.PROFILE))
        verified = set()
        for item in items:
            src = context.sources[item["ref"]]
            alias = item["question"]
            owner = context.sources[alias]
            index = src["history_index"]
            match = context.history["items"][index]
            if (type(index) is not int or index<0 or src["question"]!=alias
                    or src["bound_question_id"]!=owner["question_id"]
                    or src["bound_question_version"]!=owner["version"]
                    or src["reference_sha256"]!=digest(match)
                    or not set(src["matched_alert_ids"])<=set(owner["scope"]["alert_ids"])
                    or not set(src["matched_alert_ids"])<=set(match["alert_ids"])
                    or {k:v for k,v in item.items() if k not in {"ref","alerts","question"}}!=match["view"]):
                return False
            if index not in verified and not await _available(
                    store,context,profile,approved,match["reference"],match["view"]):
                return False
            verified.add(index)
        return True
    except (SourceUnavailable,KeyError,IndexError,TypeError,ValueError,OverflowError):
        return False
