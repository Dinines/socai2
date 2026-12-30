"""Qualification of frozen evidence. Presentation scope never grants proof."""
from .baseline_store import StoreError


def assessment_matches(value, alert, material):
    if not value or not material or not material.get("id"):
        return False
    return (value.get("alert_id") == alert["id"]
            and value.get("input_material_id") == material["id"]
            and alert.get("latest_material_id", material["id"]) == material["id"]
            and value.get("tenant_id", alert.get("tenant_id")) == alert.get("tenant_id"))


def history_rejections(row):
    """Check siblings independently, never use the query selector as an owner.

    Pre-versioned receipts with no assessment binding columns can be displayed
    as historical text only. A present but null/partial binding is ineligible.
    """
    record = row["record"]
    card = record.get("history") or {}
    source = card.get("source") or {}
    aid = source.get("alert_id") if card else record.get("id")
    material = source.get("material_id") if card else record.get("material_id")
    errors = {}
    for key in ("triage", "feedback"):
        value = record.get(key)
        if value is None:
            continue
        if not isinstance(value, dict):
            errors[key] = "history_assessment_invalid"
        elif card and (card.get("source_version_state", "current") != "current"
                       or (card.get("assessment_usability") or {}).get(key, "usable_saved_judgment") != "usable_saved_judgment"
                       or source.get(key + "_id") != value.get("id")):
            errors[key] = "history_assessment_unusable"
        elif not card and not {"alert_id", "input_material_id"}.intersection(value):
            continue
        elif not aid or (not card and aid != row.get("record_id")) or value.get("alert_id") != aid:
            errors[key] = "history_assessment_wrong_alert"
        elif not material and "input_material_id" not in value and "material_id" not in source:
            continue
        elif not material or value.get("input_material_id") != material:
            errors[key] = "history_assessment_wrong_material"
    return errors


def history_projection(record):
    """Only the separate, qualified fields may carry judgments to a model."""
    result = {k: v for k, v in record.items() if k not in {"triage", "feedback", "content"}}
    if isinstance(result.get("history"), dict):
        result["history"] = {k: v for k, v in result["history"].items()
                             if k not in {"triage", "feedback", "content"}}
    return result


def is_direct(source):
    ref = source["ref"]
    return (ref["role"] == "observation" and not source.get("knowledge")
            and not source.get("membership_basis", "").startswith(("history_", "query_"))
            and (ref.get("type") != "alert_material" or bool(ref.get("source_path"))))


def claim_members(source):
    # Preserve the original display group for rendering and receipt replay.
    # A history lookup never grants proof for the requesting member.
    if source.get("membership_basis", "").startswith("history_"):
        return []
    return source.get("proof_alert_ids", source.get("alert_ids", []))


def claim_error(ids, sources, members=None, *, direct=False, required=True):
    if not ids:
        return "source_missing" if required or direct else None
    if not set(ids) <= sources.keys():
        return "source_not_in_model_input"
    scope = set(members or ())
    covered = set()
    observed = set()
    for sid in ids:
        source = sources[sid]
        owners = set(claim_members(source)) if direct else set(source.get("alert_ids", ()))
        original = set((source.get("original_scope") or {}).get("alert_ids", ()))
        if scope and (not owners or not owners <= scope or not original <= scope):
            return "source_scope_mismatch"
        covered.update(owners)
        if is_direct(source):
            observed.update(owners or {None})
    if scope - covered:
        return "source_scope_not_covered"
    if direct and (not observed or scope - observed):
        return "observation_required"
    return None


def validate_claim(ids, sources, members=None, **options):
    reason = claim_error(ids, sources, members, **options)
    if reason:
        raise StoreError(reason, 422)
