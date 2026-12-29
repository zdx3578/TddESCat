"""区分已准备的原调用者、获选请求与同目标的其他命令。"""
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v22_generated_successors import branch, prior_arms, result


class HandOff(unittest.TestCase):
    def setUp(self):
        self.caller = [6, 3, 2]
        self.issued = [6, 3, 1]
        self.issue = dict(selected=self.issued, without=self.issued, served=False,
                          offer=dict(command=self.caller, kind="continue"), rebind=dict(status="natural"))

    def test_retained_winner_can_achieve_every_member_without_serving_the_caller(self):
        self.assertEqual(branch(self.caller, self.issue), ("declined", self.caller))
        self.assertEqual(result(True, True), "both")
        self.assertEqual(result(False, True), "alternative_only")
        self.assertEqual(result(None, False), "incomparable")
        with self.assertRaises(ValueError):
            branch(self.caller, dict(self.issue, served=True))

    def test_new_experiment_does_not_earn_an_old_handoff(self):
        old = dict(self.issue, without=[1, -1, -1], served=True, rebind=dict(status="rejected"),
                   offer=dict(kind="experiment", command=self.issued))
        self.assertEqual(branch(self.caller, old), ("rejected", self.caller))
        with self.assertRaises(ValueError):
            branch(self.caller, dict(self.issue, rebind=dict(status="rejected")))

    def test_only_issued_continuation_can_use_the_supplier_removal(self):
        record = dict(self.issue, selected=self.caller, served=True)
        self.assertEqual(branch(self.caller, record), ("issued", self.issued))
        with self.assertRaises(ValueError):
            branch(self.issued, record)

    def test_wire_index_uses_only_requests_and_a_matching_precommitment(self):
        from scripts.v22_forks import file_digest
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root/"commit.json").write_text("[]")
            seal = file_digest(root/"commit.json")
            with gzip.open(root/"old.jsonl.gz", "wt") as wire:
                for name, body in (("/api/scorecard/open", {}), ("/api/cmd/RESET", {"game_id": "a"}),
                                   ("/api/cmd/ACTION6", dict(game_id="a", x=3, y=2)),
                                   ("/api/scorecard/close", {})):
                    wire.write(json.dumps(dict(seal=seal, path=name, request=body))+"\n")
                    wire.write("opaque reply\n")
            index = prior_arms([root])
            self.assertIn(("a", ((0, -1, -1), (6, 3, 2))), index)
            self.assertNotIn(("a", ((0, -1, -1), (6, 3, 1))), index)
            (root/"commit.json").write_text("[0]")
            with self.assertRaises(ValueError):
                prior_arms([root])
