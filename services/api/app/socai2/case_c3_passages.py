"""Select intact passages from the user message actually sent on the first C3 call."""
from copy import deepcopy

from .baseline_analysis_contract import AnalysisRejected
from .baseline_store import digest, encoded
from .citation_quality import FIELDS

VERSION = "socai2.c3-passages.v1"
PRIOR_IDENTITIES = {"members": "alert_id", "questions": "id", "findings": "id", "domains": "name", "conflicts": "id"}
PRIOR_PROSE = {"summary", "answer", "statement", "reason", "explanation", "limitations", "alternatives"}


def prior_message(prior, missing):
    """Share whole, identical prose fields among their original owners when shorter."""
    message = {"role": "prior_analysis", "retained_sections": prior, "requested_sections": missing}
    occurrences = {}
    for section, items in prior.items():
        if section not in PRIOR_IDENTITIES or section in missing:
            continue
        for i, item in enumerate(items):
            for field, value in item.items():
                if field in PRIOR_PROSE and value:
                    occurrences.setdefault((field, encoded(value)), []).append((section, i))

    groups = {}
    for (field, _), positions in occurrences.items():
        if len(positions) > 1:
            section, i = positions[0]
            groups.setdefault(tuple(positions), {})[field] = prior[section][i][field]
    if not groups:
        return message

    shared, sections = [], deepcopy(prior)
    for positions, fields in groups.items():
        owners = {}
        for section, i in positions:
            owners.setdefault(section, []).append(prior[section][i][PRIOR_IDENTITIES[section]])
        applies = {section: "all_listed" if len(ids) == len(prior[section]) else ids
                   for section, ids in owners.items()}
        entry = {"applies_to": applies, "fields": fields}
        if len(encoded(entry)) + 1 >= len(positions) * (len(encoded(fields)) - 1):
            continue
        shared.append(entry)
        for section, i in positions:
            for field in fields:
                del sections[section][i][field]
    if shared:
        compact = {**message, "retained_sections": sections, "shared_prior_fields": shared}
        if len(encoded(compact)) < len(encoded(message)):
            return compact
    return message


def visible_links(row, prose, parent):
    """Follow only producer-owned reference fields, never IDs found in prose."""
    links = list(prose.values())
    if parent:
        links.append(parent)
    resolutions = [row.get("prior_reference_resolution", {}),
                   *row.get("context_reference_resolution", {}).values(),
                   *row.get("prior_recommendation_reference_resolution", [])]
    for resolution in resolutions:
        visible = resolution.get("visible", [])
        if isinstance(visible, dict):
            for ids in visible.values():
                links.extend(ids)
        else:
            links.extend(visible)
    return list(dict.fromkeys(links))


