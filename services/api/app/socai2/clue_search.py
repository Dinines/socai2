"""Resolve current membership, observations and other alerts in one read snapshot."""

import base64
import re
from datetime import timedelta
from uuid import UUID

from pydantic import AwareDatetime
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .baseline_contracts import Contract
from .baseline_service import BaselineService
from .baseline_store import StoreError, digest
from .clue_contracts import ClueObject, CluePage
from .exploration_matching import window_hours


class _Cursor(Contract):
    scope: str
    at: AwareDatetime
    alert_id: UUID


_SCOPE = {
    "alert": "SELECT id AS alert_id,id AS link FROM socai2.alerts WHERE tenant_id=:t AND id=:s",
    "incident": """SELECT alert_id,id AS link FROM socai2.incident_alerts
                    WHERE tenant_id=:t AND incident_id=:s""",
    "case": """SELECT alert_id,id AS link FROM socai2.case_alerts ca
                WHERE tenant_id=:t AND case_id=:s AND NOT EXISTS (
                  SELECT FROM socai2.case_alert_exclusions x
                  WHERE x.tenant_id=:t AND x.case_id=:s AND x.alert_id=ca.alert_id)""",
}


async def resolve_scope(store, kind, subject):
    params = {"t": store.tenant_id, "s": subject}
    revision = "scope_revision" if kind == "case" else "NULL"
    members = _SCOPE[kind]
    parent = await store.one(
        text(
            f"SELECT source_namespace,{revision} AS revision FROM socai2.{kind}s WHERE tenant_id=:t AND id=:s"
        ).bindparams(**params)
    )
    if parent is None:
        raise StoreError("subject_not_found", 404)
    rows = (
        (
            await store.db.execute(
                text(f"""
        SELECT a.id alert_id,a.latest_material_id material_id,m.link,a.source_namespace,
               c.material_id IS NOT NULL indexed
        FROM ({members}) m JOIN socai2.alerts a ON a.tenant_id=:t AND a.id=m.alert_id
        LEFT JOIN socai2.clue_index_coverage c ON c.tenant_id=:t AND c.alert_id=a.id
                                             AND c.material_id=a.latest_material_id
        WHERE CAST(:source AS text) IS NULL OR a.source_namespace=:source
        ORDER BY a.id
    """),
                dict(params, source=parent["source_namespace"]),
            )
        )
        .mappings()
        .all()
    )
    return parent["revision"], rows


def _reason(row):
    attrs, typ = row["attributes"], row["object_type"]
    if not all(
        row[k].strip() for k in ("source_path", "namespace", "normalized_value")
    ):
        return None
    if typ == "hash":
        if (
            attrs.get("algorithm")
            and attrs.get("container_path")
            and row["source_path"] == attrs["container_path"] + ".value"
            and attrs.get("algorithm_path")
            in (
                attrs["container_path"] + ".algorithm",
                attrs["container_path"] + ".algorithm_id",
            )
        ):
            return "同来源、同算法和摘要值"
        return None
    if typ not in ("process", "file"):
        return "同来源、同对象类型和规范值"
    device_path = attrs.get("device_path") or ""
    if not attrs.get("device") or not device_path.endswith(
        (".device.uid", ".device.hostname", ".device.name")
    ):
        return None
    field, container = attrs.get("value_kind"), attrs.get("container_path")
    if not container or row["source_path"] != f"{container}.{field}":
        return None
    if field == "uid":
        return "同来源、同设备和实例标识"
    if field == "path" and re.match(
        r"^(?:/|[A-Za-z]:[\\/]|\\\\).+", row["normalized_value"]
    ):
        return "同来源、同设备和完整路径"
    return None


def _view(row):
    attrs = row["attributes"]
    return ClueObject(
        object_id=row["id"],
        alert_id=row["alert_id"],
        material_id=row["material_id"],
        event_time=row["event_time"],
        object_type=row["object_type"],
        source_path=row["source_path"],
        value=row["raw_value"],
        value_kind=attrs.get("value_kind"),
        device=attrs.get("device"),
        algorithm=attrs.get("algorithm"),
        searchable=_reason(row) is not None,
    )


