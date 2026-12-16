import copy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from scripts.v19_checkpoint_pressure import answer_pressure, inspect_checkpoints


def graph():
    row = ["answer_map", ["ref", 2]]
    rows = [["array", 1, [6], [["ref", 1], ["ref", 3], ["ref", 3], ["ref", 4],
                                ["ref", 5], ["ref", 6]], False],
            ["tuple", ["e", ["symbol", "positive"], "q", ["symbol", "outside"]]],
            row, row, row, row, None, row]
    return dict(event="e-a", changes=dict(phase="source_semantics", reachable=6, examined=5),
                graph=dict(root=["ref", 1], nodes=len(rows), page_size=128, types="types", pages=["page"])), rows


class CheckpointPressureTest(unittest.TestCase):
    def test_only_root_reachable_maps_and_distinct_incoming_edges(self):
        manifest, rows = graph()
        result = answer_pressure(manifest, {"types": "[]", "page": json.dumps(rows)}.__getitem__)
        self.assertEqual(result["kinds"], dict(array=1, tuple=1, answer_map=4))
        self.assertEqual(result["ordered_snapshot_slots"], 1)
        self.assertEqual(result["multiple_incoming_maps"], 1)
        self.assertEqual(result["largest_group"], 4)
        self.assertEqual(result["repeated_snapshot_uses"], 3)
        self.assertFalse(result["dominant_repeated_answers"])

    def test_private_rows_are_not_dictionary_nodes(self):
        manifest, rows = graph()
        rows[5] = ["scalar_claims", [], [], [], [[1, 1, 1]] * 32, [1] * 32, [["ref", 2]]]
        result = answer_pressure(manifest, {"types": "[]", "page": json.dumps(rows)}.__getitem__)
        self.assertEqual(result["answer_maps"], 3)
        self.assertEqual(result["private_answer_rows"], 32)
        self.assertEqual(result["private_palette_slots"], 1)

    def test_incomplete_pages_and_false_counts(self):
        original, rows = graph()
        for modification in (["ref", 0], ["ref", 9], ["ref", 7], ["ref", 3], ["ref", True]):
            changed = copy.deepcopy(rows)
            changed[2] = ["answer_map", modification]
            with self.assertRaises(ValueError):
                answer_pressure(original, {"types": "[]", "page": json.dumps(changed)}.__getitem__)
        for count, page in ((5, rows), (6, rows[:-1])):
            original["changes"]["reachable"] = count
            with self.assertRaises(ValueError):
                answer_pressure(original, {"types": "[]", "page": json.dumps(page)}.__getitem__)

    def test_match_event_phase_step_and_page_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            blobs = root / "blobs"
            blobs.mkdir()

            def write(data):
                raw = json.dumps(data).encode()
                ref = sha256(raw).hexdigest()
                (blobs / ref).write_bytes(raw)
                return ref

            manifest, page = graph()
            digest = write(page)
            manifest["graph"].update(types=write([]), pages=[digest])
            head = dict(manifest=write(manifest), reachable=6, examined=5)
            actions = [dict(event="e-a", checkpoints=dict(source_semantics=head))]
            self.assertEqual(inspect_checkpoints(root, actions, [1])[0]["answer_maps"], 4)
            for steps in ([1, 1], [0], [2], [True]):
                with self.assertRaises(ValueError):
                    inspect_checkpoints(root, actions, steps)
            for key, changed in (("event", "e-other"), ("phase", "settled"), ("examined", 3)):
                damaged = copy.deepcopy(manifest)
                (damaged if key == "event" else damaged["changes"])[key] = changed
                head["manifest"] = write(damaged)
                with self.assertRaises(ValueError):
                    inspect_checkpoints(root, actions, [1])
            head["manifest"] = write(manifest)
            (blobs / digest).write_bytes(b"[]")
            with self.assertRaises(ValueError):
                inspect_checkpoints(root, actions, [1])
