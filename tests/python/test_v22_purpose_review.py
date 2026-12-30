"""Prevent a reversible preparation or an unsupported surrogate from becoming progress."""
import unittest
from copy import deepcopy

from scripts.v22_operational import digest
from tests.bench.v22_purpose_audit import cuts, denials, joint_inputs, support
from tests.bench.v22_purpose_review import assignment, assessment, bound_row, opportunity, protected


class VerifyDecision(unittest.TestCase):
    def test_assignment_requires_one_real_group_per_role(self):
        groups = dict(a="a", b="b", c="a", d=None)
        self.assertEqual(assignment([["a", "b"], ["c"]], groups), ["b", "c"])
        self.assertIsNone(assignment([["c"], ["a"]], groups))
        self.assertIsNone(assignment([["c"], ["d"]], groups))
        self.assertIsNone(assignment([["a"], ["new"]], groups))
        self.assertIsNone(assignment([], groups))
        self.assertIsNone(assignment([[]], groups))

    def test_preservation_is_a_temporal_conjunction(self):
        e = dict(phase=0, members=[[0, 1]], evidence=[dict(value=3, sources=["i"])])
        values = {"end": e}
        self.assertTrue(protected(values, [[0, 1, 3]]))
        self.assertFalse(protected(values, [[0, 1, 4]]))
        self.assertFalse(protected(values, [[0, 1, 3], [2, 0, 5]]))
        values["early"] = dict(e, phase=1, evidence=[dict(value=2, sources=["i"])])
        self.assertFalse(protected(values, [[0, 1, 3]]))
        self.assertFalse(protected({"early": dict(e, phase=1)}, [[0, 1, 3]]))

    def test_false_witness_or_same_confirmation_cannot_count_twice(self):
        a = [2, -1, -1]
        events = dict(m=dict(group="m", command=a), x=dict(group="m", command=a),
                      u=dict(group="u", command=a), y=dict(group="y", command=[3, -1, -1]))
        roles = [(a, ["m", "x"]), (a, ["x", "u", "y"])]
        self.assertIsNone(support(roles, events, {"m", "x", "y"}))
        paid = support(roles, events, set(events))
        self.assertEqual(paid["witnesses"], ["m", "u"])
        self.assertNotIn("y", paid["supports"])
        result = cuts(paid)
        self.assertIsNone(result["confirmation"]["m"])
        self.assertEqual(result["single"]["m"], ["x", "u"])
        self.assertEqual(result["complete"], [None, None])
        changes = list(denials(paid, events))
        self.assertEqual(len(changes), len({tuple(t["exclude"]) for t in changes}))
        self.assertTrue(any(t["exclude"] == ["m", "x"] for t in changes))
        self.assertTrue(any(t["exclude"] == ["m", "u", "x"] for t in changes))
        self.assertEqual(changes[-1]["exclude"], [])

    def test_joint_input_cannot_mix_past_events(self):
        table = dict(a=dict(phase=0, members=[[0, 0]], evidence=[dict(value=7, sources=["a"])]),
                     b=dict(phase=0, members=[[0, 1]], evidence=[dict(value=4, sources=["b"])]))
        inputs = [[0, 0, 7], [0, 1, 4]]
        self.assertEqual(joint_inputs(table, inputs), [])
        table["b"]["evidence"][0]["sources"].append("a")
        self.assertEqual(joint_inputs(table, inputs), ["a"])
        table["b"]["phase"] = 2
        self.assertEqual(joint_inputs(table, inputs), [])

    def test_switches_do_not_claim_observed_progress(self):
        args = dict(selected=[6, 10, 3], choice=[6, 10, 4], offered=[6, 10, 4],
                    ranked=True, removed=[6, 10, 3])
        self.assertEqual(opportunity(**args), "direct")
        self.assertEqual(opportunity(**dict(args, choice=[6, 10, 3])), "retained")
        self.assertEqual(opportunity(**dict(args, choice=None)), "unknown")
        self.assertEqual(opportunity(**dict(args, offered=None)), "withdrawal")
        self.assertEqual(opportunity(**dict(args, ranked=False)), "indirect")
        self.assertEqual(opportunity(**dict(args, removed=[6, 10, 4])), "indirect")

    def test_do_not_duplicate_satisfied_goals(self):
        e = dict(members=[[1, 0], [2, 0]], value=2)
        self.assertEqual(assessment(e, [[0, 2, 2]]), (2, 0))
        self.assertEqual(assessment(e, [[0, 1, 2]]), (1, 1))
        self.assertEqual(assessment(e, [[0, 1, 3]]), (0, 2))
        with self.assertRaises(ValueError):
            assessment(dict(e, members=[[1, 0], [1, 0]]), [[0, 1, 2]])

    def test_replacement_must_be_the_entire_probe(self):
        from scripts.v22_generated_routes import scope_of
        p = dict(kind="experiment", command=[6, 17, 5], plan=None, fresh=True,
                 effect=dict(members=[[1, 0]], value=2, guards=[], prior=1, phase=0, sources=["a", "b"]))
        p["scope"] = scope_of(p)
        p["proof"] = digest([p["scope"], p["effect"]["sources"], None])
        old = bound_row("now", p)
        self.assertFalse(old["control"])
        self.assertEqual(old["generated_probe"]["command"], [6, 17, 5])
        for field in ("proof", "scope", "command", "fresh"):
            bad = deepcopy(p)
            bad[field] = False if field == "fresh" else "wrong"
            with self.assertRaises(ValueError):
                bound_row("now", bad, claimed=old)


if __name__ == "__main__":
    unittest.main()
