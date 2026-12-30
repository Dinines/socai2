"""Set SOCAI2_ACTIVITY_FLOW_PG to the isolated PG profile, then run this file with pytest.

Start from native rows representing committed Fusion membership, one fresh tenant
per scenario. No Kafka, Redis, model endpoint or external query service is used.
"""

import json
import os
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from ipaddress import IPv4Address
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from app.models import socai2 as m
from app.models.tenant import Tenant, User
from app.socai2 import (
    baseline_context,
    baseline_enrichment_sources,
    case_followup_output,
)
from app.socai2.analysis_case_executor import executors
from app.socai2.analysis_dispatch_store import DispatchRepository
from app.socai2.analysis_dispatch_types import Completion
from app.socai2.analysis_dispatcher import AttemptContext
from app.socai2.analysis_task_policy import AnalysisTaskPolicy
from app.socai2.analysis_task_store import S, T
from app.socai2.analysis_tasks import AnalysisTaskService
from app.socai2.baseline_analysis_contract import DOMAINS
from app.socai2.baseline_contracts import Actor
from app.socai2.baseline_store import BaselineStore, F, digest
from app.socai2.case_contracts import CaseCreate
from app.socai2.case_service import CaseService
from app.socai2.case_update_scanner import follow_current
from app.socai2.investigation_activity_store import (
    expand_activity_member,
    read_activity,
)
from app.socai2.investigation_activity_trigger_store import (
    read_progress,
    read_trigger,
    read_trigger_activity,
)
from app.socai2.investigation_memory import apply_change, prepare_inflow
from app.socai2.investigation_memory_contracts import OpenQuestion, WriteAnswer
from app.socai2.investigation_task_run import task_charges
from app.socai2.runtime_policy import active_policy
from socai2_test_model_view import synthetic_measure
from sqlalchemy import URL, insert, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

PROFILE = Path(__file__).resolve().parents[3] / "deploy/local-investigation"
SCENARIOS = ("legacy", "deadline", "exception")
PG_PROFILE = os.environ.get("SOCAI2_ACTIVITY_FLOW_PG")
REVIEW = "需核实连接结果及授权范围"


def _opinion(refs):
    return {
        "level": "medium",
        "reason": REVIEW,
        "source_refs": refs,
        "impact_basis": {"confirmed": [], "potential": []},
        "limitations": [REVIEW],
    }


def _sources(prepared, aliases):
    return {
        aid: next(
            key
            for key, item in prepared["source_map"].items()
            if item["alert_ids"] == [aid] and item["ref"]["role"] == "observation"
        )
        for aid in aliases
    }


def _case_answer(prepared, context):
    boundary = prepared["case_boundary"]
    aliases = {
        aid: ref
        for aid, ref in boundary["member_aliases"].items()
        if aid in context.alerts
    }
    sources = _sources(prepared, aliases)
    program = boundary.get("program_output") and "coverage_facts" in boundary
    analysis = {
        "summary": REVIEW,
        "findings": [],
        "conflicts": [],
        "followups": [],
        "domains": [
            {
                "name": name,
                "applicability": "undetermined",
                "reason": REVIEW,
                "alert_ids": [],
                "finding_ids": [],
                "limitations": [REVIEW],
            }
            for name in DOMAINS
        ],
        "members": [
            {
                "alert_id": alias,
                "state": "unresolved",
                "summary": REVIEW,
                "evidence_ids": [sources[aid]],
                "limitations": [REVIEW],
            }
            for aid, alias in aliases.items()
        ],
        "questions": [
            {
                "id": q.id,
                "state": "unresolved",
                "answer": REVIEW,
                "evidence_ids": [],
                "limitations": [REVIEW],
            }
            for q in context.questions
            if not (program and q.id == "coverage")
        ],
    }
    if boundary.get("stage") != "C6":
        return analysis
    refs = list(sources.values())
    final = {
        "analysis": analysis,
        "business_verdict": "needs_review",
        "severity_opinion": _opinion(refs),
        "conclusion": {
            "text": REVIEW,
            "state": "uncertain",
            "alert_ids": list(aliases.values()),
            "support_ids": refs,
            "limitations": [REVIEW],
        },
        "closing_note": REVIEW,
        "recommendations": [],
        "impact": {
            "summary": REVIEW,
            "alert_ids": [],
            "support_ids": [],
            "supported_changes": [],
            "cannot_generalize": [REVIEW],
            "next_steps": [],
        },
    }
    if case_followup_output.uses_final_statements(prepared):
        for q in analysis["questions"]:
            q["statements"] = [
                {
                    "state": "unresolved",
                    "text": q.pop("answer"),
                    "support_ids": q.pop("evidence_ids"),
                    "counter_ids": [],
                }
            ]
        closing = final["conclusion"]
        closing["statements"] = [
            {
                "state": "unresolved",
                "text": closing.pop("text"),
                "support_ids": closing.pop("support_ids"),
                "counter_ids": [],
            }
        ]
    prior = context.update_context["comparison_context"]
    comparison = {"state": prior["state"], "result_id": prior["comparison_result_id"]}
    if case_followup_output.restored_comparison(prepared, comparison) is None:
        final["comparison"] = {
            "kind": "not_comparable",
            "summary": REVIEW,
            "support_ids": [],
        }
    return final


