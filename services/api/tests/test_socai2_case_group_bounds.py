"""Synthesis bounds cover all legal citation selections, including heading changes."""

from itertools import product

import pytest
from app.socai2.baseline_store import encoded
from app.socai2.case_group_plan import _balanced_pair
from app.socai2.case_group_sources import additional_source_bytes, group_context, select
from app.socai2.case_group_synthesis import synthesis_input
from test_socai2_case_group_synthesis import PARTS, _case, _checked


def test_pair_keeps_strong_components_with_stable_ties():
    aliases = list("ABCDE")
    assert _balanced_pair(aliases, {"A", "C", "D"}) == [list("AB"), list("CDE")]
    assert _balanced_pair(aliases, {"A", "E"}) == [list("ABCD"), ["E"]]
    assert not _balanced_pair(aliases, {"A"})


@pytest.mark.parametrize("heading", ["", "字段", "调查记录" * 24])
@pytest.mark.parametrize("value", ["共同字段\n", ""])
def test_all_heading_and_shared_source_selections_fit_the_reservation(heading, value):
    # When A is absent, the ordinary line can restore the longer original title.
    passages = [
        {"kind": "heading", "text": heading},
        {"kind": "source", "text": "", "ids": ["A", "B"], "role": "observation",
         "owners": {"a": ["A"], "b": ["B"]},
         "shared": ({"a": 'a["A"] ', "b": "b[B] "}, value)},
        {"kind": "source", "text": "独立字段", "ids": ["C", "D"]},
        {"kind": "heading", "text": "另一段"},
        {"kind": "shared_limit", "text": "覆盖范围", "ids": ["B", "E"]},
        {"kind": "source", "text": "补充\\材料", "ids": ["E"]},
    ]
    ids = set("ABCDE")
    ctx = {"passages": passages, "source_map": dict.fromkeys(ids), "owner": dict.fromkeys(ids)}

    def size(selection):
        texts, _ = select(ctx, include=selection)
        return len(encoded("\n".join(texts)))

    if len(heading) > 50:
        assert size({"C", "E"}) > size(ids)
    for flags in product(range(3), repeat=len(ids)):
        # An original field, an optional addition, or unavailable in this selection.
        baseline = {s for s, f in zip(sorted(ids), flags, strict=True) if f == 2}
        visible = {s for s, f in zip(sorted(ids), flags, strict=True) if f}
        assert size(visible) - size(baseline) <= additional_source_bytes(ctx, baseline)


@pytest.mark.parametrize("stage", ["C3", "C6"])
def test_real_table_preserves_support_counter_and_exception_within_reservation(stage):
    ctx = group_context(stage, _case())
    budget = synthesis_input(ctx, PARTS)
    limit = len(encoded(budget["messages"])) + budget["extra_bytes"]
    checked = _checked(ctx, PARTS)
    choices = []
    for [alias] in PARTS:
        ids = [sid for sid, owner in ctx["owner"].items() if owner == alias]
        choices.append([(s, t) for s, t in product(ids, [None, *ids]) if s != t])
    assert all(choices)
    for pair in product(*choices):
        for part, (support, counter) in zip(checked, pair, strict=True):
            part["finding"] = '核' + '\x01' * 95
            [row] = part["members"]
            row.update(support=support, counterevidence=[counter] if counter else [], state="unresolved",
                       gap="identity", assessment="conflict" if counter else "unknown", exception=True)
        packet = synthesis_input(ctx, PARTS, checked)
        assert len(encoded(packet["messages"])) <= limit
        assert all(sid in packet["source_map"] for refs in pair for sid in refs if sid)
        for edge in packet["relations"]:
            assert edge["pending"] and {c for s, c in pair if c} <= set(edge["counter_ids"])


@pytest.mark.parametrize("heading", ["[" + "h" * 46 + "]", "\x01" * 12])
def test_optional_ordinary_row_can_restore_a_longer_character_heading(heading):
    ids = set("ABC")
    ctx = {"owner": dict.fromkeys(ids), "source_map": dict.fromkeys(ids), "passages": [
        {"kind": "heading", "text": heading},
        {"kind": "source", "text": "inline", "ids": ["C"]},
        {"kind": "source", "text": "", "ids": ["A", "B"], "role": "observation",
         "owners": {"a": ["A"], "b": ["B"]}, "shared": ({"a": "a[A] ", "b": "b[B] "}, "共同观察")},
    ]}

    def size(selection):
        text = "\n".join(["X", *select(ctx, include=selection)[0], "Y"])
        return len(encoded(text)), len(encoded(text).decode()), len(text)

    bound = additional_source_bytes(ctx, {"A"})
    for selected in ({"A", "C"}, ids):
        for before, after in zip(size({"A"}), size(selected), strict=True):
            assert after - before <= bound
