"""Compare only fields cited by a Case, without storing their values in memory."""

import re
from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import select

from app.models.socai2 import AlertMaterials

from .baseline_store import A, StoreError
from .case_data import material_role
from .investigation_memory_contracts import BoundField, RevisionField


def checked_leaf(row, path):
    # The registered pointer resolver accepts aliases for array offsets. Reject
    # those aliases so a withdrawn field cannot come back under a second name.
    value = row
    try:
        for part in path.split("/")[1:]:
            key = part.replace("~1", "/").replace("~0", "~")
            if isinstance(value, Mapping):
                value = value[key]
            elif isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]*", key):
                value = value[int(key)]
            else:
                raise StoreError("evidence_source_path_not_found", 422)
    except (KeyError, IndexError, ValueError):
        raise StoreError("evidence_source_path_not_found", 422) from None
    if (
        value is None
        or isinstance(value, (Mapping, list))
        or (isinstance(value, str) and not value.strip())
    ):
        raise StoreError("memory_evidence_value_missing", 422)
    return value


def _value(ref, row):
    if row["material_state"] != "complete":
        raise StoreError("memory_material_unavailable")
    value = checked_leaf(row, ref.path)
    parts = [p.replace("~1", "/").replace("~0", "~") for p in ref.path.split("/")[1:]]
    return type(value), value, material_role(parts, value)


def compare_versions(
    ref: BoundField, rows, latest_id: UUID | None
) -> RevisionField | None:
    """Return the first conflicting revision, including a change later reverted."""
    if latest_id == ref.material_id:
        return None

    def issue(row=None, reason="unavailable"):
        return RevisionField(
            previous=ref,
            material_id=row["id"] if row is not None else None,
            revision=row["revision"] if row is not None else None,
            reason=reason,
        )

    if latest_id is None:
        return issue()
    latest = next(
        (r for r in rows if r["id"] == latest_id and r["alert_id"] == ref.alert_id),
        None,
    )
    if latest is None or latest["revision"] <= ref.revision:
        return issue(latest)
    expected = ref.revision
    original = None
    for row in rows:
        if row["alert_id"] != ref.alert_id or row["revision"] < ref.revision:
            continue
        if row["revision"] != expected:
            return issue(latest)
        try:
            value = _value(ref, row)
        except StoreError:
            return issue(latest if original is None else row)
        if original is None:
            if row["id"] != ref.material_id or value[2] != ref.role:
                return issue(latest)
            original = value
        elif value != original:
            return issue(row, "changed")
        if row["id"] == latest_id:
            return None
        expected += 1
    return issue(latest)


async def find_revisions(store, refs):
    """Lock pointers in Case → alert order. Load originals only for changed alerts."""
    by_alert = {}
    for ref in refs:
        by_alert.setdefault(ref.alert_id, {})[(ref.material_id, ref.path)] = ref
    if not by_alert:
        return []
    pointers = (
        select(A.c.id, A.c.latest_material_id)
        .where(*store.where(A, A.c.id.in_(by_alert)))
        .order_by(A.c.id)
        .with_for_update(read=True, of=A)
    )
    current = dict((await store.db.execute(pointers)).all())
    material = AlertMaterials.__table__
    changes = []
    for aid, fields in by_alert.items():
        latest_id = current.get(aid)
        changed = [ref for ref in fields.values() if ref.material_id != latest_id]
        if not changed:
            continue
        rows = []
        if latest_id is not None:
            query = (
                select(
                    material.c.id,
                    material.c.alert_id,
                    material.c.revision,
                    material.c.material_state,
                    material.c.raw_json,
                    material.c.ocsf_json,
                )
                .where(
                    *store.where(
                        material,
                        material.c.alert_id == aid,
                        material.c.revision >= min(ref.revision for ref in changed),
                    )
                )
                .order_by(material.c.revision)
            )
            rows = (await store.db.execute(query)).mappings().all()
        for ref in changed:
            change = compare_versions(ref, rows, latest_id)
            if change is not None:
                changes.append(change)
    return changes