class Gateway:
    """Reply using only aliases from the persisted request for this subject."""

    def __init__(self, flow, task):
        self.flow, self.task = flow, task
        policy = active_policy().model
        self.provider, self.model, self.schema_profile = (
            policy.protocol,
            policy.alias,
            policy.schema_profile,
        )

    async def configure(self, *_):
        return True

    async def measure(self, wire, stage):
        return {
            **await synthetic_measure(wire, stage),
            "output_tokens": wire["max_tokens"],
        }

    async def complete(self, wire, timeout):
        assert timeout > 0
        kind, sid = self.task["subject_type"], self.task["subject_id"]
        self.flow.calls[kind] += 1
        if (
            wire.get("response_format", {}).get("json_schema", {}).get("name")
            == "investigation_answers"
        ):
            from test_socai2_investigation_field_map import wire_rows

            questions = json.loads(wire["messages"][1]["content"])["questions"]
            body = {
                "answers": [
                    {
                        "question": q["ref"],
                        "verdict": "unresolved",
                        "answer": REVIEW,
                        "change_reason": REVIEW,
                        "gaps": [REVIEW],
                        "next_step": REVIEW,
                        "checks": [
                            {"ref": f["ref"], "direction": "context", "reason": REVIEW}
                            for item in q["materials"]
                            for f in item["fields"]
                        ],
                    }
                    for q in questions
                ]
            }
            wire_rows(wire, body["answers"])
        else:
            async with self.flow.read.transaction(
                self.flow.tenant, readonly=True
            ) as store:
                row = await store.one(
                    select(F)
                    .where(
                        *store.where(
                            F,
                            F.c[kind + "_id"] == sid,
                            F.c.kind == "model_request",
                        )
                    )
                    .order_by(F.c.captured_at.desc())
                    .limit(1)
                )
                saved = row["content_json"]
                prepared = saved["payload"] if kind == "case" else saved
                assert prepared["body"] == wire and digest(saved) == row["sha256"]
                if kind == "case":
                    body = _case_answer(
                        prepared, await store.read_context(sid, row["run_id"])
                    )
                elif kind == "incident":
                    aliases = prepared["incident_boundary"]["member_aliases"]
                    sources = _sources(prepared, aliases)
                    refs = list(sources.values())
                    body = {
                        "diagnosis": {
                            "summary": REVIEW,
                            "conclusion": REVIEW,
                            "source_ids": refs,
                            "limitations": [],
                        },
                        "members": [
                            {
                                "alert_ref": alias,
                                "state": "unresolved",
                                "assessment": REVIEW,
                                "source_ids": [sources[aid]],
                                "limitations": [],
                            }
                            for aid, alias in aliases.items()
                        ],
                        "findings": [],
                        "open_questions": [],
                        "severity_opinion": _opinion(refs),
                        "business_verdict": "needs_review",
                    }
                else:
                    ref = next(
                        k
                        for k, v in prepared["source_map"].items()
                        if v["ref"]["role"] == "observation"
                    )
                    body = {
                        "verdict": "needs_review",
                        "confidence": None,
                        "rationale": REVIEW,
                        "evidence_ids": [ref],
                        "recommendations": [],
                        "attck_mappings": [],
                    }
        return {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": json.dumps(body)},
                }
            ],
            "usage": {
                "prompt_tokens": 120,
                "completion_tokens": 80,
                "total_tokens": 200,
            },
        }


