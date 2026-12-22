import json
import os
from copy import deepcopy
from pathlib import Path
from unittest import TestCase

from scripts.v14_public_validation import semantic_digest
from scripts.v21_lift_conflicts import checked_lift_dispatch, checked_lift_family


class ContinuedSearch(TestCase):
    def setUp(self):
        if "TDDE_LIFT_CURSOR" not in os.environ:
            self.skipTest("Supply the result of tests/julia/v21_lift_cursor.jl")
        self.ledger = json.loads(Path(os.environ["TDDE_LIFT_CURSOR"]).read_bytes())

    @staticmethod
    def receive(index, row, previous):
        before = f"before-{index}"
        query = row["gap"]["query"]
        gap = dict(row["gap"], action=None, state=query["inputs"][0]["state"])
        frozen = dict(row, gap=gap, before_ref=before)
        checked_lift_dispatch(dict(abstract_query_obligations=[frozen]), dict(before_ref=before), cursors=previous)

    def test_resume_on_confirmed_prefix(self):
        cursors = {}
        self.assertGreater(len(self.ledger), 1)
        for i, row in enumerate(self.ledger):
            self.receive(i, row, cursors)
            self.assertEqual(bool(cursors), i < len(self.ledger)-1)
        with self.assertRaisesRegex(ValueError, "previous confirmed"):
            self.receive(1, self.ledger[1], {})
        trial = deepcopy(self.ledger[0])
        trial["goal"] = "other"
        with self.assertRaisesRegex(ValueError, "different goal"):
            self.receive(0, trial, {})

    def test_rehashed_cursor_does_not_pass(self):
        source = self.ledger[0]["gap"]["query"]
        for field in ("pending", "required", "seen", "cores", "cache"):
            altered = deepcopy(source)
            cursor = altered["search"]["cursor"]
            cursor["body"][field].pop()
            cursor["seal"] = semantic_digest(cursor["body"])
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "pending branch"):
                checked_lift_family(altered)
        for field in ("version", "prefix", "mapping", "allowed", "domain", "slices"):
            altered = deepcopy(source)
            scope = altered["scope"]
            if field == "version":
                scope["proof"]["versions"]["source"] = "b"
            elif field == "prefix":
                scope["prefix"].append(dict(action=[6, 1, 2], label="2"))
            elif field in ("mapping", "allowed"):
                scope[field][0]["commands"].clear()
            elif field == "domain":
                altered["domains"][0]["commands"].clear()
            else:
                altered["search"]["slices"] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                checked_lift_family(altered)
