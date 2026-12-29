"""Conditional common domains need real joint interventions at both ends."""
from copy import deepcopy
import unittest

from scripts.v22_reader_branches import charts, observed_roles
from scripts.v22_role_removals import challenge, removed, qualify
from scripts.v22_transfer_scope import digest, predict, learn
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


def supplied():
    p = panel([(0, 1), (0, 2), (1, 2)])
    for f in [p["frame"]] + [a["frames"][-1] for a in p["arms"]]:
        f[0][12] = 3
    query = dict(frame=[[0, 3, 7, 7, 0]], commands=[[6, 3, 0]], menu=[6])

    def plan(builder):
        models, rules = builder([p])
        return dict(training=digest([p]), sections=models[0].get("sections", []), rules=rules,
                    commands=query["commands"], claims=predict(models, rules, query))

    return [p], query, plan(compile_roles), plan(learn)


class RoleRemovals(unittest.TestCase):
    def test_only_actual_interventions_can_be_withdrawn(self):
        panels, _, _, _ = supplied()
        tables = [observed_roles(panels[0])]
        self.assertRaisesRegex(ValueError, "unpaid", removed, panels, tables, {"forged"})
        snapshot = deepcopy(panels)
        self.assertEqual(removed(panels, tables, set(tables[0][1])), [])
        self.assertEqual(snapshot, panels)

    def test_deleting_support_rebuilds_the_application(self):
        training, target, current, prior = supplied()
        case = challenge(training, target, current, prior)
        self.assertEqual(case["claim"]["after"], [4, 4])
        self.assertEqual(case["trials"]["single"], case["trials"]["support"])
        self.assertEqual(len(case["trials"]["condition"]["events"]), 2)
        self.assertEqual(len(case["trials"]["activated"]["events"]), 3)
        self.assertEqual(case["trials"]["condition"]["result"], "lost")
        self.assertEqual(case["trials"]["activated"]["claims"], 0)
        self.assertIsNone(challenge(training, target, current, current))

    def test_mixed_folds_are_rejected(self):
        training, target, current, prior = supplied()
        self.assertRaisesRegex(ValueError, "sample", challenge, training, target, current, dict(prior, training="old"))
        self.assertRaisesRegex(ValueError, "sample", challenge, training, dict(target, commands=[]), current, prior)

    def test_relearning_a_constant_does_not_expand_an_existing_permission(self):
        old = dict(command=[6, 2, 0], members=[[2, 0], [3, 0]])
        claim = dict(old, rule="p", support=[1], after=[4, 4])
        proof = {"p": {"events": ["same", "other"]}}
        accepted = qualify(old, {"same"}, [(claim, proof)], {"revoked"})
        self.assertEqual(accepted, dict(status="accepted", after=[4, 4], covered=["same"]))
        replacement = dict(claim, support=[2], after=[7, 7])
        self.assertEqual(qualify(old, {"same"}, [(replacement, proof)], {"same"}),
                         dict(status="missing_support", after=None, covered=[]))
        self.assertEqual(qualify(old, {"same"}, [(replacement, proof), (claim, proof)], set())["status"],
                         "unresolved")
        self.assertRaisesRegex(ValueError, "withdrawn", qualify, old, {"same"}, [(claim, proof)], {"same"})
        self.assertRaisesRegex(ValueError, "request", qualify, old, {"same"},
                               [(dict(claim, members=list(reversed(old["members"]))), proof)], set())
