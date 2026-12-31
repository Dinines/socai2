"""Compose Fusion contracts from selected platform and lake profiles, never from alerts."""

from uuid import UUID


def bind(current, policy, delivery, selection, receive):
    tenant = str(UUID(delivery["tenant_id"]))
    if tenant != selection["tenant_id"] or not UUID(delivery["connector_id"]).int:
        raise ValueError("inconsistent delivery domain")
    entries = list(current["sources"])
    for route, namespace, fields in (
        (delivery, None, policy["platform_fields"]),
        (receive, selection["source_namespace"], policy["lake_fields"]),
    ):
        if not all((route["source"], route["connector_type"], fields)) or "event_time" not in fields:
            raise ValueError("incomplete source contract")
        domain = {
            "tenant_id": tenant,
            "source": route["source"],
            "connector_type": route["connector_type"],
            "connector_id": route["connector_id"],
            "lake_namespace": namespace,
        }
        matched = [s for s in entries if all(s.get(k) == v for k, v in domain.items())]
        if matched:
            if (len(matched) != 1 or set(matched[0]["trusted_fields"]) != set(fields)
                    or matched[0].get("timeless_group")):
                raise ValueError("review existing trusted source before changing fields")
        else:
            entries.append(dict(domain, trusted_fields=fields))
    return dict(current, rule_version=policy["rule_version"], sources=entries)