class Flow:
    def __init__(self, writer, reader, tenant, actor, scenario):
        self.tenant, self.actor, self.scenario = tenant, actor, scenario
        self.read = CaseService(async_sessionmaker(reader, expire_on_commit=False))
        self.tasks = AnalysisTaskService(
            async_sessionmaker(writer, expire_on_commit=False),
            AnalysisTaskPolicy.load(),
        )
        self.repo = DispatchRepository(self.tasks, tenant)
        name = "analysis-aic-executors" + ("" if scenario == "legacy" else ".activity")
        config = json.loads((PROFILE / f"{name}.example.json").read_text())
        config["investigation_policy_file"] = os.environ["SOCAI2_INVESTIGATION_POLICY"]
        self.executors = executors(config, self.tasks)
        self.incident, self.case = (
            self.executors["incident_diagnosis"],
            self.executors["case_investigation"],
        )
        assert self.case.incident_policy is self.incident.policy
        assert (self.incident.policy.activity is None) == (scenario == "legacy")
        self.service = self.case.service
        assert (
            isinstance(self.service, CaseService)
            and self.service.task_memory is not None
        )
        self.case.lake_factory = lambda _: SimpleNamespace(configured=lambda: False)
        self.iid = uuid4()
        self.src, self.dst = (
            str(IPv4Address("10.0.0.0") + (uuid4().int % (2**24 - 2) + 1))
            for _ in range(2)
        )
        port = 1024 + self.iid.int % 62000
        self.ports = (port, port + 1)
        self.calls = Counter()
        self.members = {}

    async def _empty_query(self, *_):
        return [], await self.repo.now()

    async def dispatch(self, tid):
        task = await self.repo.task(tid)
        assert (
            task["state"] == "accepted" and await self.repo.eligibility(tid) == "ready"
        )
        executor = self.executors[task["kind"]]
        await self.repo.enqueued(tid)
        prepared = await self.repo.prepare(task, started_at=await self.repo.now())
        material = await executor.load(task)
        attempt = await self.repo.begin(task, material, attempt_id=prepared["id"])
        assert attempt is not None
        before = self.calls[task["subject_type"]]
        with (
            patch.object(executor, "gateway_factory", lambda *_: Gateway(self, task)),
            patch.object(baseline_enrichment_sources, "connected", return_value=False),
            patch.object(baseline_enrichment_sources, "query", self._empty_query),
            patch.object(self.executors["alert_triage"], "query", self._empty_query),
        ):
            outcome = await executor.execute(
                AttemptContext(self.repo, task, attempt), material
            )
        await self.repo.finish(
            Completion(task, attempt["id"], await self.repo.now(), outcome)
        )
        result = await self.tasks.read_task(
            self.tenant, task["subject_type"], task["subject_id"], tid
        )
        return task, before, outcome, result

    async def execute(self, tid):
        task, before, outcome, result = await self.dispatch(tid)
        assert outcome.outcome == "completed"
        assert result["status"] == "completed" and len(result["attempts"]) == 1
        assert result["attempts"][0]["outcome"] == "completed" and result["results"]
        rid = result["latest_run_id"]
        async with self.read.transaction(self.tenant, readonly=True) as store:
            steps = m.RunSteps.__table__
            model_steps = await store.db.execute(
                select(steps.c.state).where(
                    *store.where(
                        steps,
                        steps.c.run_id == rid,
                        steps.c.kind == "model",
                        steps.c.state.not_in(["planned", "skipped"]),
                    )
                )
            )
            calls = list(model_steps.scalars())
            if task["subject_type"] == "case":
                charges = await task_charges(store, task["subject_id"], rid)
                calls.extend(c["state"] for c in charges if not c["not_executed"])
            assert calls and set(calls) == {"completed"}
            assert self.calls[task["subject_type"]] - before == len(calls)
        return rid

    async def add(
        self, port, *, exception=False, activity_observation=None,
        device_uid=None, device_name=None, source=None
    ):
        """Seed one committed member, preserving the original event and individual A task."""
        if not self.members:
            self.event_time = await self.repo.now()
        aid, mid = uuid4(), uuid4()
        source = source or "lyc" + self.iid.hex[:8]
        ocsf = {
            "class_uid": 4001,
            "activity_id": 1,
            "src_endpoint": {"ip": self.src},
            "dst_endpoint": {"ip": self.dst, "port": port},
            "connection_info": {"protocol_name": "tcp"},
            "status_id": 1 if exception else 2,
        }
        if activity_observation is not None:
            ocsf["activity"] = dict(activity_observation)
        if device_uid is not None:
            ocsf["device"] = {"uid": device_uid}
        if device_name is not None:
            ocsf.setdefault("device", {})["name"] = device_name
        raw = dict(source=source, connector_type=source, **ocsf)
        async with self.service.transaction(self.tenant) as store:
            if not self.members:
                await store.db.execute(
                    insert(m.Incidents).values(
                        tenant_id=self.tenant,
                        id=self.iid,
                        source_namespace="fusion.v1",
                        source_incident_id=str(self.iid),
                        title="网络连接活动",
                    )
                )
            await store.db.execute(
                insert(m.Alerts).values(
                    tenant_id=self.tenant,
                    id=aid,
                    source_namespace="fusion.v1",
                    source_identity_key=aid.hex,
                    connector_type=source,
                    title="网络连接",
                    event_time=self.event_time,
                    event_time_source="source",
                )
            )
            await store.db.execute(
                insert(m.AlertMaterials).values(
                    tenant_id=self.tenant,
                    id=mid,
                    alert_id=aid,
                    revision=1,
                    raw_text=json.dumps(raw),
                    raw_json=raw,
                    ocsf_json=ocsf,
                    detection={},
                    source_scope={},
                    retention={},
                    material_state="complete",
                )
            )
            await store.db.execute(
                update(m.Alerts)
                .where(m.Alerts.tenant_id == self.tenant, m.Alerts.id == aid)
                .values(latest_material_id=mid)
            )
            await store.db.execute(
                insert(m.IncidentAlerts).values(
                    tenant_id=self.tenant,
                    id=uuid4(),
                    incident_id=self.iid,
                    alert_id=aid,
                    membership_source="fusion",
                    linked_at=await store.now(),
                    correlation_basis={},
                    basis_version="unrecorded",
                    source_operation_id=uuid4(),
                )
            )
        self.members[aid] = mid
        submission = {
            "kind": "alert_triage",
            "subject_id": aid,
            "intent": "initial",
            "source": "ingress",
            "operation_key": aid,
        }
        tid = (await self.tasks.submit(self.tenant, **submission))["task_id"]
        await self.execute(tid)
        assert (await self.tasks.submit(self.tenant, **submission))["task_id"] == tid

    async def baseline(self):
        await self.add(self.ports[0])
        submitted = await self.tasks.submit(
            self.tenant,
            kind="incident_diagnosis",
            subject_id=self.iid,
            intent="initial",
            source="ingress",
            operation_key=uuid4(),
        )
        self.first_incident = await self.execute(submitted["task_id"])
        receipt = await self.service.create_case(
            self.tenant,
            CaseCreate(
                operation_key=uuid4(), title="连接结果核查", incident_ids=[self.iid]
            ),
            actor=self.actor,
        )
        self.cid = receipt.primary_case_id
        self.initial_run = await self.execute(
            receipt.allocations[0].initial_task.task_id
        )
        catalog = await self.read.read_investigation_catalog(
            self.tenant, self.cid, self.initial_run
        )
        assert set(catalog.scope.alert_ids) == set(self.members)
        assert catalog.incidents[0].source_run_id == self.first_incident
        question = next(
            q
            for q in catalog.questions
            if q.role == "business" and q.scope.kind == "whole_case"
        )
        await self.service.write_investigation_memory(
            self.tenant,
            self.cid,
            OpenQuestion(
                operation_key=uuid4(),
                run_id=self.initial_run,
                context_artifact_id=catalog.context_artifact_id,
                question_key=question.question_id,
                proposition="原范围内是否出现不同的连接结果",
                next_step=REVIEW,
            ),
            actor=self.actor,
        )
        (q,) = (
            await self.read.read_investigation_memory(self.tenant, self.cid)
        ).questions
        await self.service.write_investigation_memory(
            self.tenant,
            self.cid,
            WriteAnswer(
                operation_key=uuid4(),
                question_id=q.question_id,
                expected_version=q.version,
                verdict="unresolved",
                answer=REVIEW,
                change_reason=REVIEW,
                gaps=[REVIEW],
                next_step=REVIEW,
                support=[],
                counter=[],
            ),
            actor=self.actor,
        )
        self.original = await self.read.read_investigation_memory(self.tenant, self.cid)
        assert self.original.questions[0].applicability == "current"

    @property
    def subjects(self):
        return {"incident": self.iid, "case": self.cid}

    async def states(self):
        async with self.read.transaction(self.tenant, readonly=True) as store:
            return {
                kind: await store.one(
                    select(S).where(
                        *store.where(S, S.c.subject_type == kind, S.c.subject_id == sid)
                    )
                )
                for kind, sid in self.subjects.items()
            }

    async def task_ids(self):
        async with self.read.transaction(self.tenant, readonly=True) as store:
            rows = (
                (await store.db.execute(select(T).where(*store.where(T))))
                .mappings()
                .all()
            )
        alerts = [r for r in rows if r["subject_type"] == "alert"]
        assert len(alerts) == len(self.members) and {
            r["subject_id"] for r in alerts
        } == set(self.members)
        assert all(
            r["intent"] == "initial" and r["state"] == "completed" for r in alerts
        )
        return {
            row["id"]: row["subject_type"]
            for row in rows
            if row["subject_type"] != "alert"
        }

    async def scan(self, *, submitted=(), at=None):
        before, calls = await self.task_ids(), self.calls.copy()
        next_at = max(s["next_check_at"] for s in (await self.states()).values())
        self.clock = max(self.clock, next_at, at or next_at)
        for kind, executor in (("case", self.case), ("incident", self.incident)):
            counts = await executor.check_updates(self.tenant, self.clock)
            assert counts["checked"] == 1 and counts["submitted"] == int(
                kind in submitted
            )
        after = await self.task_ids()
        queued = {after[tid]: tid for tid in after.keys() - before.keys()}
        assert set(queued) == set(submitted) and len(after) == len(before) + len(
            submitted
        )
        assert calls == self.calls
        for kind, tid in queued.items():
            task = await self.tasks.read_task(
                self.tenant, kind, self.subjects[kind], tid
            )
            assert task["source"] == "periodic" and task["intent"] == "check"
            assert (
                task["status"] == "accepted"
                and not task["attempts"]
                and not task["results"]
            )
        return queued

    async def memory(self, count):
        assert not await follow_current(
            self.case, self.tenant, self.cid, automatic=True
        )
        current = await self.read.read_investigation_memory(self.tenant, self.cid)
        old = await self.read.read_investigation_memory(
            self.tenant, self.cid, sequence=self.original.sequence
        )
        assert old == self.original
        (original,), (question,) = old.questions, current.questions
        first = set(original.origin.scope.alert_ids)
        assert (
            current.sequence == old.sequence + count and len(current.inflows) == count
        )
        async with self.read.transaction(self.tenant, readonly=True) as store:
            rows = await store.db.execute(
                select(m.IncidentAlerts.alert_id, m.IncidentAlerts.incident_id).where(
                    m.IncidentAlerts.tenant_id == self.tenant
                )
            )
            assert set(rows) == {(aid, self.iid) for aid in self.members}
            assert await store.members(self.cid) == (
                set(self.members) if count else first
            )
        if not count:
            assert old == current
            return
        assert all(
            item.incident_id == self.iid and item.service_name
            for item in current.inflows
        )
        added = [member for item in current.inflows for member in item.added]
        assert len(added) == len(self.members) - len(first)
        assert {m.alert_id: (m.material_id, m.revision) for m in added} == {
            aid: (mid, 1) for aid, mid in self.members.items() if aid not in first
        }
        assert (
            question.origin == original.origin
            and question.version == original.version + count
        )
        assert question.pending_inflow_sequences == [
            item.sequence for item in current.inflows
        ]
        assert (
            question.applicability == "needs_review" and question.current_answer is None
        )
        assert question.previous_answer_sequences == [original.current_answer.sequence]
        room = await self.read.read_investigation_war_room(
            self.tenant, self.cid, since_sequence=old.sequence
        )
        (shown,) = room.questions
        assert shown.before.answer_sequence == original.current_answer.sequence
        assert shown.current.status == "needs_review" and shown.current.answer is None
        # Native C1 currently offers whole-Case questions only. Replay the same
        # arrivals against a closed-list scope in memory, never altering C1/PG.
        selected = old.model_copy(deep=True)
        origin = original.origin.model_copy(
            update={
                "scope": original.origin.scope.model_copy(
                    update={"kind": "selected_alerts"}
                )
            }
        )
        untouched = original.model_copy(update={"origin": origin})
        selected.questions[:] = [untouched.model_copy(deep=True)]
        for item in current.inflows:
            apply_change(selected, prepare_inflow(selected, item))
        assert selected.questions == [untouched]

    async def check_updates(self):
        if self.scenario == "legacy":
            for _ in range(2):
                await self.add(self.ports[1])
            # Both scans see the new scope before I has published an update.
            queued = await self.scan(submitted=("incident", "case"))
            await self.memory(1)
            await self.execute(queued["incident"])
            await self.memory(1)
            async with self.read.transaction(self.tenant, readonly=True) as store:
                for kind, sid in self.subjects.items():
                    assert await read_activity(store, kind, sid) is None
            return
        await self.activity_updates()

    async def records(self, phase, *, exception=False):
        """Read the committed decision and its own version, never the latest by assumption."""
        result = {}
        states = await self.states()
        async with self.read.transaction(self.tenant, readonly=True) as store:
            for kind, sid in self.subjects.items():
                row = (
                    await read_progress(store, states[kind])
                    if phase == "freeze"
                    else await read_trigger(store, kind, sid, phase=phase)
                )
                assert row is not None and row.phase == phase
                snapshot = await read_trigger_activity(store, row)
                assert set(snapshot["members"]) == set(map(str, self.members))
                stats = snapshot["statistics"]
                assert (
                    stats["alert_count"] == len(self.members)
                    and stats["unknown_count"] == 0
                )
                assert stats["distinct_object_count"] == min(len(self.members), 2)
                assert stats["independent_action_count"] is None
                (group,) = snapshot["groups"].values()
                assert group["divergent_results"] == exception
                assert sorted(v["count"] for v in group["results"].values()) == (
                    [1, len(self.members) - 1] if exception else [len(self.members)]
                )
                for aid, mid in self.members.items():
                    member = await expand_activity_member(
                        store, kind, sid, row.activity_id, aid
                    )
                    assert member["material_id"] == str(mid) and member["revision"] == 1
                    if kind == "incident":
                        assert member["triage"]["input_material_id"] == str(mid)
                    else:
                        assert "triage" not in member
                result[kind] = row
        return result

    async def activity_updates(self):
        initial = await self.records("freeze")
        assert initial["case"].run_id == self.initial_run
        assert initial["incident"].run_id == self.first_incident
        wait = timedelta(seconds=self.incident.policy.activity.max_wait_seconds)
        deadlines = {}
        for n in (1, 2):
            await self.add(self.ports[1])
            await self.scan()
            await self.memory(n)
            received = await self.records("scan")
            for kind, row in received.items():
                assert row.basis_attempt_id == initial[kind].attempt_id
                assert row.change == "accumulated" and row.decision.action == "wait"
                assert row.task_id is None
                if n == 1:
                    origin = row.observed_at
                    if kind == "incident":
                        links = m.IncidentAlerts.__table__
                        async with self.tasks.transaction(self.tenant, readonly=True) as store:
                            link = await store.one(select(links.c.linked_at).where(*store.where(
                                links, links.c.incident_id == self.iid,
                                links.c.alert_id == next(reversed(self.members)))))
                            origin = link["linked_at"]
                    deadlines[kind] = origin + wait
                assert row.decision.deadline_at == deadlines[kind]
                assert row.decision.first_pending_at == deadlines[kind] - wait

        # Same members and versions on the next eligible scan. No second
        # allocation, task, activity version or extension of the deadline.
        await self.scan()
        await self.memory(2)
        replay = await self.records("scan")
        for kind, row in replay.items():
            assert row.activity_id == received[kind].activity_id
            assert row.decision == received[kind].decision
        assert self.clock < min(deadlines.values())
        early = self.scenario == "exception"
        if early:
            await self.add(self.ports[0], exception=True)
        queued = await self.scan(
            submitted=self.subjects, at=None if early else max(deadlines.values())
        )
        await self.memory(2 + int(early))
        scans = await self.records("scan", exception=early)
        for kind, row in scans.items():
            assert row.task_id == queued[kind] and row.decision.action == "submit"
            if early:
                assert row.observed_at < deadlines[kind] and row.change == "material"
                assert "new_result" in row.reasons
            else:
                assert (
                    row.observed_at >= deadlines[kind]
                    and row.decision.reason == "activity_due"
                )
                assert row.activity_id == replay[kind].activity_id

        # Rechecking pending work cannot implicitly acknowledge or requeue it.
        await self.scan()
        pending = await self.records("scan", exception=early)
        for kind, row in pending.items():
            assert (
                row.decision.action == "skip" and row.decision.reason == "task_pending"
            )
            assert row.basis_attempt_id == initial[kind].attempt_id

        # Exercise both orderings. A Case can execute before the next I, or
        # discover a newly usable diagnosis between admission and C1.
        order = ("incident", "case") if early else ("case", "incident")
        runs = {kind: await self.execute(queued[kind]) for kind in order}
        final = await self.records("freeze", exception=early)
        for kind, row in final.items():
            assert (row.task_id, row.run_id) == (queued[kind], runs[kind])
            assert (
                row.activity_id == scans[kind].activity_id
                and row.decision.action == "submit"
            )
        case_run = runs["case"]
        catalog = await self.read.read_investigation_catalog(
            self.tenant, self.cid, case_run
        )
        (incident,) = catalog.incidents
        assert set(catalog.scope.alert_ids) == set(self.members)
        if early:
            assert incident.source_run_id == runs["incident"]
        else:
            assert not incident.units and incident.source_run_id is None
            later = await self.scan(submitted=("case",))
            late = (await self.records("scan"))["case"]
            assert (
                late.decision.reason == "incident_result" and late.change == "unchanged"
            )
            updated = await self.execute(later["case"])
            catalog = await self.read.read_investigation_catalog(
                self.tenant, self.cid, updated
            )
            assert catalog.incidents[0].source_run_id == runs["incident"]

        candidate = await self.read.read_investigation_task_memory(
            self.tenant, self.cid, queued["case"], case_run
        )
        assert candidate.state == "returned" and candidate.candidate_source is not None
        assert candidate.analysis.candidate_count == 1 and candidate.calls
        assert (
            candidate.questions[0].question_id == self.original.questions[0].question_id
        )
        await self.scan()
        await self.memory(2 + int(early))
        assert all(
            r.decision.action == "skip"
            for r in (await self.records("scan", exception=early)).values()
        )
        assert candidate == await self.read.read_investigation_task_memory(
            self.tenant, self.cid, queued["case"], case_run
        )
        async with self.read.transaction(self.tenant, readonly=True) as store:
            for kind, row in initial.items():
                first = await read_trigger_activity(store, row)
                assert len(first["members"]) == 1 and first["sequence"] == 1
                assert first["subject_id"] == str(self.subjects[kind])


