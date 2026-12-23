import copy
from itertools import combinations
import random
import unittest

from scripts.v21_membership import MembershipAudit
from scripts.v21_membership_refinement import (
    RevisionOutcomes, derive, first_collision, grouped, observe, permitted, revision, revision_cause, solve,
)
from tests.bench.v21_member_observer import FIELDS


def sample(i, n, saving, group=None, flag=False):
    return dict(group=group or f"g{i}", features=[flag, False, True, False, False], input_size=n,
                event=f"e{i}", order=i, direct_ns=100+saving, demand_ns=90, observe_ns=10)


def example():
    initial = [sample(1, 2, -80), sample(2, 3, -50)]
    validation = [sample(3, 6, 60), sample(4, 8, 90)]
    parent = dict(version=1, definition="prior", fields=[], cells=grouped(initial, []),
                  family="path", caller="guard", handler="handler")
    state = dict(discovery=initial, validation=validation, audit=[], phase="validation", program=parent)
    status, result = derive(parent, initial + validation)
    result.update(work=60, witness=[dict(conflict=[1, 3], cut=[6], omitted=[])])
    row = dict(event="point", status=status, entry=dict(parent="prior", discovery=2, validation=2, audit=0,
                                                       reason="no_verified_saving"), detail=result, ns=1, bytes=1)
    return state, row


class ObservationChange(unittest.TestCase):
    def test_price_inversion(self):
        state, row = example()
        self.assertEqual(revision_cause(state), "no_verified_saving")
        event = dict(event_id="point")
        original = copy.deepcopy(state)
        revision(state, row, event)
        program = state["program"]
        self.assertEqual(program["fields"], ["rows_at_most_3"])
        self.assertEqual(state["validation"], [])
        self.assertEqual(len(state["discovery"]), 4)
        self.assertEqual(row["detail"]["change"], dict(ns=38, changed=2, better=2, worse=0))
        self.assertEqual(permitted(program, [sample(5, 9, 50), sample(6, 11, 5)])[0]["ns"], 28)
        for alternate in (sample(6, 11, 5, "g5"), sample(6, 11, -5), sample(6, 3, 2)):
            self.assertEqual(permitted(program, [sample(5, 9, 50), alternate]), [])
        for k, v in (("thresholds", [8]), ("collision", [2, 3]), ("change", {}), ("witness", []),
                     ("witness", [dict(conflict=[1, 3], cut=[4, 6], omitted=[])])):
            corrupt = dict(row, detail={**row["detail"], k: v})
            with self.subTest(k=k), self.assertRaises(ValueError):
                revision(original, corrupt, event)
        for ancestor in (dict(parent="missing"), dict(validation=1), dict(reason="repeated_miss")):
            with self.assertRaises(ValueError):
                revision(original, dict(row, entry={**row["entry"], **ancestor}), event)
        with self.assertRaises(ValueError):
            revision(state, row, event)
        with self.assertRaises(ValueError):
            observe(sample(1, 3, -1), "rows_at_most_003")

    def test_revised_use_requires_a_later_grant_and_keeps_masks_frozen(self):
        state, row = example()
        event = dict(event_id="point", sequence=5)
        revision(state, row, event)
        outcomes = RevisionOutcomes()
        program = state["program"]
        outcomes.propose(event, row, program, False)
        with self.assertRaises(ValueError):
            outcomes.propose(event, row, program, False)
        self.assertEqual(outcomes.summary()[0]["priced_groups"], 0)
        state["validation"] = [sample(6, 9, 50), sample(7, 11, 5)]
        state["approval"] = dict(definition="valid", observer=program["definition"],
                                 approved=permitted(program, state["validation"]))
        with self.assertRaises(ValueError):
            outcomes.admit(event, state)
        outcomes.admit(dict(sequence=8), state)
        frozen = copy.deepcopy(outcomes.summary()[0]["masked_policies"])
        with self.assertRaises(ValueError):
            outcomes.compare(8, "review", state, sample(9, 5, 9), True)
        with self.assertRaises(ValueError):
            outcomes.compare(10, "review", state, sample(9, 5, 9), False)
        outcomes.compare(10, "review", state, sample(9, 5, 9), True)
        outcomes.compare(11, "dispatch", state, sample(10, 2, 31), False)
        report, = outcomes.summary()
        self.assertEqual(report["paired_selections"], 1)
        self.assertEqual(report["priced_groups"], 2)
        self.assertEqual(report["masked_policies"], frozen)
        self.assertEqual(report["paired_local_ns"], 9)
        self.assertEqual(report["fixed_price_parent_delta_ns"], 9)
        self.assertEqual([r["window"] for r in report["comparisons"]], ["review", "dispatch"])
        outcomes.retire(dict(sequence=11), state)
        with self.assertRaises(ValueError):
            outcomes.compare(12, "dispatch", state, sample(11, 6, 9), True)

    def test_guarded_stages(self):
        self.assertIsNone(revision_cause(dict(phase="discovery")))
        state, _ = example()
        state["phase"] = "ready"
        state["approval"] = dict(approved=[dict(key=[])])
        state["audit"] = [sample(7, 2, -50)]
        self.assertEqual(revision_cause(state), "measured_regression")
        state["approval"] = dict(approved=[])
        state["audit"] = [sample(7, 2, 50)]
        self.assertIsNone(revision_cause(state))
        state["audit"].append(sample(8, 10, 25))
        self.assertEqual(revision_cause(state), "repeated_miss")
        status, _ = derive(state["program"], state["audit"])
        self.assertEqual(status, "no_distinction")

    def test_interval_solver_against_finite_language(self):
        # Separate the small binary projection from the unbounded list
        # of interval cuts. Exhaust all sets on a small reproducible sample.
        rng = random.Random(217)
        for _ in range(90):
            edges = list(range(5))
            raw = []
            for bits in range(4):
                for n in range(6):
                    if rng.random() < 0.54:
                        raw.append(dict(features=[bool(bits & 1), bool(bits & 2), True, False, False],
                                        input_size=n, ns=rng.choice([-1, 1])))
            names = [*FIELDS[:2], *(f"rows_at_most_{v}" for v in edges)]
            options = []
            for k in range(len(names)+1):
                for subset in combinations(names, k):
                    if first_collision(raw, subset) is None:
                        options.append((k+int(any(f not in FIELDS for f in subset)), k,
                                        [names.index(f) for f in subset], list(subset)))
            self.assertEqual(solve(raw, edges), min(options)[-1])

    def test_protocol(self):
        ready = dict(member_observer_version=1, confirmation_source_version=2, member_review_version=1,
                     member_pair_version=1, member_checkpoint_version=1, member_revision_version=1)
        self.assertEqual(MembershipAudit(ready).revision, 1)
        for field in ("member_review_version", "member_checkpoint_version", "member_pair_version"):
            with self.assertRaises(ValueError):
                MembershipAudit({**ready, field: 0})
        with self.assertRaises(ValueError):
            MembershipAudit({**ready, "member_revision_version": True})
