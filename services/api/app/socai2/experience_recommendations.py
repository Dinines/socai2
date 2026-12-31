"""Read-only recommendations from current, comparable human assessments."""

from collections import defaultdict
from typing import Literal
from uuid import UUID, uuid5

from pydantic import Field
from sqlalchemy import text

from .baseline_contracts import Contract
from .baseline_store import BaselineStore, digest, encoded
from .case_history_memory import _projection, match_activity


class ExperienceSource(Contract):
    subject_type: Literal["alert", "case"]
    subject_id: UUID
    assessment_id: UUID
    version: str
    material_ids: list[UUID]
    conditions: list[dict[str, str | int]]
    reason: str
    verdict: str
    previous_assessment_id: UUID | None
    previous_verdict: str | None


class ExperienceRecommendation(Contract):
    selectable_conditions: list[str] = Field(default_factory=list)
    selectable_conditions_available: bool = False
    id: UUID
    version: str
    topic: str
    conclusion: Literal["malicious", "benign", "false_positive"]
    reason: Literal["independent_confirmation", "important_reversal"]
    support: int
    sources: list[ExperienceSource]
    counterexamples: list[ExperienceSource]
    review_status: Literal["pending_review", "conflicting"]


class RecommendationPage(Contract):
    items: list[ExperienceRecommendation]


# One snapshot for the recommendation and its draft token. Resolve the old
# verdict from the saved pointers, never from today's latest triage.
_QUERY = text(f"""
WITH decisions AS (
    SELECT 'alert' AS subject_type, a.id AS subject_id, j.id AS assessment_id,
           j.verdict, j.rationale AS reason, j.assessed_at AS formed_at,
           p.id AS previous_assessment_id, p.verdict AS previous_verdict,
           x.operation_id, ARRAY[a.id] AS members
    FROM socai2.alerts a
    JOIN socai2.alert_assessments j ON j.tenant_id=:tenant AND j.alert_id=a.id
      AND j.id=a.latest_feedback_id AND j.kind='human_feedback' AND j.input_material_id=a.latest_material_id
    JOIN socai2.activity_targets t ON t.tenant_id=:tenant AND t.alert_id=a.id
      AND t.result_state='succeeded' AND t.after_value->>'latest_feedback_id'=j.id::text
    JOIN socai2.activities x ON x.tenant_id=:tenant AND x.id=t.activity_id AND x.action='alert_feedback_recorded'
    LEFT JOIN socai2.alert_assessments p ON p.tenant_id=:tenant AND p.alert_id=a.id
      AND p.input_material_id=j.input_material_id
      AND p.id::text=coalesce(t.before_value->>'latest_feedback_id',t.before_value->>'latest_triage_id')
    WHERE a.tenant_id=:tenant
    UNION ALL
    SELECT 'case', c.id, j.id, j.human_verdict, j.reason, j.formed_at, p.id,
           CASE WHEN p.origin='human' THEN p.human_verdict WHEN p.origin='model' THEN (
               SELECT CASE WHEN count(*)=1 THEN min(r.business_verdict) END
               FROM socai2.case_assessment_sources s
               LEFT JOIN socai2.results r ON r.tenant_id=:tenant AND r.case_id=c.id AND r.id=s.result_id
                 AND r.kind='baseline' AND r.conclusion_origin='model' AND r.validation_state='accepted'
                 AND r.conclusion_state<>'unavailable'
               WHERE s.tenant_id=:tenant AND s.case_id=c.id AND s.assessment_id=p.id
           ) END, NULL, scope.members
    FROM socai2.cases c
    JOIN socai2.case_assessments j ON j.tenant_id=:tenant AND j.case_id=c.id
      AND j.id=c.current_assessment_id AND j.scope_revision=c.scope_revision
      AND j.origin='human' AND j.validity='accepted'
    LEFT JOIN socai2.case_assessments p ON p.tenant_id=:tenant AND p.case_id=c.id
      AND p.id=j.previous_assessment_id AND p.validity='accepted' AND p.scope_revision=j.scope_revision
      AND NOT EXISTS (
        SELECT 1 FROM socai2.case_alerts ca JOIN socai2.alerts a ON a.tenant_id=:tenant AND a.id=ca.alert_id
        JOIN socai2.alert_materials m ON m.tenant_id=:tenant AND m.id=a.latest_material_id
        WHERE ca.tenant_id=:tenant AND ca.case_id=c.id AND m.received_at>p.formed_at)
    CROSS JOIN LATERAL (SELECT ARRAY(
        SELECT alert_id FROM socai2.case_alerts WHERE tenant_id=:tenant AND case_id=c.id ORDER BY alert_id
    ) AS members) scope
    WHERE c.tenant_id=:tenant AND scope.members=ARRAY(
        SELECT alert_id FROM socai2.case_assessment_members WHERE tenant_id=:tenant AND case_id=c.id
          AND assessment_id=j.id ORDER BY alert_id)
)
SELECT d.*, a.id AS alert_id, m.id AS material_id, m.sha256, {_projection("m")} AS observation,
       encode(sha256(convert_to(coalesce(nullif(m.raw_json::text,'null'),nullif(m.raw_text,''),
           CASE WHEN m.sha256 IS NULL THEN m.ocsf_json::text END), 'UTF8')), 'hex') AS raw_hash,
       ARRAY(SELECT incident_id FROM socai2.incident_alerts WHERE tenant_id=:tenant AND alert_id=a.id) AS incidents,
       ARRAY(SELECT coalesce(c.continuation_root_case_id,c.id) FROM socai2.case_alerts ca
             JOIN socai2.cases c ON c.tenant_id=:tenant AND c.id=ca.case_id
             WHERE ca.tenant_id=:tenant AND ca.alert_id=a.id) AS roots
FROM decisions d JOIN socai2.alerts a ON a.tenant_id=:tenant AND a.id=ANY(d.members)
JOIN socai2.alert_materials m ON m.tenant_id=:tenant AND m.alert_id=a.id AND m.id=a.latest_material_id
  AND m.material_state='complete' AND m.received_at<=d.formed_at
WHERE d.verdict IN ('true_positive','malicious','false_positive','benign') AND btrim(d.reason)<>''
ORDER BY d.subject_type, d.assessment_id, a.id
""")