def select_passages(request, messages, prior, missing):
    boundary = request["case_boundary"]
    index = boundary["c3_passages"]
    sources = request["source_map"]
    invalid = "c3_completion_passage_index_invalid"
    if (not isinstance(index, dict) or index.get("version") != VERSION
            or len(messages) not in {2, 3} or any(not isinstance(m, dict) or m.get("role") != "user" for m in messages[1:])):
        raise AnalysisRejected(invalid)
    body = messages[1].get("content")
    parts = index.get("parts")
    if not isinstance(parts, list) or not isinstance(body, str) or digest(body) != index.get("body_sha256"):
        raise AnalysisRejected(invalid)
    broad = bool(set(missing) - {"conflicts", "followups"})
    followups = "followups" in missing
    kinds = {"scope", "limits", "human_statements"}
    if broad or followups:
        kinds.update(("questions", "objects"))
    if broad:
        kinds.add("facts")

    pending = set()
    for rows in prior.values():
        if isinstance(rows, list):
            for row in rows:
                if isinstance(row, dict):
                    for field in FIELDS:
                        pending.update(sid for sid in row.get(field, []) if isinstance(sid, str) and sid in sources)
    members = {aid for f in prior.get("findings", []) for aid in f["alert_ids"]}
    answered = {q["id"] for q in prior.get("questions", []) if q.get("state") in {"answered", "not_applicable"}}
    continuing = {row["question_id"] for row in prior.get("followups", []) if "question_id" in row}
    qids = next((p.get("question_ids") for p in parts if isinstance(p, dict) and p.get("kind") == "questions"), None)
    selected, source_parts, ranges = set(), {}, []
    offset = 0
    for i, part in enumerate(parts):
        if (not isinstance(part, dict) or type(part.get("length")) is not int
                or part.get("kind") not in {"scope", "task", "questions", "objects", "limits", "facts",
                                            "source", "heading", "shared_limit", "human_statements",
                                            "predecessor_reference"}):
            raise AnalysisRejected(invalid)
        end = offset + part["length"]
        if end < offset or end > len(body) or (i and body[offset - 1] != "\n"):
            raise AnalysisRejected(invalid)
        ranges.append((offset, end))
        offset = end + 1
        if part["kind"] in kinds:
            selected.add(i)
        if part["kind"] in {"source", "shared_limit"}:
            heading = part.get("heading")
            if (type(heading) is not int or not 0 <= heading < i or parts[heading]["kind"] != "heading"
                    or not isinstance(part.get("ids"), list) or not part["ids"]
                    or any(not isinstance(sid, str) or sid not in sources for sid in part["ids"])):
                raise AnalysisRejected(invalid)
        if part["kind"] == "source":
            links = part.get("requires", [])
            counters = part.get("counter_members", [])
            if (not isinstance(links, list) or any(not isinstance(s, str) or s not in sources for s in links)
                    or not isinstance(counters, list) or any(not isinstance(a, str) for a in counters)):
                raise AnalysisRejected(invalid)
            for sid in part["ids"]:
                if sid in source_parts:
                    raise AnalysisRejected(invalid)
                source_parts[sid] = i
            if (broad or (followups and part.get("gap_context"))
                    or members.intersection(counters)):
                pending.update(part["ids"])
            citing = part.get("citing_questions", [])
            if (not isinstance(citing, list)
                    or any(not isinstance(q, str) or not isinstance(qids, list) or q not in qids for q in citing)):
                raise AnalysisRejected(invalid)
            if followups and any(q not in answered or q in continuing for q in citing):
                pending.update(part["ids"])
    if offset != len(body) + 1 or source_parts.keys() != sources.keys():
        raise AnalysisRejected(invalid)

    question_links = {}
    if "question_sources" in index:
        by_question = index["question_sources"]
        if (not isinstance(qids, list) or any(not isinstance(q, str) for q in qids)
                or not isinstance(by_question, dict) or not by_question.keys() <= set(qids)):
            raise AnalysisRejected(invalid)
        for qid, ids in by_question.items():
            if (not isinstance(ids, list) or not ids
                    or any(not isinstance(s, str) or s not in sources
                           or sources[s]["ref"]["type"] != "alert_material"
                           or sources[s]["ref"]["role"] != "observation" for s in ids)
                    or len(ids) != len(set(ids))):
                raise AnalysisRejected(invalid)
            if followups and (qid not in answered or qid in continuing):
                question_links[qid] = ids
                pending.update(ids)

    visible = set()
    while pending:
        sid = pending.pop()
        if sid not in source_parts:
            raise AnalysisRejected(invalid)
        i = source_parts[sid]
        if i not in selected:
            part = parts[i]
            selected.add(i)
            visible.update(part["ids"])
            pending.update(part.get("requires", []))
    for i, part in enumerate(parts):
        if part["kind"] == "shared_limit" and visible.intersection(part["ids"]):
            selected.add(i)
        if i in selected and "heading" in part:
            selected.add(part["heading"])
    text = "\n".join(body[start:end] for i, (start, end) in enumerate(ranges) if i in selected)
    if question_links:
        text += "\n[待核问题的对象线索｜按题引用实际用到的原字段；同一记录中的参与方不能单独证明跨成员联系]\n"
        text += "\n".join(qid + "：" + "、".join(ids) for qid, ids in question_links.items())
    result = [{"role": "user", "content": text}]
    if followups:
        result.extend(messages[2:])
    return result, {sid: item for sid, item in sources.items() if sid in visible}
