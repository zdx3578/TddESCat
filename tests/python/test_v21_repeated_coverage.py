from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_action_category import verify_category
from scripts.v21_process_audit import Case, check_coverage


class RepeatedCoverage(unittest.TestCase):
    def setUp(self):
        self.reads = (-1,)*6 + (0,)
        self.slot = ("unknown", 0, 4, bytes([4]*12), (1, 2, 3), (2, -1, -1))
        self.old = (*self.slot[:-1], (1, -1, -1))
        frame = bytearray(self.slot[3])
        frame[5] = 9
        self.cases = [Case(label, object(), self.reads, (bytes(frame),)) for label in ("a", "b")]
        self.table = {self.old: self.cases}
        self.ticket = dict(version=51, coverage=None)

    def check(self, ticket):
        check_coverage(ticket, self.table, self.slot, self.reads, object())

    def test_public_receipt_projection(self):
        folder = (Path(__file__).resolve().parents[2] /
                  "docs/changelog/2026-12-26-V21共同程序与参照系/evidence/reset-coverage")
        data = json.loads((folder / "public.json").read_bytes())
        ticket = json.loads((folder / "ticket.json").read_bytes())
        head = data["head"]

        def flat(frame):
            return bytes(value for row in frame for value in row)

        def key(row):
            return tuple(row["action"][field] for field in ("id", "x", "y"))

        prefix = (head["game_id"], head["levels_completed"], len(head["frame"][-1][0]),
                  flat(head["frame"][-1]), tuple(sorted(head["available_actions"])))
        self.assertEqual(ticket["route"]["commands"], [list(key(row)) for row in data["choices"]])
        self.assertEqual(ticket["before"], head["event_id"])
        rows = {}
        for start, end in data["samples"]:
            self.assertEqual(start["event_id"], end["before_ref"])
            self.assertEqual(flat(start["frame"][-1]), prefix[3])
            row = Case(end["event_id"], start["event_id"], self.reads, tuple(map(flat, end["frame"])))
            rows.setdefault((*prefix, key(end)), []).append(row)
        check_coverage(ticket, rows, (*prefix, key(data["choices"][1])), self.reads, head["event_id"])
        self.assertEqual(verify_category(ticket["category"])["cap_equalizers"], 1)

    def test_compatibility_and_absence(self):
        self.check(dict(version=50))
        self.check(self.ticket)
        with self.assertRaises(ValueError):
            self.check(dict(version=51))

    @unittest.skipUnless(os.getenv("TDDE_COVERAGE_CASE"), "needs Julia coverage ticket")
    def test_reconstruct_unanswered_alternative(self):
        ticket = json.loads(Path(os.environ["TDDE_COVERAGE_CASE"]).read_bytes())
        self.check(ticket)
        self.assertTrue(ticket["coverage"]["issued"])
        if ticket["category"]:
            self.assertGreater(verify_category(ticket["category"])["cap_equalizers"], 0)
            bad = deepcopy(ticket)
            bad["category"]["equalizers"] = []
            with self.assertRaises(ValueError):
                self.check(bad)
        for key, value in (("issued", False), ("index", 1), ("alternative", [3, -1, -1]),
                           ("sources", ["a"]), ("base", 1)):
            bad = deepcopy(ticket)
            bad["coverage"][key] = value
            with self.assertRaises(ValueError):
                self.check(bad)
        for key, value in (("target", [[0, 1, 1, 2, 3]]), ("changed", True)):
            bad = deepcopy(ticket)
            bad["route"][key] = value
            with self.assertRaises(ValueError):
                self.check(bad)
        self.table[self.slot] = [Case("c", object(), self.reads, (self.slot[3],))]
        with self.assertRaises(ValueError):
            self.check(ticket)
        del self.table[self.slot]
        self.cases.pop()
        with self.assertRaises(ValueError):
            self.check(ticket)
