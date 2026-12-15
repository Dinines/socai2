"""Optional historical references for selected members of one frozen investigation."""

import os
from math import isfinite
from uuid import UUID

import httpx
from app.core.airgap import AirgapViolation
from sqlalchemy.exc import SQLAlchemyError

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
    if path is None and not knowledge_config.configured():
        gaps.append({"reason": "knowledge_profile_missing"})
        return result
    try:
        profile, fingerprint = (
            knowledge_config.load()
            if path is None
            else knowledge_config.load(profile_path=path)
        )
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
            keys = references.selectors(
                {aid: materials[aid] for aid in alerts},
                context.scope.window_start,
                profile,
                gaps,
            )
        else:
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
    budget = profile.topics.max_queries
    for key in keys[budget:]:
        gaps.append({"reason": "knowledge_query_budget", "alert_ids": key["alert_ids"]})
    completed, unknown = 0, False
    # A failed selector should not discard a successful lookup for another member.
    excluded = sorted(context.alerts)
    for key in keys[:budget]:
        key["filters"]["exclude_alert_ids"] = excluded
        key["profile_sha256"] = fingerprint
        try:
            if manifest is not None:
                rows, receipt = await references.query(
                    service, tenant_id, key, path, manifest
                )
            else:
                rows, _, metadata = await knowledge_source.query(
                    service,
                    tenant_id,
                    {"parameters": {"selectors": [key]}},
                    history_profile_path=path,
                )
                receipt = metadata["queries"][0]
            refs = [_reference(row, key, profile) for row in rows]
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
                reason.startswith("history_")
                or reason == "knowledge_index_content_hash_mismatch"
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
