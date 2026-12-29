"""Conditional common domains need real joint interventions at both ends."""
import unittest

from scripts.v22_reader_branches import charts
from scripts.v22_transfer_scope import predict
from scripts.v22_partial_roles import compile_roles, sections, partitions


def panel(groups, *, changed=True):
    before = [0]*(6*len(groups))
    for j in range(len(groups)):
        before[6*j+1:6*j+3] = [7, 7]
    arms = []
    for j, keys in enumerate(groups):
        for i, key in enumerate(keys):
            after = before.copy()
            if i == 0 and changed:
                after[6*j+1:6*j+3] = [4, 4]
            arms.append(dict(command=[6, 6*j+1+key, 0], frames=[[after]]))
    return dict(frame=[before], arms=arms)


class PartialRole(unittest.TestCase):
    def test_no_individual_command_is_common_but_each_edge_is_paid(self):
        p = panel([(0, 1), (0, 2), (1, 2)])
        self.assertFalse(charts(p)["charts"])
        proof, = sections([p])
        self.assertEqual(proof["keys"], [[6, 0, 0], [6, 1, 0], [6, 2, 0]])
        self.assertEqual(proof["supports"], [[1, 2], [1, 3], [2, 3]])
        self.assertEqual(proof["edges"], [[1, 2, 1], [2, 3, 3]])
        self.assertEqual(proof["origins"], [[1, 1, 0], [1, 7, 0], [1, 13, 0]])
        report = {}
        programs, rules = compile_roles([p], report=report)
        self.assertEqual(report, dict(pairs=18, seeds=3, retained=6))
        test = dict(frame=[[0, 0, 7, 7, 0]], commands=[[6, 2, 0], [6, 3, 0], [6, 4, 0]], menu=[6])
        claims = predict(programs, rules, test)
        # The two observations at offset 1 disagree and cannot be resolved
        # by equal colours. A hypothetical answer is not an observation.
        self.assertEqual([c["after"] for c in claims], [[4, 4], None, [7, 7]])

    def test_unobserved_adjacency_never_joins_two_commands(self):
        self.assertEqual(sections([panel([(0,), (0,), (1,), (1,)])]), [])
        self.assertEqual(sections([panel([(0,), (0,), (2,), (2,)])]), [])
        self.assertEqual(sections([panel([(0, 1), (1, 2), (1, 2)], changed=False)]), [])

    def test_single_address_and_unsupported_edge_are_not_promoted(self):
        self.assertEqual(sections([panel([(0, 1)])]), [])
        proof, = sections([panel([(0, 1), (0, 2), (1, 3)])])
        self.assertEqual(proof["keys"], [[6, 0, 0], [6, 1, 0]])
        self.assertEqual(proof["edges"], [[1, 2, 1]])

    def test_precommitted_hash_split_is_strict(self):
        p = panel([(0, 1), (0, 2), (1, 2)])
        test = dict(commands=[a["command"] for a in p["arms"]], frame=p["frame"], menu=[6])
        for hashed in (False, True):
            keys = []
            for _, _, training, query in partitions([p], test, 5, hashed):
                keys.extend(query["commands"])
                for q in training:
                    self.assertTrue(all(a["command"] not in query["commands"] for a in q["arms"]))
            self.assertCountEqual(keys, test["commands"])

    def test_new_denominator_never_hides_dropped_or_additional_predictions(self):
        from scripts.v22_partial_roles import measure
        original = [dict(command=[6, x, 0], members=[[x, 0]], after=[1]) for x in (0, 1, 2)]
        baseline = original[:2]
        proposal = [dict(original[0], after=[2]), dict(original[1], after=None),
                    dict(original[2], after=[1]), dict(command=[6, 3, 0], members=[[3, 0]], after=[3])]
        replies = {(6, x, 0): [[1, 1, 1, 3]] for x in range(4)}
        result = measure(original, baseline, proposal, replies)
        self.assertEqual((result["reference"], result["additional"], result["additional_supported"]), (3, 1, 1))
        self.assertEqual((result["lost"], result["regressed"], result["absent"], result["new_supported"]),
                         (1, 1, 1, 1))
        self.assertEqual(result["supported"], 2)

    def test_fallback_only_reuses_nonconflicting_measured_programs(self):
        from scripts.v22_partial_roles import combine
        a, b, c = [dict(command=[6, x, 0], members=[[x, 0]], after=[1]) for x in (0, 1, 2)]
        self.assertEqual(combine([a, b], [c]), [a, b, c])
        self.assertEqual(combine([a, b], [dict(b, after=[2]), c]), [a, dict(b, after=None), c])
        self.assertEqual(combine([dict(a, after=None)], [a]), [dict(a, after=None)])

    def test_same_geometry_does_not_supply_different_input_colour(self):
        p = panel([(0, 1), (0, 2), (1, 2)])
        models, rules = compile_roles([p])
        target = dict(frame=[[0, 0, 7, 8, 0]], commands=[[6, 2, 0]], menu=[6])
        self.assertEqual(predict(models, rules, target), [])
        self.assertRaises(ValueError, compile_roles, [p, p])
        self.assertRaises(ValueError, compile_roles, [dict(p, answers=[])])
        self.assertRaises(ValueError, predict, models, rules, dict(target, answers=[]))

    def test_missing_data_are_not_failures_or_issuable_answers(self):
        from scripts.v22_partial_roles import gap, measure
        p = panel([(0,), (1,)])
        test = dict(frame=[[12, 0, 7, 7, 12]], commands=[[6, 2, 0]], menu=[6])
        typed = ((6, 2, 0), ((2, 0), (3, 0)))
        absent = ((6, 2, 0), ((0, 0), (4, 0)))
        self.assertEqual(set(row["status"] for row in gap([], [p], test, {typed, absent})),
                         {"unobserved", "single_origin"})
        claim = dict(command=[6, 2, 0], members=[[2, 0], [3, 0]], after=[4, 4])
        result = measure([claim], [claim], [claim], {(6, 2, 0): None})
        self.assertEqual((result["unknown"], result["refuted"], result["supported"]), (1, 0, 0))
        self.assertEqual((result["baseline_unknown"], result["baseline_refuted"]), (1, 0))
