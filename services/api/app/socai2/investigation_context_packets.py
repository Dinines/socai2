"""Build budgeted question views. Graph state contains only local keys and packet numbers."""

from collections import defaultdict

from .baseline_store import StoreError, digest, encoded
from .investigation_context_contracts import ContextPacket
from .investigation_context_history import recall_history
from .investigation_context_inputs import dependencies, material_fields, question_view
from .investigation_memory import active_fields
from .investigation_task_feedback import (
    attach_feedback,
    feedback_costs,
    feedback_for_questions,
)


def _groups(sizes, capacity):
    """Partition in source order. Encoded array members are comma-separated."""
    groups, group, used = [], [], 0
    for key, size in sizes.items():
        if size > capacity:
            return None
        if group and used + 1 + size > capacity:
            groups.append(group)
            group, used = [], 0
        used += size + int(bool(group))
        group.append(key)
    if group:
        groups.append(group)
    return groups


class ContextWork:
    def __init__(self, service, tenant, state, context, selections, materials, profile):
        self.service, self.tenant = service, tenant
        self.state, self.context, self.profile = state, context, profile
        self.selections = {f"q{i}": s for i, s in enumerate(selections, 1)}
        members = set().union(*(s.members for s in selections))
        self.alerts = {aid: f"a{i}" for i, aid in enumerate(sorted(members), 1)}
        self.materials = materials
        self.sources = {}
        self.questions, self.items, self.optional = {}, {}, {}
        self.history = None
        self.gaps = []
        self.plans, self.packets = {}, {}
        self._planned = False

    async def required(self):
        for alias, selection in self.selections.items():
            q = selection.memory
            self.questions[alias], self.sources[alias] = question_view(alias, selection)
            uses = dependencies(q, selection.previous)
            citations = defaultdict(dict)
            for ref in active_fields(q):
                citations[str(ref.alert_id)][ref.path] = ref.model_dump(mode="json")
            pending = set(q.pending_inflow_sequences)
            arrivals = {
                str(m.alert_id): batch.sequence
                for batch in self.state.inflows
                if batch.sequence in pending
                for m in batch.added
            }
            for aid in sorted(selection.members):
                self._member(alias, aid, citations[aid], uses[aid], arrivals.get(aid))
        return list(self.items)

    def _member(self, alias, aid, citations, uses, arrival):
        alert = self.context.alerts[aid]
        row = self.materials.get(aid)
        source = {
            "alert_id": aid,
            "material_id": (alert.material or {}).get("id"),
            "revision": (alert.material or {}).get("revision"),
            "inflow_sequence": arrival,
        }
        fields, missing = [], list(uses)
        if row is not None:
            fields, missing = material_fields(
                row, self.profile.observation_paths, uses, self.state._withdrawn
            )
        item = {"question": alias, "alert": self.alerts[aid]}
        if alert.alert.get("event_time") is not None:
            item["event_time"] = alert.alert["event_time"]
        if arrival is not None:
            item["new_alert_pending"] = True
        if not fields or missing:
            reason = "material_unavailable" if row is None else "fields_unavailable"
            item["gap"] = reason
            self.gaps.append(
                {
                    "question": alias,
                    "alert": self.alerts[aid],
                    "reason": reason,
                    "paths": missing,
                    "citations": [citations[p] for p in missing if p in citations],
                    "uses": {p: uses[p] for p in missing},
                }
            )

        # A long optional field must not hide a short counterexample from the
        # same alert. Split at field boundaries only when this member cannot fit.
        def record(group):
            key = f"m{len(self.items) + 1}"
            self.items[key] = {**item, "ref": key, "fields": group}
            paths = [f["path"] for f in group]
            self.sources[key] = {
                **source,
                "question": alias,
                "alert": self.alerts[aid],
                "paths": paths,
                "citations": [citations[p] for p in paths if p in citations],
                "uses": {p: uses[p] for p in paths if p in uses},
            }
            return key

        key = record(fields)
        if (
            len(fields) > 1
            and self._size([alias], [key], []) > self.profile.max_packet_bytes
        ):
            del self.items[key], self.sources[key]
            for field in fields:
                record([field])

    async def recall(self):
        if self.profile.use_history:
            # An explicitly withdrawn field must not return as a search topic.
            retired = {str(mid) for mid, _ in self.state._withdrawn}
            eligible = {
                aid
                for aid, row in self.materials.items()
                if str(row["id"]) not in retired
            }
            self.history = await recall_history(
                self.service, self.tenant, self.context, self.materials, eligible
            )
        else:
            self.history = {
                "status": "not_queried",
                "items": [],
                "gaps": [{"reason": "disabled"}],
            }
        for i, match in enumerate(self.history["items"]):
            for alias, selection in self.selections.items():
                owners = selection.members.intersection(match["alert_ids"])
                if not owners:
                    continue
                key = f"h{len(self.optional) + 1}"
                self.optional[key] = {
                    **match["view"],
                    "ref": key,
                    "question": alias,
                    "alerts": [self.alerts[aid] for aid in sorted(owners)],
                    "role": "historical_reference",
                }
                self.sources[key] = {
                    "history_index": i,
                    "bound_question_id": str(selection.memory.question_id),
                    "bound_question_version": selection.memory.version,
                    "reference_sha256": digest(match),
                    "question": alias,
                    "matched_alert_ids": sorted(owners),
                }
        return list(self.optional)

    def _view(self, questions, required, history):
        return {
            "questions": [self.questions[k] for k in questions],
            "materials": [self.items[k] for k in required],
            "history": [self.optional[k] for k in history],
        }

    def _size(self, *groups):
        return len(encoded(self._view(*groups)))

    def plan(self, required, history):
        if (
            self._planned
            or not self.questions
            or self.history is None
            or required != list(self.items)
            or history != list(self.optional)
        ):
            raise StoreError("memory_context_incomplete")
        self._planned = True
        limit = self.profile.max_packet_bytes
        from .investigation_reply_context import (
            question_reply_sizes,
            select_reply_inputs,
        )

        self.reply_inputs = select_reply_inputs(self.context, self.sources)
        costs = question_reply_sizes(self.reply_inputs, self.sources)
        self.feedback = feedback_for_questions(self.context, self.sources, self.alerts)
        for q, cost in feedback_costs(self.feedback).items():
            key = self.sources[q]["question_id"]
            costs[key] = costs.get(key, 0) + cost
        reserved = {}
        if self._size(list(self.questions), required, []) <= limit:
            self.plans[1] = (list(self.questions), required, [])
            reserved[1] = sum(costs.get(self.sources[q]["question_id"], 0) for q in self.questions)
        else:
            by_question = defaultdict(list)
            for key in required:
                by_question[self.items[key]["question"]].append(key)
            for alias, keys in by_question.items():
                base = self._size([alias], [], [])
                sizes = {}
                for key in keys:
                    size = len(encoded(self.items[key]))
                    if base + size > limit:
                        self.gaps.append(
                            {"reason": "packet_budget", "question": alias, "ref": key}
                        )
                        continue
                    sizes[key] = size
                groups = _groups(sizes, limit - base)
                # Leave space in each packet only if all mandatory fields still
                # fit in the original number of calls. Otherwise use spare space.
                cost = costs.get(self.sources[alias]["question_id"], 0)
                if cost and groups:
                    candidate = _groups(sizes, limit - base - cost)
                    if candidate and len(candidate) == len(groups):
                        groups = candidate
                for group in groups:
                    number = len(self.plans) + 1
                    self.plans[number] = ([alias], group, [])
                    reserved[number] = cost

        # Attach history only to a packet already containing the matching
        # alert and question. Never create an extra history-only packet.
        deferred = []
        sizes = {n: self._size(*groups) for n, groups in self.plans.items()}
        destinations = defaultdict(list)
        for n, (_, mandatory, _) in self.plans.items():
            if sizes[n] + reserved[n] <= limit:
                sizes[n] += reserved[n]
            for k in mandatory:
                m = self.items[k]
                destinations[m["question"], m["alert"]].append(n)
        for key in history:
            item = self.optional[key]
            candidates = defaultdict(set)
            for alert in item["alerts"]:
                for n in destinations[item["question"], alert]:
                    candidates[n].add(alert)
            for n, owners in candidates.items():
                extra = self.plans[n][2]
                # Keep the complete hit in the receipt, but never give a packet
                # references to members visible only in another packet.
                local = {**item, "alerts": sorted(owners)}
                size = len(encoded(local)) + int(bool(extra))
                if sizes[n] + size <= limit:
                    self.optional[key] = local
                    sizes[n] += size
                    extra.append(key)
                    break
            else:
                deferred.append(key)
        self.history["deferred"] = deferred
        return list(self.plans)

    def render(self, number):
        view = self._view(*self.plans[number])
        size = len(encoded(view))
        if size > self.profile.max_packet_bytes:
            raise StoreError("memory_context_budget")
        self.packets[number] = ContextPacket(number=number, view=view, bytes_used=size)

    def finish(self, completed):
        if (
            not self._planned
            or completed != list(self.plans)
            or set(self.packets) != set(self.plans)
        ):
            raise StoreError("memory_context_incomplete")
        packets = [self.packets[n] for n in completed]
        covered = [m["ref"] for packet in packets for m in packet.view["materials"]]
        blocked = [g["ref"] for g in self.gaps if g["reason"] == "packet_budget"]
        if sorted(covered + blocked) != sorted(self.items):
            raise StoreError("memory_context_incomplete")
        from .investigation_reply_context import attach_question_replies

        packets = attach_feedback(packets, self.sources, self.feedback, self.profile.max_packet_bytes)
        return attach_question_replies(
            self.context, packets, self.sources, self.profile.max_packet_bytes,
            selected=self.reply_inputs,
        )
