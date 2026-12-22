"""Audit the complete parent chain, raw quantifiers and real fitting calls."""

import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v21_cover_readers import verify_reader
from scripts.v21_generator_ledger import check_transition, logical_ledger
from scripts.v21_generator_lineage import active_lineage
from tests.bench.v14_computation_process import digest


def replay_cases(data):
    groups, records = data["groups"], data["records"]
    seen = set()
    for step in data["receipts"]:
        ref, event = step["ref"], step["event"]
        before, after = step["before"], step["after"]
        record = records[ref]
        invalid = set(step["invalid"])
        prior = logical_ledger(before)
        if ref not in seen:
            parent = active_lineage(prior, invalid, records.__getitem__)
            report = verify_reader(record, parent, prior, groups, invalid)
            seen.add(ref)
            yield report, record, parent, prior, groups, invalid
        ticket = (dict(version=1, event=event["event_id"], source=ref, results=step["results"],
                       before=digest(before), after=digest(after)) if before != after else None)
        check_transition(before, after, ticket, ref, event["event_id"], event["sequence"],
                         invalid, records.__getitem__, groups, record["game"])


class ReaderRevisionTests(unittest.TestCase):
    def test_keeps_weight_and_count_out_of_boolean_quotient(self):
        from scripts.v21_cover_revisions import truth_losses
        for kind in ("weighted", "count"):
            self.assertIn(4, truth_losses(dict(kind=kind, threshold=1)))
        for kind in ("all", "any"):
            self.assertTrue(set(truth_losses(dict(kind=kind, threshold=1))).isdisjoint({1, 4}))

    @unittest.skipUnless("TDDE_COVER_READER_CASES" in os.environ, "Julia cover reader transactions")
    def test_rebuild_comparisons_and_real_fit(self):
        data = json.loads(Path(os.environ["TDDE_COVER_READER_CASES"]).read_text())
        cases = list(replay_cases(data))
        self.assertEqual([x[0]["status"] for x in cases],
                         ["missing_parent", "missing_parent", "proposed", "verified", "adopted"])
        if "derivation" in cases[2][0]:
            _, record, *args = cases[2]
            for change in (lambda d: d.update(inherited=1),
                           lambda d: d.update(inversions=1),
                           lambda d: d["steps"][1].update(flip=False),
                           lambda d: d["steps"][0]["indices"].reverse(),
                           lambda d: d.update(source="changed")):
                altered = deepcopy(record)
                change(altered["discovery"]["reader_revision"]["derivation"])
                with self.assertRaises(ValueError):
                    verify_reader(altered, *args)
        for n, path, value in (
            (2, ("trials", 3, "counterexample"), []),
            (2, ("program", "body", "rules", 1, "kind"), "count"),
            (2, ("roots", 1, "target", "groups"), ["a"]),
            (2, ("price", "allocated"), False),
            (3, ("arms", 1, "supplied"), True),
            (3, ("arms", 2, "answers"), []),
            (3, ("arms", 0, "elapsed_ns"), -1),
            (3, ("proof",), "substituted"),
            (4, ("calls",), []),
            (4, ("calls", 0, "original"), "erased"),
            (4, ("calls", 0, "answers"), []),
        ):
            _, record, *args = cases[n]
            changed = deepcopy(record)
            row = changed["discovery"]["reader_revision"]
            for key in path[:-1]:
                row = row[key]
            row[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                verify_reader(changed, *args)
        _, active, parent, ledger, groups, _ = cases[4]
        for dependency in ("f", "pre-e", "pre-a"):
            with self.assertRaises(ValueError):
                verify_reader(active, parent, ledger, groups, {dependency})
        del data["receipts"][3]["after"]["fold/" + cases[2][0]["id"]]
        with self.assertRaises(ValueError):
            list(replay_cases(data))
