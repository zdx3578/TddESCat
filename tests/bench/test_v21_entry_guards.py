from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v14_construction_process import components
from tests.bench.v16_relation_evidence import entry_colors, guard_method_replay
from tests.bench.v21_entry_guards import check_entry_reads, check_entry_training, directional_candidates


class EntryGuards(unittest.TestCase):
    def test_entire_leading_edge_required(self):
        frame = [[0, 1, 9], [1, 9, 0]]
        self.assertEqual(entry_colors(frame, [[1, 1, 9]], "left"), {1})
        self.assertEqual(entry_colors(frame, [[1, 1, 9], [0, 1, 1]], "above"), {0, 1})
        self.assertIsNone(entry_colors(frame, [[2, 0, 9], [1, 1, 9]], "right"))
        self.assertIsNone(entry_colors(frame, [[2, 0, 9], [2, 0, 9]], "below"))

    @unittest.skipUnless(os.getenv("TDDE_ENTRY_CASE"), "Requires sealed directional guards")
    def test_publication_and_frozen_predecessor(self):
        packet = json.loads(Path(os.environ["TDDE_ENTRY_CASE"]).read_bytes())
        candidates = directional_candidates(packet)
        self.assertEqual([(c["entry_direction"], c["pigment"]) for c in candidates], [("left", 3), ("right", 0)])
        receipts = {}
        for name, x in (("yes", 1), ("mirrored", 3)):
            frame = [[0] * 7 for _ in range(6)]
            frame[2][2] = 9
            frame[2][x] = 3
            receipts["before" + name] = (dict(sequence=1), dict(frame=[frame]))
            receipts[name] = (dict(sequence=2, before_ref="before" + name), {})
        check_entry_training(packet, receipts.get, receipts)
        with self.assertRaisesRegex(ValueError, "future"):
            check_entry_training(packet, receipts.get, set(receipts) - {"yes"})
        missing = deepcopy(packet)
        missing["certificate"]["candidates"].pop()
        with self.assertRaisesRegex(ValueError, "unbound"):
            check_entry_training(missing, receipts.get, receipts)
        changed = deepcopy(packet)
        changed["certificate"]["candidates"][0]["pigment"] = 0
        with self.assertRaisesRegex(ValueError, "leading edge"):
            check_entry_training(changed, receipts.get, receipts)
        border = [[9, 0, 3]]
        values = [guard_method_replay(packet, c, border, dict(support=[[0, 0, 9]]), components) for c in candidates]
        self.assertEqual(values, ["unknown_truth", "proven"])
        read = dict(definition=candidates[0]["entry"]["stable_id"], certificate=packet["certificate_sha256"],
                    support=[[2, 2, 9]], truth="proven")
        event = dict(action={"id": 1}, before_ref="now")
        decision = dict(effect_declarations=[dict(**event, query_ref="q", relation_reads=[read])])
        prediction = dict(predicted_values={"claim-q": dict(relation_reads=[read])})

        def check(prior):
            check_entry_reads(decision, prediction, receipts[prior][1], event, lambda _: packet, receipts.get, receipts)

        check("beforeyes")
        with self.assertRaisesRegex(ValueError, "pixels"):
            check("beforemirrored")
        with self.assertRaisesRegex(ValueError, "pre-action"):
            prediction["predicted_values"]["claim-q"]["relation_reads"] = []
            check("beforeyes")
