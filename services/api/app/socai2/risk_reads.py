"""Snapshot-consistent independent grades with seek pagination."""

from uuid import UUID

from sqlalchemy import and_, case, column, select, table, text
from sqlalchemy.exc import SQLAlchemyError

from . import list_query as lists
from .baseline_service import BaselineService
from .baseline_store import StoreError, digest
from .page_contracts import IncidentSubjectPage, SubjectPage
from .page_reader import PageReader
from .risk_contracts import RiskDetail, RiskPage, RiskSummary

V = table(
    "risk_versions",
    *(
        column(k)
        for k in (
            "tenant_id",
            "kind",
            "subject_id",
            "revision",
            "is_current",
            "level",
            "rule_id",
            "assessed_at",
            "valid_until",
            "gaps",
        )
    ),
    schema="socai2",
)
W = table(
    "risk_work",
    *(
        column(k)
        for k in (
            "tenant_id",
            "kind",
            "subject_id",
            "finished_at",
            "action",
            "created_at",
            "source",
            "error",
        )
    ),
    schema="socai2",
)


def current_clause(t, kind, now):
    dirty = (
        select(W.c.subject_id)
        .where(
            W.c.tenant_id == t.c.tenant_id,
            W.c.kind == kind,
            W.c.subject_id == t.c.id,
            W.c.action == "grade",
            (
                (W.c.finished_at.is_(None) & ~W.c.source.like("expiry:%"))
                | (W.c.error.is_not(None) & (W.c.finished_at > V.c.assessed_at))
            ),
        )
        .correlate(t, V)
        .exists()
    )
    return and_(
        V.c.tenant_id == t.c.tenant_id,
        V.c.subject_id == t.c.id,
        V.c.kind == kind,
        V.c.is_current.is_(True),
        V.c.valid_until > now,
        ~dirty,
    )


def summary(row):
    if row is None or row["revision"] is None:
        return RiskSummary(
            revision=None,
            level=None,
            rule_id=None,
            gaps=["pending"],
            assessed_at=None,
            valid_until=None,
        )
    return RiskSummary(**{k: row[k] for k in RiskSummary.model_fields})


class RiskService(BaselineService):
    async def list(self, tenant, query):
        try:
            async with self.transaction(tenant, readonly=True) as store:
                return await self._list(store, query)
        except SQLAlchemyError as exc:
            raise StoreError("service_unavailable", 503) from exc

    async def _list(self, store, query):
        now = await store.now()
        reader = PageReader(store, query.kind + "s")
        t = reader.table
        clauses, sort, sort_by, order = reader.selection(query)
        join = t.outerjoin(V, current_clause(t, query.kind, now))
        if query.ids:
            clauses.append(t.c.id.in_([UUID(i) for i in query.ids.split(",")]))
        if query.level:
            clauses.append(
                V.c.level.is_(None)
                if query.level == "pending"
                else V.c.level == query.level
            )
        if not query.sort_by:
            sort = case({"high": 3, "medium": 2, "low": 1}, value=V.c.level)
            sort_by = "risk"
        version = await reader.rows(
            select(t.c.id, V.c.revision, sort.label("position"))
            .select_from(join)
            .where(*clauses)
            .order_by(t.c.id)
        )
        token = digest([[str(r.id), r.revision, str(r.position)] for r in version])
        if query.cursor:
            previous, _, cursor = query.cursor.partition(".")
            if previous != token:
                raise StoreError("risk_changed", 409)
            point = lists.read_cursor(
                store.tenant_id,
                reader.kind,
                query.model_copy(update={"cursor": cursor}),
                "severity" if sort_by == "risk" else sort_by,
            )
            value = point.rank if sort_by in ("severity", "risk") else point.at
            clauses.append(lists.seek(sort, t.c.id, value, point.id, order))
        rows = await reader.rows(
            select(
                t,
                *(V.c[name] for name in RiskSummary.model_fields),
                sort.label("position"),
            )
            .select_from(join)
            .where(*clauses)
            .order_by(*lists.ordering(sort, t.c.id, order))
            .limit(query.limit + 1)
        )
        cursor = None
        if len(rows) > query.limit:
            rows = rows[: query.limit]
            cursor = (
                token
                + "."
                + lists.write_cursor(
                    store.tenant_id,
                    reader.kind,
                    query,
                    "severity" if sort_by == "risk" else sort_by,
                    rows[-1].id,
                    rows[-1].position,
                )
            )
        stats = await reader.stats()
        page_model = IncidentSubjectPage if query.kind == "incident" else SubjectPage
        page = page_model(
            kind=reader.kind,
            items=[await reader.view({c.name: r[c.name] for c in t.c}) for r in rows],
            total=stats["total"],
            filtered_total=len(version),
            overall_stats=stats,
            observed_at=now,
            next_cursor=cursor,
            next_before_id=None,
        )
        return RiskPage(page=page, levels={str(r.id): summary(r) for r in rows})

    async def detail(self, tenant, kind, subject_id, revision=None):
        try:
            async with self.transaction(tenant, readonly=True) as store:
                reader = PageReader(store, kind + "s", subject_id)
                await reader.subject()
                t = reader.table
                current = summary(
                    (
                        await reader.rows(
                            select(V)
                            .select_from(
                                t.outerjoin(
                                    V, current_clause(t, kind, await store.now())
                                )
                            )
                            .where(*store.where(t, t.c.id == subject_id))
                        )
                    )[0]
                )
                history = [
                    summary(r)
                    for r in await reader.rows(
                        select(V)
                        .where(
                            V.c.tenant_id == tenant,
                            V.c.kind == kind,
                            V.c.subject_id == subject_id,
                        )
                        .order_by(V.c.revision.desc())
                    )
                ]
                selected = (
                    current
                    if revision is None
                    else next((r for r in history if r.revision == revision), None)
                )
                if not selected:
                    raise StoreError("risk_revision_not_found", 404)
                factors = (
                    (
                        await store.db.execute(
                            text("""SELECT key,role,effect,reason,refs FROM socai2.risk_factors
                    WHERE tenant_id=:tenant AND kind=:kind AND subject_id=:id AND revision=:revision ORDER BY key"""),
                            {
                                "tenant": tenant,
                                "kind": kind,
                                "id": subject_id,
                                "revision": selected.revision,
                            },
                        )
                    )
                    .mappings()
                    .all()
                )
                return RiskDetail(
                    kind=kind,
                    subject_id=subject_id,
                    current=current,
                    selected=selected,
                    history=history,
                    factors=factors,
                )
        except SQLAlchemyError as exc:
            raise StoreError("service_unavailable", 503) from exc
