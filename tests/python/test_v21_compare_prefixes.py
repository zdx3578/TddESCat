from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v21_compare_prefixes import compare


class PrefixComparison(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "blobs").mkdir()
        self.a, self.b = self.capture("a"), self.capture("b")

    def receipt(self, guid, action, phases=(1,), menu=(6,)):
        raw = dict(guid=guid, frame=[[[p]] for p in phases], full_reset=False,
                   game_id="game", action_input=dict(id=action["id"], data=action),
                   state="NOT_FINISHED", available_actions=menu, win_levels=2, levels_completed=0)
        data = json.dumps(raw).encode()
        ref = sha256(data).hexdigest()
        (self.root / "blobs" / ref).write_bytes(data)
        return ref

    def capture(self, name):
        rows, steps = [], []
        for i in range(1, 4):
            action = dict(id=6, x=i, y=2)
            rows.append(dict(event=f"e{i}", before=f"e{i-1}", step=i, action=action, key=[6, i, 2],
                             response=self.receipt(name, action), menu=[6], local_effect=1, after_level=0,
                             query_changed=False, query_baseline=action, control=False))
            steps.append(dict(event=f"e{i}", attempts=[1], services=[]))
        origin = dict(official={"game_id": "game"}, commit=name, source_sha256=name,
                      agent_template="a", diagnostic_overrides={}, earlier_charges=0)
        return dict(source=self.root, game="game", origin=origin, chain=name, budget=3, ordinary=3,
                    resets=[dict(event="e0", response_sha256=self.receipt(name, dict(id=0)))],
                    win=False, trace=rows, query_lineage=dict(steps=steps))

    def test_shorter_run_and_changed_cost(self):
        self.b["trace"].pop()
        self.b["query_lineage"]["steps"].pop()
        self.b["budget"] = self.b["ordinary"] = 2
        self.b["query_lineage"]["steps"][1]["attempts"] = [1, 2]
        report = compare(self.a, self.b)
        self.assertEqual(report["paired"], 2)
        self.assertIsNone(report["divergence"])
        self.assertEqual(report["totals"]["attempts"], [2, 3])
        self.assertEqual([r["unpaired"] for r in report["runs"]], [1, 0])

    def test_intermediate_phase_menu_or_click_stops_comparison(self):
        for phases, menu, x in (((2, 1), [6], 2), ((1,), [6, 7], 2), ((1,), [6], 4)):
            b = deepcopy(self.b)
            row = b["trace"][1]
            row["action"]["x"] = row["key"][1] = x
            row["response"] = self.receipt("b", row["action"], phases, menu)
            report = compare(self.a, b)
            self.assertEqual(report["paired"], 1)
            self.assertEqual(report["divergence"]["field"], "command" if x == 4 else "outcome")

    def test_reset_discontinuity_and_modified_original(self):
        self.b["resets"][0]["response_sha256"] = self.receipt("b", dict(id=0), (2,))
        self.assertEqual(compare(self.a, self.b)["divergence"]["field"], "reset")
        self.b["resets"] = self.a["resets"]
        self.b["trace"][1]["before"] = "hole"
        with self.assertRaisesRegex(ValueError, "reset"):
            compare(self.a, self.b)
        (self.root / "blobs" / self.a["trace"][0]["response"]).write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "blob changed"):
            compare(self.a, self.b)

    def test_earlier_reset_cannot_be_hidden_by_equal_final_reset(self):
        self.b["resets"].insert(0, dict(event="earlier", response_sha256=self.receipt("b", dict(id=0))))
        result = compare(self.a, self.b)
        self.assertEqual(result["paired"], 0)
        self.assertEqual(result["divergence"]["field"], "reset")

    def test_reject_repeated_chain_or_incompatible_build(self):
        with self.assertRaisesRegex(ValueError, "Repeated"):
            compare(self.a, self.a)
        self.b["origin"]["agent_template"] = "other"
        with self.assertRaisesRegex(ValueError, "Incompatible"):
            compare(self.a, self.b)