async def run_checks(writer, reader, tenant, actor, *, scenario):
    """The isolated runner invokes this once per scenario, with a new tenant."""
    assert scenario in SCENARIOS
    flow = Flow(writer, reader, tenant, actor, scenario)
    flow.clock = await flow.repo.now()
    if flow.incident.policy.activity:
        # Fit two arrivals, a replay and a priority check before the deadline.
        # Only the isolated scheduler cadence changes, never the activity thresholds.
        interval = flow.incident.policy.activity.max_wait_seconds // 6
        flow.tasks.policy = replace(
            flow.tasks.policy,
            incident_check_interval_seconds=interval,
            case_check_interval_seconds=interval,
        )

    db_time, capture = BaselineStore.now, baseline_context.capture

    async def now(store):
        flow.clock = max(await db_time(store), flow.clock + timedelta(microseconds=1))
        return flow.clock

    async def timed_capture(*args, **kwargs):
        # C1 takes its own SQL clock_timestamp() independently of store.now.
        # Advance just that clock too, so a Run cannot predate its attempt.
        context = await capture(*args, **kwargs)
        return context.model_copy(
            update={"captured_at": max(context.captured_at, flow.clock)}
        )

    with (
        patch.object(BaselineStore, "now", now),
        patch.object(baseline_context, "capture", timed_capture),
    ):
        await flow.baseline()
        await flow.check_updates()


