import copy
import json
import os
import unittest
from pathlib import Path

from scripts.v19_method_order import checked_generator, generator_body


class CoverGeneratorTest(unittest.TestCase):
    @unittest.skipUnless(os.getenv("TDDE_PUBLICATION_CASES"), "Julia settlement and withdrawal")
    def test_transactions(self):
        from scripts.v21_generator_ledger import check_transition
        from tests.bench.v14_computation_process import digest
        data = json.loads(Path(os.environ["TDDE_PUBLICATION_CASES"]).read_bytes())
        if "claimed" not in data:
            self.skipTest("Original receipt predates ledger replay")
        groups = data["groups"]
        record = data["record"]
        def verify(prev, new, receipt, head="ref", withdrawn=()):
            check_transition(prev, new, receipt, head, "fresh", 6, set(withdrawn),
                             lambda ref: record, groups, "scope")
        def receipt(before, after, rows):
            return dict(version=1, event="fresh", source="ref", results=rows, before=digest(before),
                        after=digest(after))

        claim, retired = data["claimed"], data["retired"]
        commit = receipt({}, claim, data["results"])
        verify({}, claim, commit)
        verify(claim, claim, None)
        verify(claim, retired, receipt(claim, retired, data["withdrawals"]), withdrawn=["a"])
        with self.assertRaises(ValueError):
            verify({}, claim, commit, head=None)
        with self.assertRaises(ValueError):
            verify({}, {}, None)
        with self.assertRaises(ValueError):
            verify(claim, claim, commit)
        with self.assertRaises(ValueError):
            verify(claim, claim, None, withdrawn=["a"])
        forged = dict(claim)
        key = next(k for k in forged if k.startswith("claim/"))
        forged[key] = json.dumps(dict(json.loads(forged[key]), reads=[]))
        with self.assertRaises(ValueError):
            verify({}, forged, receipt({}, forged, data["results"]))

    @unittest.skipUnless(os.getenv("TDDE_PUBLICATION_CASES"), "Julia committed window")
    def test_window(self):
        from scripts.v21_cover_revisions import checked_revision_window

        fixture = json.loads(Path(os.environ["TDDE_PUBLICATION_CASES"]).read_bytes())
        record, groups = fixture["record"], fixture["groups"]
        checked_revision_window(record, groups, {})
        if "same" in fixture:
            repeated = fixture["same"]
            checked_revision_window(repeated, groups, {})
            stolen = copy.deepcopy(repeated)
            stolen["discovery"]["generator"]["version"] = 1
            with self.assertRaises(ValueError):
                checked_revision_window(stolen, groups, {})
            forged = copy.deepcopy(repeated)
            forged["discovery"]["generator"]["proposal"]["evidence"]["trials"][1]["counterexample"] = None
            with self.assertRaises(ValueError):
                checked_revision_window(forged, groups, {})
        for key, value in (("revision", True), ("frozen", True), ("raw_cutoff", "stale")):
            with self.assertRaises(ValueError):
                checked_revision_window(dict(record, **{key: value}), groups, {})
        groups["before-a"] = groups["before-b"]
        with self.assertRaises(ValueError):
            checked_revision_window(record, groups, {})

    @unittest.skipUnless(os.getenv("TDDE_REVISION_CASES"), "Julia revision receipts")
    def test_learned_rewrite_and_removal(self):
        from scripts.v21_cover_revisions import checked_controls, checked_deletion, replay_trials

        fixture = json.loads(Path(os.environ["TDDE_REVISION_CASES"]).read_bytes())
        for name, prefix, kind in (("a", "first", "all"), ("b", "second", "any")):
            roots = [dict(id=f"{prefix}-{i}", reader=dict(kind=kind, threshold=1),
                          rows=[[i], [i, i+1], [i+1]]) for i in (1, 2)]
            self.assertEqual(replay_trials(roots), fixture[name])
        samples = fixture["a"]["trials"]
        rule = checked_deletion(samples, fixture["direct"])
        problem = fixture["problem"]
        knowledge = dict(version=1, programs=[dict(op="different", outer="all", inner="any")],
                         sources=["k1", "k2"])
        controls = fixture["controls"]
        checked_controls(problem, controls, rule, knowledge)
        controls["removed"] = controls["arms"][2]
        with self.assertRaises(ValueError):
            checked_controls(problem, controls, rule, knowledge)
        samples[0]["accepted"] = False
        with self.assertRaises(ValueError):
            checked_deletion(samples, fixture["direct"])

    @unittest.skipUnless(os.getenv("TDDE_GENERATOR_CASES"), "Julia generator receipts")
    def test_replay_and_forgery(self):
        fixture = json.loads(Path(os.environ["TDDE_GENERATOR_CASES"]).read_bytes())
        problem = fixture["problem"]
        expected = generator_body("shared_minima")
        checked_generator(problem, fixture["standard"]["audit"], generator_body())
        checked_generator(problem, fixture["short"]["audit"], dict(
            expected, comparisons=["different"], quantifiers=["all"], recoveries=["requirement"]))
        audit = fixture["compact"]["audit"]
        checked_generator(problem, audit, expected)
        with self.assertRaises(ValueError):
            checked_generator(problem, audit, generator_body())
        for label in ("source", "recovery", "hit"):
            altered = copy.deepcopy(audit)
            call = altered["execution"]["calls"][-1]
            if label == "source":
                call["answer"]["deletion"][0]["source"] = "second"
            elif label == "recovery":
                call["recovery"][0] = 2
            else:
                call["hit"] = not call["hit"]
            with self.assertRaises(ValueError):
                checked_generator(problem, altered, expected)
        stop = fixture["stopped"]["audit"]
        checked_generator(problem, stop, expected, 4)
        stop["execution"]["interrupted"]["row"] = 1
        with self.assertRaises(ValueError):
            checked_generator(problem, stop, expected, 4)