async def _objects(store, rows, object_id):
    result = (
        (
            await store.db.execute(
                text("""
        SELECT id,alert_id,material_id,object_type,namespace,raw_value,normalized_value,
               source_path,attributes,event_time,is_current
        FROM socai2.clue_index_entries WHERE tenant_id=:t AND alert_id=ANY(CAST(:ids AS uuid[]))
        AND ((CAST(:oid AS uuid) IS NULL AND is_current) OR id=:oid)
        ORDER BY alert_id,source_path,id
    """),
                {
                    "t": store.tenant_id,
                    "ids": [r["alert_id"] for r in rows],
                    "oid": object_id,
                },
            )
        )
        .mappings()
        .all()
    )
    if object_id:
        if not result:
            raise StoreError("clue_not_found", 404)
        if len(result) != 1 or not result[0]["is_current"]:
            raise StoreError("clue_changed", 409)
    return result


_WINDOW = """
 SELECT a.id,a.latest_material_id,a.event_time,c.material_id IS NULL missing
 FROM socai2.alerts a LEFT JOIN socai2.clue_index_coverage c
 ON c.tenant_id=a.tenant_id AND c.alert_id=a.id AND c.material_id=a.latest_material_id
 WHERE a.tenant_id=:t AND a.source_namespace=:source AND a.id<>:seed
 AND a.event_time>=:start AND a.event_time<:end
"""

_MATCHES = """
 SELECT e.alert_id,e.material_id,e.event_time,e.source_path
 FROM socai2.clue_index_entries e JOIN targets a ON a.id=e.alert_id AND a.latest_material_id=e.material_id
 WHERE e.tenant_id=:t AND e.is_current AND e.namespace=:namespace AND e.object_type=:typ
 AND md5(e.normalized_value)=md5(:val) AND e.normalized_value=:val AND btrim(e.source_path)<>''
 AND CASE
   WHEN e.object_type='hash' THEN e.attributes->>'algorithm'=:algorithm
     AND e.attributes->>'container_path'<>''
     AND e.source_path=(e.attributes->>'container_path')||'.value'
     AND e.attributes->>'algorithm_path' IN ((e.attributes->>'container_path')||'.algorithm',
                                            (e.attributes->>'container_path')||'.algorithm_id')
   WHEN e.object_type IN ('process','file') THEN e.attributes->>'value_kind'=:field
     AND e.attributes->>'device'=:device
     AND e.attributes->>'device_path' LIKE :suffix
     AND e.attributes->>'container_path'<>''
     AND e.source_path=(e.attributes->>'container_path')||'.'||:field
   ELSE true END
"""

_PAGE = f"""
 WITH targets AS ({_WINDOW}), matches AS ({_MATCHES}),
 candidates AS (SELECT DISTINCT alert_id,material_id,event_time FROM matches),
 page AS (
   SELECT * FROM candidates WHERE CAST(:at AS timestamptz) IS NULL
      OR (event_time,alert_id)<(:at,CAST(:aid AS uuid))
   ORDER BY event_time DESC,alert_id DESC LIMIT :n
 )
 SELECT p.*,array_agg(DISTINCT m.source_path ORDER BY m.source_path) source_paths
 FROM page p JOIN matches m USING(alert_id,material_id,event_time)
 GROUP BY p.alert_id,p.material_id,p.event_time ORDER BY p.event_time DESC,p.alert_id DESC
"""


