"""Match decisions to the same facts in a new run, never by display names."""

from .baseline_store import digest


def _key(item, nodes):
    if item.manual or not item.evidence:
        return None
    # Material IDs and revisions identify immutable originals. A fresh query receipt
    # or an alert title alone cannot establish that two observations are identical.
    if any(
        not (ref.material_id and ref.revision is not None and ref.alert_id)
        for ref in item.evidence
    ):
        return None
    facts = item.model_dump(
        mode="json",
        exclude={
            "id",
            "review",
            "last_review",
            "annotation",
            "stage",
            "marks",
            "carried_from",
            "evidence",
        },
    )
    if "left" in facts:
        for side in ("left", "right"):
            facts[side] = nodes.get(facts[side])
            if not facts[side]:
                return None
    # Keep the order, since the persisted reviewer selection uses local indices.
    facts["evidence"] = [
        ref.model_dump(mode="json", exclude={"artifact_id"}) for ref in item.evidence
    ]
    return digest(facts)


def _indexed(process):
    nodes = {node.id: _key(node, {}) for node in process.activities}
    for node in process.activities:
        yield nodes[node.id], node
    for edge in process.relations:
        yield _key(edge, nodes), edge


def carry(previous, process):
    source = {}
    for key, item in _indexed(previous.process):
        if key:
            source[key] = item if key not in source else None
    for key, item in _indexed(process):
        old = source.get(key)
        if not old or not old.last_review:
            continue
        item.review = old.review
        item.annotation = old.annotation
        item.last_review = old.last_review.model_copy(deep=True)
        item.carried_from = previous.version_id
        if hasattr(item, "stage"):
            item.stage = old.stage
            item.marks = old.marks.copy()
