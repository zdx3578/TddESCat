"""Opportunity comparisons require whole paired, precommitted actions."""
from unittest import TestCase

from tests.bench.v22_reversible_arms import comparison, learning


class Cost(TestCase):
    def test_target_and_background_distinguish_new_errors_from_earlier_repairs(self):
        before = [[1, 2, 3, 4, 5]]
        learned = [[2, 1, 3, 2, 4]]
        actual = [[2, 2, 1, 4, 4]]
        measured = learning(before, learned, actual, [[0, 0, 1], [1, 0, 2]])
        self.assertEqual(measured["all"], dict(previous=3, updated=3, changed=4, fixed=2, added=2, avoided=0))
        self.assertEqual(measured["goal"], dict(previous=1, updated=1, changed=2, fixed=1, added=1, avoided=0))
        self.assertEqual(measured["outside"], dict(previous=2, updated=2, changed=2, fixed=1, added=1, avoided=0))
        with self.assertRaisesRegex(ValueError, "member"):
            learning(before, learned, actual, [[0, 0, 1], [0, 0, 2]])

    def test_changed_and_declined_are_reported_in_offer_orientation(self):
        def branch(net, progress, outside):
            return dict(goal=dict(net=net, net_outside=outside, compatible=True, achieved=1),
                        progress=progress, reading=dict(all=dict(avoided=2, updated=4)), readiness="natural")
        generated = branch(0, 0, 2)
        original = branch(-1, 0, 1)
        arms = dict(selected=generated, alternative=original)
        opposite = dict(selected=original, alternative=generated)
        moved = comparison("selected", arms)
        self.assertEqual(moved, comparison("alternative", opposite))
        self.assertEqual(moved["net"], 1)
        self.assertEqual(moved["extra_outside"], 1)
        self.assertEqual(moved["progress"], 0)
        self.assertIsNone(comparison("selected", dict(arms, alternative=None)))
        self.assertIsNone(comparison("alternative", dict(arms, alternative=dict(goal=None))))

    def test_public_projection_cannot_hide_a_declined_case_change_the_role_or_strip_the_support(self):
        from copy import deepcopy
        from tests.bench.v22_reversible_arms import subset, project_outcomes
        data = dict(source="first", cases=[dict(step=1, plan="lhs"), dict(step=3, plan="rhs")])
        review = dict(source="other")
        shared = dict(game="g", prefix="p", actions=[[1, -1, -1], [2, -1, -1]], caller=[4, -1, -1],
                      claims=[dict(source="first", step=1, id="lhs")])
        declined = dict(shared, prefix="q", claims=[dict(source="first", step=3, id="rhs")])
        visible = dict(audits=[data], pairs={"a": shared, "b": declined}, credit=False)
        together = dict(shared, claims=[dict(source="other", step=1, id="x"), *shared["claims"]])
        frozen = dict(audits=[data, review], pairs={"a": together, "b": declined}, credit=False)
        indices = subset(visible, frozen)
        self.assertEqual(indices, {"a": [1], "b": [0]})
        self.assertEqual(project_outcomes(dict(records=[dict(pair="a", reviews=[3, 4])]), indices),
                         [dict(pair="a", reviews=[4])])
        for holder, key, replacement in (("a", "caller", [2, -1, -1]), ("a", "prefix", "q"),
                                         ("b", "claims", []), ("b", "actions", [[1, -1, -1]])):
            altered = deepcopy(frozen)
            altered["pairs"][holder][key] = replacement
            with self.assertRaisesRegex(ValueError, "different selected evidence"):
                subset(visible, altered)
        for changed in (dict(audits=[]), dict(credit=True), dict(pairs={"a": together})):
            with self.assertRaisesRegex(ValueError, "different selected evidence"):
                subset(visible, dict(frozen, **changed))
