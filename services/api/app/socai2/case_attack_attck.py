"""Display the original alert's ATT&CK context separately from Case observations."""

from uuid import UUID

from sqlalchemy import select

from .alert_attck import (
    BEHAVIOR_ROLES,
    CATALOG_VERSION,
    AlertAttckMapping,
    catalog,
)
from .alert_basic_contract import raw_field_role
from .baseline_store import F, digest, encoded
from .case_attack_chain import ChainAttckMapping


def _selected(member):
    alert, material, triage = member.alert, member.material, member.triage
    if (
        not material
        or material.get("material_state") != "complete"
        or not triage
        or member.triage_usable is not True
        or member.triage_freshness != "current"
        or member.triage_run_state != "completed"
        or triage.get("kind") != "triage"
        or triage.get("id") != alert.get("latest_triage_id")
        or triage.get("alert_id") != alert.get("id")
        or triage.get("input_material_id") != material.get("id")
        or alert.get("latest_material_id") != material.get("id")
    ):
        return None
    try:
        return (
            UUID(alert["latest_explanation_id"]),
            UUID(alert["id"]),
            UUID(triage["source_run_id"]),
        )
    except (TypeError, ValueError, KeyError, AttributeError):
        return None


async def frozen_explanations(store, context):
    # C1 captured all three identities. Never follow the alert's live pointer.
    targets = {key for member in context.alerts.values() if (key := _selected(member))}
    if not targets:
        return {}
    rows = (
        await store.db.execute(
            select(
                F.c.id,
                F.c.alert_id,
                F.c.run_id,
                F.c.content_json,
                F.c.sha256,
                F.c.size_bytes,
            ).where(
                *store.where(
                    F,
                    F.c.id.in_([key[0] for key in targets]),
                    F.c.kind == "alert_explanation",
                    F.c.material_state == "complete",
                    F.c.blob_ref.is_(None),
                )
            )
        )
    ).mappings()
    result = {}
    for row in rows:
        key = (row["id"], row["alert_id"], row["run_id"])
        body = row["content_json"]
        if (
            key in targets
            and isinstance(body, dict)
            and body.get("attck_catalog_version") == CATALOG_VERSION
            and isinstance(body.get("attck_mappings"), list)
            and digest(body) == row["sha256"]
            and len(encoded(body)) == row["size_bytes"]
        ):
            result[key] = body["attck_mappings"]
    return result


def _labels(member, explanations, taxonomy):
    material = member.material
    detection = material.get("detection")
    base = {
        "alert_id": member.alert["id"],
        "material_id": material["id"],
        "revision": material["revision"],
        "catalog_version": CATALOG_VERSION,
    }

    def entry(origin, identity, path, tactic, technique, run=None):
        name = taxonomy["tactics"].get(tactic)
        spec = taxonomy["techniques"].get(technique)
        if (
            (tactic is None and technique is None)
            or (tactic is not None and not name)
            or (technique is not None and not spec)
            or (tactic and spec and tactic not in spec["tactics"])
        ):
            return None
        return ChainAttckMapping(
            **base,
            origin=origin,
            source_id=identity,
            source_path=path,
            run_id=run,
            tactic_id=tactic,
            tactic_name=name,
            technique_id=technique,
            technique_name=spec["name"] if spec else None,
        )

    if isinstance(detection, dict):
        for category in ("tactics", "techniques"):
            codes = detection.get(category)
            if not isinstance(codes, list):
                continue
            seen = set()
            for index, code in enumerate(codes):
                if not isinstance(code, str) or code in seen:
                    continue
                seen.add(code)
                pair = (code, None) if category == "tactics" else (None, code)
                label = entry(
                    "detection",
                    material["id"],
                    f"$.detection.{category}.{index}",
                    *pair,
                )
                if label:
                    yield label
    key = _selected(member)
    if not key:
        return
    for index, value in enumerate(explanations.get(key, ())):
        try:
            mapping = AlertAttckMapping.model_validate(value)
        except ValueError:
            continue
        if any(
            ref.role not in BEHAVIOR_ROLES
            or ref.type != "alert_material" or str(ref.id) != material["id"]
            or not ref.source_path or raw_field_role(ref.source_path) != "observation"
            for ref in mapping.source_refs
        ):
            continue
        label = entry(
            "triage",
            key[0],
            f"$.attck_mappings.{index}",
            mapping.tactic_id,
            mapping.technique_id,
            key[2],
        )
        if label:
            yield label


def attach_mappings(process, context, explanations):
    try:
        taxonomy = catalog()
    except (OSError, ValueError):
        return
    if taxonomy.get("version") != CATALOG_VERSION:
        return
    for item in process.activities:
        seen = set()
        for ref in item.evidence:
            if not ref.alert_id or ref.alert_id in seen:
                continue
            member = context.alerts.get(str(ref.alert_id))
            material = member.material if member else None
            if (
                not material
                or material.get("material_state") != "complete"
                or member.alert.get("id") != str(ref.alert_id)
                or member.alert.get("latest_material_id") != material["id"]
                or (
                    ref.material_id
                    and (
                        str(ref.material_id) != material["id"]
                        or ref.revision != material["revision"]
                    )
                )
            ):
                continue
            seen.add(ref.alert_id)
            item.mappings.extend(_labels(member, explanations, taxonomy))