async def match_candidates(store, query, seed, rows, revision, page):
    attrs = seed["attributes"]
    source = next(
        r["source_namespace"] for r in rows if r["alert_id"] == seed["alert_id"]
    )
    params = {
        "t": store.tenant_id,
        "source": source,
        "seed": seed["alert_id"],
        "start": page["time_from"],
        "end": page["time_to"],
        "namespace": seed["namespace"],
        "typ": seed["object_type"],
        "val": seed["normalized_value"],
        "algorithm": attrs.get("algorithm"),
        "field": attrs.get("value_kind"),
        "device": attrs.get("device"),
        "suffix": "%.device." + str(attrs.get("device_path")).split(".")[-1],
    }
    summary = (
        (
            await store.db.execute(
                text(f"""
        WITH targets AS ({_WINDOW}), matches AS ({_MATCHES})
        SELECT (SELECT count(*) FROM targets WHERE missing) AS gaps,
               count(DISTINCT alert_id) AS total,
               md5(string_agg(DISTINCT material_id::text,',' ORDER BY material_id::text)) AS versions
        FROM matches
    """),
                params,
            )
        )
        .mappings()
        .one()
    )
    scope = digest(
        [
            str(store.tenant_id),
            page["subject_type"],
            str(page["subject_id"]),
            revision,
            [(str(r["link"]), str(r["material_id"])) for r in rows],
            str(seed["id"]),
            str(params["start"]),
            str(params["end"]),
            query.limit,
            summary["versions"],
        ]
    )
    point = None
    if query.cursor:
        try:
            point = _Cursor.model_validate_json(
                base64.b64decode(query.cursor, altchars=b"-_", validate=True)
            )
        except ValueError:
            raise StoreError("invalid_cursor", 422) from None
        if point.scope != scope:
            raise StoreError("clue_changed", 409)
    page.update(total=summary["total"], unindexed_count=summary["gaps"])
    if not summary["total"]:
        partial = summary["gaps"] and seed["object_type"] in ("process", "file", "hash")
        return CluePage(**page, status="unindexed" if partial else "empty")
    params.update(
        at=point.at if point else None,
        aid=point.alert_id if point else None,
        n=query.limit + 1,
    )
    hits = (await store.db.execute(text(_PAGE), params)).mappings().all()
    if len(hits) > query.limit:
        last = hits[query.limit - 1]
        token = _Cursor(scope=scope, at=last["event_time"], alert_id=last["alert_id"])
        page["next_cursor"] = base64.urlsafe_b64encode(
            token.model_dump_json().encode()
        ).decode()
    page["hits"] = [dict(row, reason=_reason(seed)) for row in hits[: query.limit]]
    return CluePage(**page, status="matched")


class ClueSearchService(BaselineService):
    async def read(self, tenant, kind, subject_id, query):
        try:
            async with self.transaction(tenant, readonly=True) as store:
                return await self._read(store, kind, subject_id, query)
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise StoreError("service_unavailable", 503) from exc

    async def _read(self, store, kind, subject_id, query):
        revision, rows = await resolve_scope(store, kind, subject_id)
        objects = await _objects(store, rows, query.object_id)
        page = {
            "subject_type": kind,
            "subject_id": subject_id,
            "coverage": [
                {k: r[k] for k in ("alert_id", "material_id", "indexed")} for r in rows
            ],
            "objects": [],
            "seed": None,
            "hits": [],
            "total": 0,
            "unindexed_count": None,
            "next_cursor": None,
            "time_from": query.time_from,
            "time_to": query.time_to,
        }
        if query.object_id is None:
            page["objects"] = [_view(obj) for obj in objects]
            status = "available" if objects else "empty"
            if any(not r["indexed"] for r in rows):
                status = "unindexed"
            return CluePage(**page, status=status)
        seed = objects[0]
        page["seed"] = _view(seed)
        if not page["seed"].searchable:
            if query.cursor:
                raise StoreError("clue_changed", 409)
            return CluePage(**page, status="identity_insufficient")
        if query.time_from is None:
            if not seed["event_time"]:
                if query.cursor:
                    raise StoreError("clue_changed", 409)
                return CluePage(**page, status="time_required")
            try:
                margin = timedelta(hours=window_hours())
                page.update(
                    time_from=seed["event_time"] - margin,
                    time_to=seed["event_time"] + margin,
                )
            except OverflowError:
                return CluePage(**page, status="time_required")
            except (KeyError, TypeError, ValueError) as exc:
                raise StoreError("service_unavailable", 503) from exc
        return await match_candidates(store, query, seed, rows, revision, page)
