"""Discover a shared edit and refuse to score a held command as a new training row."""
from copy import deepcopy
import unittest

from scripts.v22_whole_role import shared, project, sample, combine, compare, discover


def panel(u, *, stable=True):
    initial = [0]+[9]*u+[3]*(4-u)+[9, 9, 5]
    arms = []
    for j in (0, 1):
        after = initial.copy()
        if not j or stable:
            after[u] = 3
        after[-1] = 5+j
        arms.append(dict(command=[6, j, 0], frames=[[after]]))
    return dict(frame=[initial], arms=arms)


class SharedTransitions(unittest.TestCase):
    def test_common_transition_discovers_a_moving_target(self):
        rules = shared([panel(3), panel(2)])
        self.assertEqual(len(rules), 1)
        proof = rules[0]["proof"]
        self.assertEqual(proof["status"], "narrowed")
        self.assertEqual([proof["ports"][i-1] for i in proof["keys"][0]], [[1, 0]])
        forecast = project(rules, panel(1)["frame"])
        self.assertEqual(forecast["edits"], [[1, 0, 9, 3]])
        self.assertTrue(proof["deletions"][0])
        self.assertRaises(ValueError, shared, [panel(3), panel(3)])

    def test_missing_replication_cannot_authorize_an_invariant(self):
        self.assertEqual(shared([panel(3)]), [])
        self.assertEqual(shared([panel(3), panel(2, stable=False)]), [])
        self.assertEqual(shared([panel(3), dict(panel(2), arms=panel(2)["arms"][:1])]), [])
        extra = dict(panel(2), answers=[])
        self.assertRaises(ValueError, shared, [panel(3), extra])

    def test_command_partition_is_deterministic_and_disjoint(self):
        labels = {(6, i, 0): "change" if i < 5 else "hold" if i < 12 else "uncertain" for i in range(15)}
        sample1 = sample(labels)
        self.assertEqual(sample1, sample(dict(reversed(list(labels.items())))))
        study = set(map(tuple, sample1["study"]))
        held = set(map(tuple, sample1["held"]))
        self.assertFalse(study & held)
        self.assertEqual((len(study), len(held)), (6, 4))
        self.assertEqual([sum(labels[c] == "change" for c in g) for g in (study, held)], [3, 2])
        self.assertTrue(all(labels[c] != "uncertain" for c in study | held))

    def test_incompatible_edits_are_not_silently_overwritten(self):
        before = [[0, 9, 7, 7]]
        part = [[1, 0, 9, 3]]
        candidate = dict(members=[[2, 0], [3, 0]], after=[1, 1])
        row = combine(before, part, [candidate])
        self.assertEqual(row["edits"], [[1, 0, 9, 3], [2, 0, 7, 1], [3, 0, 7, 1]])
        conflict = dict(members=[[1, 0]], after=[2])
        result = combine(before, part, [candidate, conflict])
        self.assertEqual(result["conflicts"], [[1, 0]])
        self.assertIsNone(result["edits"])
        self.assertIsNone(combine(before, part, [dict(candidate, after=None)])["edits"])
        self.assertRaises(ValueError, combine, before, [[1, 0, 8, 3]], [candidate])

    def test_whole_image_counts_old_failures_and_missing_branches(self):
        query = dict(frame=[[0, 9, 7, 7]], menu=[6], commands=[[6, i, 0] for i in range(3)])
        plans = [dict(command=c, edits=[[1, 0, 9, 3]]) for c in query["commands"]]
        replies = {(6, 0, 0): [[0, 3, 7, 7]], (6, 1, 0): [[0, 3, 7, 5]], (6, 2, 0): None}
        result = compare(query, plans, replies)
        self.assertEqual((result["issued"], result["unknown"], result["exact"], result["errors"]), (3, 1, 1, 1))
        self.assertRaises(ValueError, compare, query, plans[::-1], replies)
        weaker = deepcopy(plans)
        weaker[1]["edits"] = None
        masked = compare(query, weaker, replies)
        self.assertEqual((masked["withheld"], masked["exact"]), (1, 1))
        self.assertRaises(ValueError, discover, [panel(3), panel(2)], dict(query, answer=[]))

    def test_independent_emission_refuses_altered_training_or_outcome(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v21_capture_identity import action_category_identity, file_digest
        from scripts.v22_whole_trials import compile_plan

        plans = [panel(3), panel(2)]
        query = dict(menu=[6], frame=panel(1)["frame"], commands=[[6, 3, 0]])

        def compiler(training, request, output):
            expected = dict(training=file_digest(training), application=file_digest(request),
                            backend=action_category_identity(), **discover(plans, query))
            output.write_text(json.dumps(expected))

        with TemporaryDirectory() as d:
            directory = Path(d)
            issued, signed = compile_plan(directory, compiler, plans, query)
            self.assertTrue(all(file_digest(directory/(k+".json")) == v for k,v in signed.items()))
            self.assertEqual(compile_plan(directory, None, plans, query), (issued, signed))
            self.assertEqual(issued["forecasts"][0]["edits"], [[1, 0, 9, 3]])
            issued["forecasts"][0]["edits"][0][3] = 2
            (directory/"issued.json").write_text(json.dumps(issued))
            self.assertRaisesRegex(ValueError, "changed", compile_plan, directory, None, plans, query)
        with self.assertRaisesRegex(ValueError, "reused"):
            discover(plans, dict(query, commands=[[6, 1, 0]]))

    def test_joint_change_and_renewal_denominators(self):
        from scripts.v22_whole_trials import contrast
        frame = [[0, 9, 7, 7]]
        commands = [[6, 0, 0], [6, 1, 0], [6, 2, 0], [6, 3, 0]]
        query = dict(frame=frame, menu=[6], commands=commands)
        shared = [[1, 0, 9, 3]]
        extra = [2, 0, 7, 1]
        prior = dict(forecasts=[dict(command=c, edits=shared+[extra]) for c in commands],
                     common=dict(edits=shared, missing=[]), claims=[])
        updated = dict(prior, forecasts=[dict(command=c, edits=shared if i != 2 else None)
                                        for i, c in enumerate(commands)])
        responses = {(6, 0, 0): [[0, 3, 7, 7]], (6, 1, 0): [[0, 3, 1, 7]],
                     (6, 2, 0): [[0, 3, 7, 7]], (6, 3, 0): None}
        result = contrast(query, prior, updated, responses)
        seen = result["difference"]
        self.assertEqual((seen["exact_gained"], seen["exact_lost"], seen["dropped"], seen["unknown"]), (1, 1, 1, 1))
        self.assertEqual(result["revised"]["combined"]["withheld"], 1)

    def test_disjoint_fit_chooses_only_from_first_cohort(self):
        from scripts.v22_whole_trials import fit_choice, apply_choice
        commands = [[6, i, 0] for i in range(5)]
        shared = [[1, 0, 9, 3]]
        extra = [2, 0, 7, 1]
        plan = dict(proposal=dict(study=commands[:2], held=commands[2:]),
                    forecasts=[dict(command=c, roles=i+1, edits=shared+[extra] if i != 4 else shared)
                               for i, c in enumerate(commands)], common=dict(edits=shared, missing=[]))
        frame = [[0, 9, 7, 7, 7]]
        real = [[0, 3, 7, 7, 7]]
        actual = {tuple(commands[0]): real, tuple(commands[1]): None}
        fit = fit_choice(plan, frame, actual)
        self.assertEqual([(x["n"], x["whole"], x["common"], x["choice"]) for x in fit],
                         [(1, 0, 1, "common"), (1, 0, 1, "common"), (0, 0, 0, None)])
        self.assertEqual([x["edits"] for x in apply_choice(plan, fit)], [shared, shared, None])
        both = fit_choice(plan, frame, {**actual, tuple(commands[1]): [[0, 3, 1, 7, 7]]})
        self.assertEqual(both[0]["choice"], "whole")
        self.assertRaisesRegex(ValueError, "leak", fit_choice, plan, frame, {**actual, tuple(commands[2]): real})
        self.assertRaisesRegex(ValueError, "order", apply_choice, plan, list(reversed(fit)))

    def test_query_projection_has_exact_support_and_negative_witness(self):
        from scripts.v22_transfer_scope import apply, resolve
        # The same prior 9 has two independently sufficient colours to its left and right.
        rows = [("x", 0, 1, 0, (7,)), ("y", 1, 1, 0, (3,))]
        frames = [[[1, 9, 2]], [[4, 9, 5]]]
        full = resolve(((0, 0, 9),), rows, frames)
        self.assertEqual(full["keys"], [[1], [2]])
        observed = set()
        for a in (1, 4, 6):
            for b in (2, 5, 6):
                frame = [[a, 9, b]]
                focused = resolve(((0, 0, 9),), rows, frames, demand=(frame, [(1, 0)]))
                prev, new = [apply(p, frame, (1, 0)) for p in (full, focused)]
                observed.add(new["status"])
                self.assertEqual([(prev[k], new[k]) for k in ("value", "support", "status")],
                                 [(prev[k], prev[k]) for k in ("value", "support", "status")])
                self.assertEqual(len(focused["applications"][0]["rejected"])+len(new["support"]), len(rows))
                self.assertRaisesRegex(ValueError, "demand", apply, focused, [[0, 9, b]], (1, 0))
                self.assertRaisesRegex(ValueError, "demand", apply, focused, frame, (1, 0), exclude=(1,))
        self.assertEqual(observed, {"accepted", "disagreement", "unbound"})

    def test_historical_and_calibrated_audit_keeps_exact_denominators(self):
        from scripts.v22_whole_evidence import historical, calibration, common_and_residual
        commands = [[6, 0, 0], [6, 1, 0]]
        old = dict(frame=[[0, 9, 9]], arms=[dict(command=c, frames=[[[0, 9, 3]]]) for c in commands])
        request = dict(frame=[[0, 9, 3]], commands=commands)
        actual = {(6, 0, 0): [[[1, 3, 3]], [[0, 3, 3]]], (6, 1, 0): [[[0, 3, 3]]]}
        rows = [dict(command=c, members=[[0, 0]], edits=[]) for c in commands]
        issued = dict(claims=rows, proposal=dict(held=commands), common=dict(edits=[[1, 0, 9, 3]], missing=[]),
                      forecasts=rows)
        previous = historical(old, request, issued, actual)
        self.assertEqual((previous["raw_same"], previous["residual_same"], previous["answer_held"]), (0, 2, 2))
        covered = common_and_residual(request["frame"], actual, issued["common"]["edits"])
        self.assertEqual((covered["residuals"], covered["windows"]), (1, 2))
        scores = [dict(command=c, choice="common", n=2, common=1, whole=0) for c in commands]
        paid = calibration(issued, scores, actual, request["frame"])
        self.assertEqual(paid["scores"]["calibrated"]["brier"], "1/4")
        scores[0]["choice"] = "whole"
        self.assertRaisesRegex(ValueError, "unsupported", calibration, issued, scores, actual, request["frame"])
