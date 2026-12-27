"""Receipt-level accounting of component, program, response and supplementary commands."""
from copy import deepcopy
import unittest

from scripts.v18_scalar_work import checked_scalar_work
from scripts.v22_ranking import verified_ranking, visible_centers
from tests.bench.v14_numeric_process import components
from tests.python.test_v21_late_goal_commands import stream


def candidate(x, **fields):
    return dict(action=dict(id=6, x=x, y=0), **fields)


class OperationalRanking(unittest.TestCase):
    def test_visible_positions_and_compulsory_commands(self):
        groups = components([[1, 1, 1, 1, 1]])
        self.assertEqual(visible_centers(groups), {(2, 0): (False, True, 5, 0, 0)})
        domain = dict(visible=[[2, 0]], protected=[[0, 0], [1, 0]])
        report = dict(version=1, stamp=dict(before="b"), capacity=3, domain=domain,
                      offers=[dict(command=[6, 3, 0])], probes=[], supplements=[[6, 4, 0]])
        d = dict(operational_domain=report, before_ref="b", task_arbitration=dict(candidates=[candidate(1, source="program")]),
                 candidates=[candidate(x) for x in (0, 1, 3, 4)])
        self.assertEqual(verified_ranking(d, report, groups, set(), (6, 0, 0)), ({(6, x, 0) for x in (0, 1, 3)}, 3))
        for kind in ("reorder", "omit", "external", "change", "supplement", "unbound"):
            mutated = deepcopy(d)
            claim = mutated["operational_domain"]
            if kind == "reorder":
                claim["domain"]["protected"].reverse()
            elif kind == "omit":
                mutated["candidates"].pop(2)
            elif kind == "external":
                claim = deepcopy(claim)
            elif kind == "change":
                claim["domain"]["visible"] = [[3, 0]]
            elif kind == "supplement":
                claim["supplements"].append([6, 3, 0])
            else:
                mutated["task_arbitration"]["candidates"].clear()
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                verified_ranking(mutated, claim, groups, set(), (6, 0, 0))

    def test_binding_does_not_relax_ordinary_accounting(self):
        prior = dict(available_actions=[6], frame=[[[3, 3, 3]]], levels_completed=1)
        event = dict(before_ref="new", action=candidate(1)["action"])
        probe = candidate(0, reason="uncovered", projected_sources=[], projection_conflicts=[], relation_reads=[])
        bindings = [dict(action=probe["action"], goals=["a"], continuation=None)]
        ranking = stream([6, 1, 0])
        ranking["competition"] += stream([6, 2, 0])["competition"]
        report = dict(version=1, stamp=dict(before="new"), domain=dict(visible=[[1, 0]], protected=[]),
                      probes=[dict(command=[6, 2, 0])], offers=[], capacity=512, supplements=[[6, 0, 0]])
        decision = dict(**event, scalar_work=ranking, scalar_supplement=None, task_arbitration=dict(candidates=[]),
                        public_goal_bindings=bindings, candidates=[candidate(1), candidate(2), probe],
                        operational_domain=report, coordinate_domain=dict(visible_candidates=2),
                        timing_seconds=dict(action_ranking=0, task_arbitration=1, action_binding_and_prediction=1))
        options = dict(ledger=True, prior=prior, verified_goal_bindings=bindings)
        with self.assertRaises(ValueError):
            checked_scalar_work(decision, {}, event, 2, **options)
        outcome = checked_scalar_work(decision, {}, event, 2, verified_operational=report, **options)
        self.assertEqual(len(outcome["late_goal_commands"]), 1)
        self.assertIsNone(outcome["late_goal_commands"][0]["authorization"])
        for name in ("count", "probe", "competition"):
            d = deepcopy(decision)
            if name == "count":
                d["coordinate_domain"]["visible_candidates"] = 1
            elif name == "probe":
                d["operational_domain"]["probes"] = []
            else:
                d["scalar_work"]["competition"].pop()
            with self.subTest(name=name), self.assertRaises(ValueError):
                checked_scalar_work(d, {}, event, 2, verified_operational=d["operational_domain"], **options)

    def test_unresolved_program_role_is_a_required_click_without_a_control_vote(self):
        from scripts.v22_operational import digest
        groups = components([[1, 1, 1, 1, 1]])
        report = dict(version=1, stamp=dict(before="b"), capacity=3,
                      domain=dict(visible=[[2, 0]], protected=[[0, 0], [1, 0]]),
                      offers=[], probes=[], supplements=[])
        def binding(x):
            use = ["a"*64, "observe_program_binding", [6, x, 0]]
            scope = "e"*64
            return candidate(x, source="public_goal", reason=use[1], control=False, contrast=True,
                             subject=use, question=digest(["public_goal", [use, scope]]),
                             program_binding_scope=scope, planning_service=dict(binding=True, linked=False))
        role = binding(1)
        d = dict(operational_domain=report, before_ref="b", task_arbitration=dict(candidates=[role]),
                 candidates=[candidate(x) for x in (0, 1, 2)])
        repeat = (6, 0, 0)
        self.assertEqual(verified_ranking(d, report, groups, set(), repeat), ({(6, x, 0) for x in range(3)}, 3))
        for change in (dict(source="base"), dict(question="e"*64), dict(program_binding_scope="1"*64),
                       dict(contrast=False), dict(control=True), dict(reason="regress_public_endpoint"),
                       dict(planning_service=dict(binding=False, linked=False)), dict(subject=binding(0)["subject"]),
                       dict(action=candidate(0)["action"]), dict(program_binding_scope=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                d["task_arbitration"]["candidates"] = [dict(role, **change)]
                verified_ranking(d, report, groups, set(), repeat)
        d["task_arbitration"]["candidates"] = [role, binding(0)]
        with self.assertRaises(ValueError):
            verified_ranking(d, report, groups, set(), repeat)
