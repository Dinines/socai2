"""Check War Room discovery against the published Case files, not case names or history."""

import json
import re
import tempfile
import unittest
from pathlib import Path

import update_processing_audit as site
from test_processing_audit_memory_fixture import snapshot


def room_ids(page):
    return json.loads(re.search(rb'id="audit-war-rooms">(.*?)</script>', page)[1])


class RoomIndexTest(unittest.TestCase):
    def test_same_case_different_snapshots_rebuild_without_changing_registration(self):
        data = snapshot()

        def load(folder):
            saved = data if folder.name == "second" else {**data, "artifacts": []}
            yield folder.name, "same-key", data["cases"][0]["id"], "title", saved, {}

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            index = output / "index.html"
            site.update([output / "first"], output, load_cases=load)
            self.assertEqual(room_ids(index.read_bytes()), [])
            original = site.existing(index)
            site.update([output / "second"], output, load_cases=load)
            current = site.existing(index)
            new_id, = current.keys() - original.keys()
            self.assertEqual(room_ids(index.read_bytes()), [new_id])
            self.assertEqual({k: current[k] for k in original}, original)
            saved = index.read_bytes()
            site.update([], output)
            self.assertEqual(index.read_bytes(), saved)

    def test_only_real_active_case_sections_including_staged_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            (output / "cases").mkdir()
            section = b'<section class="memory" id="memory-war-room"></section>'
            decoy = b'<style>#memory-war-room{}</style><a href="#memory-war-room"></a><section id="memory-changes">'
            case = {"scope_id": "case", "batch": "b", "key": "war-room", "started_at": None}
            records = {key: dict(case, id=key, detail=f"cases/{key * 64}.html") for key in "abcd"}
            records["c"]["scope_id"] = None
            records["d"]["detail"] = "../other.html"
            (output / records["a"]["detail"]).write_bytes(decoy)
            (output / records["c"]["detail"]).write_bytes(section)
            self.assertEqual(room_ids(site.registry_html(records, output, [])), [])
            pending = {records[k]["detail"]: section for k in "bd"}
            staged = site.registry_html(records, output, [], staged_files=pending)
            self.assertEqual(room_ids(staged), ["b"])
            (output / records["b"]["detail"]).write_bytes(section)
            self.assertEqual(site.registry_html(records, output, []), staged)
