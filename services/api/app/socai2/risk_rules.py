"""Programmatic grading of already adopted evidence, without scoring."""

from datetime import datetime, timedelta

from .baseline_store import digest

IMPACT_LEVELS = ("critical", "high", "medium", "low", "info")
JUDGMENT_ORDER = ("feedback", "triage")
ALERT_ORDER = (
    "explicit_exclusion", "judgement_required", "conflicting_impact",
    "confirmed_high_impact", "confirmed_intel", "confirmed", "impact_required",
)


def policy_snapshot(policy):
    """Preserve the actual evaluator as well as the operator's thresholds."""
    return {
        **policy,
        "sequence_seconds": policy.get("sequence_seconds", policy["ttl_seconds"]),
        "rules": {
            "version": "socai2.risk-rules.v1",
            "judgment_precedence": list(JUDGMENT_ORDER),
            "impact_levels": list(IMPACT_LEVELS),
            "alert_precedence": list(ALERT_ORDER),
            "incident_precedence": [
                "member_gap", "confirmed_sequence", "high_member", "confirmed", "explicit_exclusion"
            ],
            "confirmed_sequence": {
                "members": "confirmed", "same": "device.uid", "different": "dst_endpoint.ip",
                "elapsed": "0 < seconds <= sequence_seconds", "order": "adjacent_by_device_time",
            },
        },
    }


def grade_alert(basis, policy):
    factors = list(basis["tools"])
    if basis["objects"]:
        factors.append(
            {
                "key": "material",
                "role": "observation",
                "effect": "context",
                "reason": "material_paths",
                "refs": sorted(
                    {basis["material"]} | {v["path"] for v in basis["objects"]}
                ),
            }
        )
    gaps = list(basis["gaps"])
    verdict = None
    for role in JUDGMENT_ORDER:
        item = basis[role]
        if not item:
            continue
        effect = "superseded" if role == "triage" and basis["feedback"] else "support"
        if effect == "support":
            verdict = item["verdict"]
            if verdict in ("false_positive", "benign"):
                effect = "exclude"
            elif verdict != "true_positive":
                effect = "unknown"
        factors.append(
            {
                "key": role,
                "role": role,
                "effect": effect,
                "reason": item["verdict"] or "unknown",
                "refs": [item["id"], basis["material"]],
            }
        )
    observations = {}
    for row in basis["findings"]:
        key = digest([row["target_ref"], row["finding_key"], row["observed_at"]])
        item = observations.setdefault(
            key,
            {
                "key": key,
                "role": "finding",
                "effect": "support",
                "reason": row["severity"] or "unknown",
                "refs": [],
            },
        )
        if item["reason"] != (row["severity"] or "unknown"):
            item.update(effect="unknown", reason="conflicting_severity")
        item["refs"] = sorted(
            set(item["refs"] + [row["query_id"], row["ref_id"], row["snapshot_digest"]])
        )
    factors.extend(observations.values())
    high = any(
        v["reason"] in policy.get("high_impact", []) for v in observations.values()
    )
    impact = any(
        v["reason"] in IMPACT_LEVELS
        for v in observations.values()
    )
    intel = any(
        f["role"] == "threat_intel" and f["reason"] in policy.get("high_intel", [])
        for f in factors
    )
    level = rule = None
    if verdict in ("benign", "false_positive"):
        level, rule = "low", "explicit_exclusion"
    elif verdict != "true_positive":
        gaps.append("judgement_required")
    elif any(v["effect"] == "unknown" for v in observations.values()):
        gaps.append("conflicting_impact")
    elif high:
        level, rule = "high", "confirmed_high_impact"
    elif intel and (impact or not policy["require_impact"]):
        level, rule = "high", "confirmed_intel"
    elif impact or not policy["require_impact"]:
        level, rule = "medium", "confirmed"
    else:
        gaps.append("impact_required")
    return {
        "level": level,
        "rule_id": rule,
        "factors": factors,
        "gaps": sorted(set(gaps)),
        "valid_until": min(
            [basis["as_of"] + timedelta(seconds=policy["ttl_seconds"])]
            + [datetime.fromisoformat(v) for v in basis["expirations"]]
        ),
    }


def grade_incident(basis, policy):
    """Use original findings and judgements, never the highest published member level."""
    gaps = set(basis["gaps"])
    factors = []
    confirmed = []
    high_rule = None
    for member in basis["members"]:
        if "inputs" not in member:
            gaps.add("member_pending")
            continue
        grade = grade_alert(dict(member["inputs"], as_of=basis["as_of"]), policy)
        level = grade["level"]
        if not level:
            gaps.add("member_pending")
        if level == "high":
            high_rule = grade["rule_id"]
        if level in ("high", "medium"):
            confirmed.append(member)
        factors.append(
            {
                "role": "member",
                "key": member["id"],
                "reason": grade["rule_id"] or "member_pending",
                "effect": "exclude"
                if level == "low"
                else "support"
                if level
                else "unknown",
                "refs": [member["id"], str(member["revision"])]
                + ([member["material"]] if member["material"] else []),
            }
        )
    window = policy.get("sequence_seconds", policy["ttl_seconds"])
    ordered = sorted(
        (m for m in confirmed if m["at"] and m["device"] and m["destination"]),
        key=lambda m: datetime.fromisoformat(m["at"]),
    )
    previous = {}
    for second in ordered:
        first = previous.get(second["device"])
        previous[second["device"]] = second
        if first and first["destination"] != second["destination"]:
            elapsed = datetime.fromisoformat(second["at"]) - datetime.fromisoformat(
                first["at"]
            )
            if 0 < elapsed.total_seconds() <= window:
                high_rule = "confirmed_sequence"
                factors.append(
                    {
                        "role": "sequence",
                        "key": "sequence",
                        "effect": "support",
                        "reason": high_rule,
                        "refs": [
                            first["id"],
                            second["id"],
                            "$.ocsf_json.device.uid",
                            "$.ocsf_json.dst_endpoint.ip",
                        ],
                    }
                )
                break
    if gaps:
        level = rule = None
    elif high_rule:
        level, rule = "high", high_rule
    elif confirmed:
        level, rule = "medium", "confirmed"
    else:
        level, rule = "low", "explicit_exclusion"
    if level == "high" and basis["override"] not in (None, "high", "critical"):
        gaps.add("manual_conflict")
    return {
        "level": level,
        "rule_id": rule,
        "gaps": sorted(gaps),
        "factors": factors,
        "valid_until": min(
            [basis["as_of"] + timedelta(seconds=policy["ttl_seconds"])]
            + [datetime.fromisoformat(v) for v in basis["expirations"]]
        ),
    }
