"""Read synthetic batch exports through the same projection and renderer as 4177."""

import unittest
from uuid import uuid4

from test_processing_audit_memory_batches import fixture, page


def compressed(*, invalid=False):
    data, directory = fixture()
    from app.socai2.baseline_store import digest, encoded
    from app.socai2.investigation_compression import SHARED_INPUTS, share_observations

    records = {
        directory[row["id"]][0]: row
        for row in data["artifacts"]
        if row["id"] in directory
    }
    body = {n: row["content_json"] for n, row in records.items()}
    plan = body[2]["plan"]
    first, second, synthesis, _ = plan["steps"]
    source, counter = synthesis["field_refs"]
    duplicate, background = "q1.m4.1", "q1.m5.1"
    mapping = plan["mapping"]
    for ref in (source, counter):
        mapping[ref].update(alert_id=str(uuid4()), material_id=str(uuid4()), revision=2)
    mapping[duplicate] = {
        **mapping[source],
        "packet_number": 2,
        "alert_id": str(uuid4()),
        "material_id": str(uuid4()),
    }
    mapping[background] = {
        **mapping[source],
        "path": "/raw_json/<context>",
        "uses": ["context"],
        "alert_id": str(uuid4()),
        "material_id": str(uuid4()),
    }
    if invalid:
        del mapping[background]["material_id"]
    body[2]["material_digest"] = digest(mapping)
    for step, ref, direction in (
        (first, background, "context"),
        (second, duplicate, "support"),
    ):
        step["field_refs"].append(ref)
        body[10 * step["number"] + 1]["review"]["checks"].append(
            {"ref": ref, "direction": direction, "reason": "<reason>"}
        )
    synthesis["field_refs"] = first["field_refs"] + second["field_refs"]
    synthesis["inputs"].extend(SHARED_INPUTS)
    review = body[31]["review"]
    review["checks"] = body[11]["review"]["checks"] + body[21]["review"]["checks"]
    review["answer"]["checks"] = review["checks"]
    body[3]["questions"][0]["answer"] = review["answer"]

    def material(ref):
        field = {key: mapping[ref][key] for key in ("path", "role", "uses")}
        field.update(ref=ref, direction=field["uses"][0], reason="<reason>")
        if ref != background:
            field["value"] = "<counter>" if ref == counter else "字" * 500
        return {"alert": ref.split(".")[1], "fields": [field]}

    view = {
        "packets": [
            {"materials": [material(ref) for ref in step["field_refs"]]}
            for step in (first, second)
        ]
    }
    messages = [
        {"role": "system", "content": "<instructions>"},
        {"role": "user", "content": encoded(view).decode()},
    ]
    compact, metadata = share_observations(messages, view)
    request = body[30]["request"]
    request["compression"] = metadata.model_dump(mode="json")
    request["wire"] = {"messages": compact}
    request["measurement"]["body_sha256"] = digest(request["wire"])
    for row in records.values():
        row.update(
            size_bytes=len(encoded(row["content_json"])),
            sha256=digest(row["content_json"]),
        )
    return data, directory, metadata


class CompressionPageTest(unittest.TestCase):
    def test_keeps_each_source_and_count_on_the_synthesis_request(self):
        data, directory, metadata = compressed()
        first, second = page(data, directory)
        start, synthesis = first.split('data-batch-phase="synthesis"')
        self.assertNotIn("data-batch-compression", start + second)
        self.assertIn("请求原件 3 份 · 已返回 3 步", first)
        self.assertIn("data-batch-compression", synthesis)
        before, after = metadata.before_bytes, metadata.after_bytes
        self.assertIn(
            f'data-before-bytes="{before}" data-after-bytes="{after}"', synthesis
        )
        self.assertIn(f"{before} → {after} 字节", synthesis)
        self.assertIn(f"减少 {(before - after) / before:.1%}", synthesis)
        self.assertIn(f'data-compression-group="{metadata.groups[0].key}"', synthesis)
        self.assertEqual(synthesis.count("data-compression-ref="), 4)
        for ref, packet, mode in (
            ("q1.m1.1", 1, "shared"),
            ("q1.m4.1", 2, "shared"),
            ("q1.m2.1", 2, "direct"),
            ("q1.m5.1", 1, "locator"),
        ):
            row = synthesis.split(f'data-compression-ref="{ref}"')[1].split("</div>")[0]
            self.assertIn(f'data-compression-mode="{mode}"', row)
            self.assertIn(f"第 {packet} 批", row)
            self.assertIn("原始观察 v2", row)
            self.assertIn("/raw_json/&lt;", row)
            self.assertIn('<a href="#artifact-1">当轮取材原件</a>', row)
        self.assertIn('<a href="#artifact-30">请求原件</a>', synthesis)

    def test_old_or_unexecuted_synthesis_has_no_inferred_compression(self):
        for interrupted in (False, True):
            first, _ = page(*fixture(interrupted=interrupted))
            self.assertIn('data-batch-phase="synthesis"', first)
            self.assertNotIn("data-batch-compression", first)
            self.assertNotIn("data-compression-invalid", first)

    def test_missing_material_cannot_be_treated_as_a_source(self):
        data, directory, _ = compressed(invalid=True)
        first, second = page(data, directory)
        self.assertIn("data-compression-invalid", first)
        self.assertNotIn("data-compression-ref", first + second)
        self.assertNotIn("data-compression-invalid", second)
        self.assertIn("请求原件 3 份 · 已返回 3 步", first)
