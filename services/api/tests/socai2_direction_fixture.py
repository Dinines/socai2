"""Synthetic PG scenario for a fresh manual_http_site(..., with_catalog=True)."""

import json
from uuid import uuid4

from app.socai2.investigation_context_contracts import MemoryContextRequest
from app.socai2.investigation_hindsight_contracts import (
    MemoryRefreshRequest,
    RefreshReply,
    RefreshUsage,
)
from app.socai2.investigation_memory_contracts import FieldRef, WriteAnswer

# The fixture in test_socai2_activity_flow_pg seeds all these OCSF observations.
PATHS = (
    "/ocsf_json/src_endpoint/ip",
    "/ocsf_json/dst_endpoint/ip",
    "/ocsf_json/dst_endpoint/port",
    "/ocsf_json/connection_info/protocol_name",
    "/ocsf_json/status_id",
)


class DisagreeingPlugin:
    def __init__(self):
        self.calls = 0

    async def refresh(self, plan):
        self.calls += 1
        checks = {}
        units = {}
        for key, document in plan.documents.items():
            field = json.loads(document)
            path = field["path"]
            direction = {
                PATHS[0]: "counter",
                PATHS[1]: "counter",
                PATHS[2]: "support",
                PATHS[3]: "support",
                PATHS[4]: "counter",
            }.get(path, "context")
            checks[field["ref"]] = {
                "direction": direction,
                "reason": "模拟插件对本字段的方向意见",
            }
            units[key] = plan.previous_units.get(key, [uuid4().hex])
        return RefreshReply(
            execution="returned",
            content=" ".join(checks),
            structured_output={
                "q1": {
                    "verdict": "unresolved",
                    "answer": "模拟插件提示核对方向",
                    "change_reason": "需要逐项复核",
                    "checks": checks,
                    "gaps": ["行为范围尚缺说明"],
                    "next_step": "逐项核实",
                }
            },
            units=units,
            retired=sorted(plan.previous_units.keys() - units.keys()),
            facts=[ref for ids in units.values() for ref in ids],
            usage=RefreshUsage(
                stages=["synthesis", "extract"],
                model_calls=2,
                embedding_calls=0,
                input_tokens=10,
                output_tokens=10,
            ),
        )


async def next_packet(flow, qid):
    runtime = flow.service.task_memory
    state = await flow.read.read_investigation_memory(flow.tenant, flow.cid)
    question = next(q for q in state.questions if q.question_id == qid)
    receipt = await flow.service.prepare_investigation_context(
        flow.tenant,
        flow.cid,
        MemoryContextRequest(
            operation_key=uuid4(),
            run_id=question.origin.run_id,
            context_artifact_id=question.origin.context_artifact_id,
            expected_sequence=state.sequence,
            question_ids=[qid],
        ),
        actor=flow.actor,
        profile_path=runtime.profile.model_copy(update={"use_history": False}),
        workflow=runtime.workflow,
    )
    assert receipt.mode == "single" and receipt.coverage == "complete"
    return await flow.read.read_investigation_context(
        flow.tenant, flow.cid, receipt.artifact_id
    )


async def seed_disputes(flow):
    """Seed a fresh isolated case. Leave all manual choices unmade."""
    original = flow.original.questions[0]
    (material_id,) = flow.members.values()
    fields = [FieldRef(material_id=material_id, path=p) for p in PATHS]
    qid = original.question_id
    await flow.service.write_investigation_memory(
        flow.tenant,
        flow.cid,
        WriteAnswer(
            operation_key=uuid4(),
            question_id=qid,
            expected_version=original.version,
            verdict="unresolved",
            answer="合成原题待核",
            change_reason="核对连接方向",
            gaps=["缺少后续结果"],
            next_step="确认本次范围",
            support=[fields[0], fields[1], fields[3]],
            counter=[fields[2], fields[4]],
        ),
        actor=flow.actor,
    )
    packet = await next_packet(flow, qid)
    gateway = DisagreeingPlugin()
    receipt = await flow.service.refresh_investigation_question(
        flow.tenant,
        flow.cid,
        MemoryRefreshRequest(
            operation_key=uuid4(),
            prepared_artifact_id=packet.artifact_id,
            question_id=qid,
        ),
        actor=flow.actor,
        gateway=gateway,
    )
    assert gateway.calls == 1 and receipt.status == "needs_review"
    assert receipt.coverage == "complete"
    return qid, receipt.refresh_id
