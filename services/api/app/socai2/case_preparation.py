"""A proactive opening creates a real Case without allocating any members."""
from sqlalchemy import Boolean, Integer, Text, column, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID, insert

from .baseline_store import C, StoreError
from .case_allocation import CI
from .case_opening_goal import created_case_id
from .case_preparation_contracts import CasePreparation
from .case_relations import record, replay
from .subject_risk import initialize

PREPARATIONS = table(
    "case_preparations",
    column("tenant_id", UUID),
    column("case_id", UUID),
    column("scope_version", Integer),
    column("scope", JSONB),
    column("status", Text),
    column("actor_id", UUID),
    column("origin", Text),
    column("increment_authorized", Boolean),
    column("reason", Text),
    schema="socai2",
)


async def create(store, request, actor):
    cid = created_case_id(store.tenant_id, request.operation_key)
    inserted = await store.one(
        insert(C).values(
            id=cid, tenant_id=store.tenant_id, continuation_root_case_id=cid, receiving_case_id=cid,
            title=request.title, description=request.goal, tags=[], created_by=actor.user_id,
        ).on_conflict_do_nothing(index_elements=[C.c.id]).returning(C.c.id)
    )
    await store.case(cid)
    if not inserted:
        prior = await replay(store, cid, request, actor, "proactive_case_created", CasePreparation)
        if prior is None:
            raise StoreError("operation_key_conflict")
        return prior

    await initialize(store, cid, actor_id=actor.user_id)
    receipt = CasePreparation(case_id=cid, origin="proactive", scope_version=1, status="pending", scope=request)
    await store.db.execute(insert(PREPARATIONS).values(
        tenant_id=store.tenant_id, case_id=cid, scope_version=receipt.scope_version,
        scope=request.model_dump(mode="json", exclude_none=True), actor_id=actor.user_id,
    ))
    return await record(store, cid, request, actor, "proactive_case_created", receipt)


async def current(store, case_id):
    p = PREPARATIONS
    return await store.one(select(p).where(*store.where(p, p.c.case_id == case_id))
                           .order_by(p.c.scope_version.desc()).limit(1))


async def scope_matches(store, run):
    """Object/time version is independent of the membership revision."""
    prep = await current(store, run["case_id"])
    if not prep:
        return True
    if prep["status"] != "started":
        return False
    from .investigation_plan import latest

    plan = await latest(store, run["case_id"])
    if not plan or plan["scope_version"] != prep["scope_version"]:
        return False
    context = await store.read_context(run["case_id"], run["id"])
    frozen = (context.update_context or {}).get("confirmed_plan") or {}
    return (frozen.get("scope_version") == prep["scope_version"]
            and frozen.get("plan_version") == plan["plan_version"])


async def read(store, case_id):
    case = await store.case(case_id, lock=False)
    row = await current(store, case_id)
    if row:
        return CasePreparation(case_id=case_id, origin=row["origin"], scope_version=row["scope_version"],
                               increment_authorized=row["increment_authorized"], reason=row["reason"],
                               status=row["status"], scope=row["scope"])
    # Ignore incident associations made after the original opening.
    root = case["continuation_root_case_id"] or case_id
    keys = (await store.db.execute(select(CI.c.source_operation_id).where(
        *store.where(CI, CI.c.case_id == root)))).scalars()
    incident = any(key and created_case_id(store.tenant_id, key) == root for key in keys)
    return CasePreparation(case_id=case_id, origin="incident" if incident else "alert",
                           scope_version=case["scope_revision"], status="not_required", scope=None)
