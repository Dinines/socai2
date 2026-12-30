"""Export deterministic contracts for the model and downstream readers, without application startup."""

import json
from typing import get_args

from .response_advice import AdviceAnswer, AdviceContext, ResponseAdvice
from .response_advice_catalog import RULES, VERSION, Action, Subject


def catalogue():
    return {
        "schema_version": VERSION,
        "subjects": list(get_args(Subject)),
        "actions": {
            code: {
                "label": rule.label,
                "category": rule.category,
                "intent": rule.intent,
                "target_types": list(rule.targets),
                "required_facts": list(rule.required),
                "one_of_facts": list(rule.one_of),
                "requires_confirmed_observation": rule.intervention,
            }
            for code, rule in RULES.items()
        },
    }


def _delivery_constraints(result):
    versions = {
        "alert": {"material_revision"},
        "incident": {"diagnosis_revision"},
        "case": {"scope_revision", "assessment_id", "assessment_revision"},
    }
    fields = set.union(*versions.values())
    for subject, required in versions.items():
        shape = {
            key: {"not": {"type": "null"}} if key in required else {"type": "null"} for key in sorted(fields)
        }
        if subject != "case":
            shape.update(run_id={"type": "string"}, result_id={"type": "string"})
        targets = {"target_type": {"not": {"enum": sorted(versions.keys() - {subject})}}}
        if subject == "alert":
            targets["member_refs"] = {"maxItems": 0}
        shape["items"] = {"items": {"properties": targets}}
        result["allOf"].append(
            {"if": {"properties": {"subject_type": {"const": subject}}}, "then": {"properties": shape}}
        )
    result["allOf"].append(
        {
            "if": {"properties": {"run_id": {"type": "null"}}},
            "then": {"properties": {"result_id": {"type": "null"}}},
            "else": {"properties": {"result_id": {"type": "string"}}},
        }
    )
    # Keep prefixItems in a separate subschema: a sibling items would skip the prefix.
    result["properties"]["items"]["allOf"].append(
        {"prefixItems": [{"properties": {"sequence": {"const": index}}} for index in range(1, 4)]}
    )
    for key in ("member_refs", "evidence_refs", "knowledge_refs", "playbook_refs"):
        result["$defs"]["AdviceItem"]["properties"][key]["uniqueItems"] = True


def schema(*, model: bool):
    contract = AdviceAnswer if model else ResponseAdvice
    result = contract.model_json_schema()
    result["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    item = result["$defs"]["AdviceChoice" if model else "AdviceItem"]
    if model:
        for field in ("evidence_ids", "knowledge_ids", "playbook_ids"):
            item["properties"][field]["uniqueItems"] = True
    # Public readers can enforce the action/target matrix without parsing a description.
    constraints = []
    for code in get_args(Action):
        rule = RULES[code]
        fields = {}
        if not model:
            fields.update(
                category={"const": rule.category},
                intent={"const": rule.intent},
                target_type={"enum": list(rule.targets)},
            )
        if rule.intervention:
            fields["preconditions"] = {"minItems": 1}
        fields["observation_minutes"] = {"type": "integer" if code == "monitor_activity" else "null"}
        if code in ("monitor_activity", "no_intervention"):
            fields["escalation_condition"] = {"type": "string"}
        constraints.append(
            {"if": {"properties": {"action_type": {"const": code}}}, "then": {"properties": fields}}
        )
    item["allOf"] = constraints
    result["properties"]["items"]["allOf"] = [
        {
            "if": {"contains": {"properties": {"action_type": {"const": "no_intervention"}}}},
            "then": {"maxItems": 1},
        }
    ]
    if not model:
        result["allOf"] = []
        for state in ("complete", "partial", "unavailable"):
            shape = {
                "items": {"maxItems": 0} if state == "unavailable" else {"minItems": 1},
                "gaps": {"maxItems": 0} if state == "complete" else {"minItems": 1},
                "generated_at": {"type": "null" if state == "unavailable" else "string"},
            }
            result["allOf"].append(
                {"if": {"properties": {"status": {"const": state}}}, "then": {"properties": shape}}
            )
        _delivery_constraints(result)
    return result


def answer_schema(context: AdviceContext) -> dict | None:
    """Only the allowed aliases and action codes for this snapshot, never raw IDs."""
    menu = context.choices()
    if not menu:
        return None
    result = schema(model=True)
    choice = result["$defs"]["AdviceChoice"]
    props = choice["properties"]
    props["target_id"]["enum"] = sorted(menu)
    props["action_type"]["enum"] = sorted({action for actions in menu.values() for action in actions})
    choice["allOf"] = [
        rule
        for rule in choice["allOf"]
        if rule["if"]["properties"]["action_type"]["const"] in props["action_type"]["enum"]
    ]
    for field, refs in (("knowledge_ids", context.knowledge), ("playbook_ids", context.playbooks)):
        if refs:
            props[field]["items"]["enum"] = sorted(refs)
        else:
            props[field]["maxItems"] = 0
    for alias, actions in menu.items():
        target = context.targets[alias]
        observed = [key for key in sorted(target.evidence_ids) if context.evidence[key].role == "observation"]
        shape = {
            "action_type": {"enum": actions},
            "evidence_ids": {"items": {"enum": sorted(target.evidence_ids)}, "uniqueItems": True},
        }
        restriction = {"properties": shape}
        direct = [code for code in actions if RULES[code].intervention]
        if direct:
            restriction.update(
                {
                    "if": {"properties": {"action_type": {"enum": direct}}},
                    "then": {"properties": {"evidence_ids": {"contains": {"enum": observed}}}},
                }
            )
        choice["allOf"].append({"if": {"properties": {"target_id": {"const": alias}}}, "then": restriction})
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", choices=["catalog", "answer", "delivery"])
    doc = parser.parse_args().document
    print(
        json.dumps(
            catalogue() if doc == "catalog" else schema(model=doc == "answer"), ensure_ascii=False, indent=2
        )
    )
