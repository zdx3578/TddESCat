import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from tests.bench.v21_order_context import original_context, original_peers, replay_context


class ContextTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("TDDE_CONTEXT_CASE"), "Julia context induction")
    def test_counterexample_and_application(self):
        packet = json.loads(Path(os.environ["TDDE_CONTEXT_CASE"]).read_bytes())
        info, rows = packet["info"], packet["records"]
        c = info["context"]
        ranks = replay_context(info, rows)
        self.assertEqual(len(ranks), len(info["eligible"]))
        if c["version"] == 2:
            self.assertIn([0, 2], c["answers"])
            self.assertIn([0, 1], c["answers"])
            split = c["tested"][c["answers"].index([0, 2])]
            self.assertEqual(ranks[split], 1)
            for field in ("used", "answers", "alternatives"):
                bad = deepcopy(info)
                bad["context"][field].pop()
                with self.assertRaises(ValueError):
                    replay_context(bad, rows)
            with self.assertRaises(ValueError):
                replay_context(dict(info, order_schema=7), rows)
        for k, r in zip(c["tested"], c["readings"], strict=True):
            frame = packet["frames"][k]
            self.assertEqual(original_context(frame, rows[k]["object"]["value"]["known"], r["origin"]),
                             r["entries"])
            self.assertEqual(original_peers(frame, rows[k]["object"]["value"]["known"], r["origin"]),
                             rows[k]["attribute"]["value"]["known"])
        self.assertEqual(len(replay_context(packet["other"], rows)), 3)
        if "positions" in packet:
            position = deepcopy(packet["positions"])
            self.assertEqual(len(replay_context(position, rows)), 3)
            position["spatial"]["conflicts"].clear()
            with self.assertRaises(ValueError):
                replay_context(position, rows)
        forged = deepcopy(packet["other"])
        forged["context"]["predicates"][0].pop("maximum")
        with self.assertRaises(ValueError):
            replay_context(forged, rows)
        bad = deepcopy(info)
        bad["context"]["alternatives"][0]["deletion"].clear()
        with self.assertRaises(ValueError):
            replay_context(bad, rows)
        c["ranks"][info["contrasts"]["ref"]] = 2
        with self.assertRaises(ValueError):
            replay_context(info, rows)