@asynccontextmanager
async def isolated_activity_pg(monkeypatch):
    path = Path(PG_PROFILE).resolve()
    assert path.is_relative_to(PROFILE.parents[1] / ".local/validation")
    url = URL.create("postgresql+asyncpg", **json.loads(path.read_text()))
    assert url.host in {"127.0.0.1", "::1", "localhost"}
    for variable, name in {
        "SOCAI2_ANALYSIS_TASKS_CONFIG_FILE": "analysis-tasks.json",
        "SOCAI2_CASE_ALLOCATION_CONFIG_FILE": "case-allocation.json",
        "SOCAI2_INVESTIGATION_POLICY": "investigation-policy-case-v1.toml",
        "SOCAI2_SUBJECT_RISK_CONFIG_FILE": "subject-risk.json",
        "SOCAI2_INVESTIGATION_MEMORY_PROFILE": "investigation-memory-context.json",
    }.items():
        monkeypatch.setenv(variable, str(PROFILE / name))
    active_policy.cache_clear()
    writer, reader = (create_async_engine(url, hide_parameters=True) for _ in range(2))
    tenant, user = uuid4(), uuid4()
    actor = Actor(user_id=user, name=user.hex[:12])
    try:
        async with writer.begin() as conn:
            await conn.execute(
                insert(Tenant.__table__).values(
                    id=tenant, name=tenant.hex, slug=tenant.hex
                )
            )
            await conn.execute(
                insert(User.__table__).values(
                    id=user,
                    tenant_id=tenant,
                    username=actor.name,
                    email=f"{user.hex}@{tenant.hex}.internal",
                    hashed_password=uuid4().hex,
                    is_active=False,
                )
            )
        yield writer, reader, tenant, actor
    finally:
        active_policy.cache_clear()
        await reader.dispose()
        await writer.dispose()


@pytest.mark.skipif(not PG_PROFILE, reason="isolated PG profile required")
@pytest.mark.parametrize("scenario", SCENARIOS)
async def test_activity_flow(scenario, monkeypatch):
    async with isolated_activity_pg(monkeypatch) as (writer, reader, tenant, actor):
        await run_checks(writer, reader, tenant, actor, scenario=scenario)