def _source(rows):
    first = rows[0]
    if [r["alert_id"] for r in rows] != first["members"] or not first["reason"].strip():
        return None
    keys = set()
    if first["operation_id"]:
        keys.add(("batch", first["operation_id"]))
    conditions = []
    for row in rows:
        observation = row["observation"]
        condition = match_activity(observation, observation)
        if not condition or not (row["sha256"] or row["raw_hash"]):
            return None
        conditions.append(condition)
        keys.update(("material", h) for h in (row["sha256"], row["raw_hash"]) if h)
        keys.update(("incident", i) for i in row["incidents"])
        keys.update(("case", i) for i in row["roots"])
    values = {
        k: first[k]
        for k in (
            "subject_type",
            "subject_id",
            "assessment_id",
            "reason",
            "verdict",
            "previous_assessment_id",
            "previous_verdict",
        )
    }
    values.update(material_ids=[r["material_id"] for r in rows], conditions=conditions)
    source = ExperienceSource(
        **values,
        version=digest(
            [
                str(first["assessment_id"]),
                [str(i) for i in values["material_ids"]],
                sorted(map(str, keys)),
            ]
        ),
    )
    # A whole-case decision applies only to the complete combination.
    topic = encoded(sorted(conditions, key=encoded)).decode()
    return topic, source, keys


def _independent(records):
    """Count connected components, including transitive overlaps."""
    parent = {}

    def root(key):
        parent.setdefault(key, key)
        while key != parent[key]:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for _, keys in records:
        head = root(next(iter(keys)))
        for key in keys:
            parent[root(key)] = head
    return len({root(key) for key in parent})


def _direction(verdict):
    return "malicious" if verdict == "true_positive" else verdict


def _reversed(source):
    old, new = _direction(source.previous_verdict), _direction(source.verdict)
    return old in {"malicious", "benign", "false_positive"} and (
        old == "malicious"
    ) != (new == "malicious")


async def recommendations(store: BaselineStore) -> RecommendationPage:
    by_id = defaultdict(list)
    for row in (await store.db.execute(_QUERY, {"tenant": store.tenant_id})).mappings():
        by_id[row["subject_type"], row["assessment_id"]].append(row)
    groups = defaultdict(list)
    for rows in by_id.values():
        if result := _source(rows):
            topic, source, keys = result
            groups[topic].append((source, keys))
    items = []
    for topic, records in sorted(groups.items()):
        for conclusion in sorted({_direction(s.verdict) for s, _ in records}):
            supporting = [
                (s, keys) for s, keys in records if _direction(s.verdict) == conclusion
            ]
            support = _independent(supporting)
            sources = [s for s, _ in supporting]
            important = any(map(_reversed, sources))
            if not important and support < 2:
                continue
            counter = [s for s, _ in records if _direction(s.verdict) != conclusion]
            item = ExperienceRecommendation(
                id=uuid5(store.tenant_id, f"experience:{topic}:{conclusion}"),
                version=digest([s.model_dump(mode="json") for s, _ in records]),
                topic=topic,
                conclusion=conclusion,
                support=support,
                reason="important_reversal"
                if important
                else "independent_confirmation",
                sources=sources,
                counterexamples=counter,
                review_status="conflicting" if counter else "pending_review",
            )
            items.append(item)
    return RecommendationPage(items=items)
