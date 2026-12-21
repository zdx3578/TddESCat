from copy import deepcopy
import json
import unittest

from scripts.v21_cover_modifiers import program
from scripts.v21_generator_ledger import check_projection
from scripts.v21_generator_lineage import original
from scripts.v21_modifier_publication import state
from scripts.v21_operator_monitor import loss
from scripts.v21_operator_projection import (
    build, call_for, projection_losses, projection_scores, readings, representative, verify_projection,
)
from tests.bench.v14_computation_process import digest


EPOCH = "1"*64


def contract(visible, x=0):
    return dict(command=[6, x, 2], status="forecast", parts=[
        dict(kind="action", mode="write" if visible else "hold", writes=[1] if visible else []),
    ])


def row(event, visible, changed, x=0):
    p = contract(visible, x)
    return dict(command=p["command"], event=str(event), ports=readings(p), changed=changed)


def published(programs=(["first"], ["first", "only"])):
    parent = original()
    ledger = {}
    for i, steps in enumerate(programs):
        active = state(parent, ledger, set())
        child, uid = program(steps), str(i)
        ledger["edit/"+uid] = dict(id=uid, reads=[uid], status="comparison", basis=digest(active["active"]),
                                   sequence=3*i, next=child)
        ledger["installed/"+uid] = dict(id=uid, reads=[uid], status="adopted", sequence=3*i+1,
                                        definition=child["definition"], groups=[uid])
    return state(parent, ledger, set())["active"], {k: json.dumps(v) for k, v in ledger.items()}


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.active, self.ledger = published()
        self.past = [row(1, False, False), row(2, True, True)]
        self.ports = readings(contract(True))
        self.plan = build(self.past, self.ports, EPOCH, self.active)
        self.plan.update(price=dict(elapsed_ns=10, allocated=7))
        self.plan["call"].update(reduction_ns=3, solve_ns=2, restore_check_ns=1)

    def test_online_proof_and_withdrawal(self):
        self.assertEqual(verify_projection(self.past, contract(True), self.plan),
                         dict(ports=self.ports, projection=self.plan))
        check_projection(self.plan, EPOCH, self.ledger, set(), None)
        for epoch, removed in [(EPOCH, {"0"}), (EPOCH, {"1"}), ("2"*64, set())]:
            with self.assertRaises(ValueError):
                check_projection(self.plan, epoch, self.ledger, removed, None)
        with self.assertRaises(ValueError):
            check_projection(self.plan, EPOCH, {}, set(), None)
        fallback = build(self.past, self.ports, EPOCH, None)
        check_projection(fallback, EPOCH, self.ledger, {"0"}, None)
        with self.assertRaises(ValueError):
            check_projection(fallback, EPOCH, self.ledger, set(), None)
        self.assertEqual(fallback["call"]["mode"], "original")
        self.assertEqual(fallback["call"]["answer"], self.plan["call"]["answer"])

    def test_fixed_input_replay_separates_generations(self):
        keep = deepcopy(self.ledger)
        replay = check_projection(self.plan, EPOCH, self.ledger, set(), None)
        self.assertEqual(self.ledger, keep)
        arms = replay["arms"]
        self.assertEqual(arms["installed"], dict(mode="modified", claims=["0", "1"], supplied=0, solves=0))
        self.assertEqual(arms["without_last"], dict(mode="modified", claims=["0"], supplied=1, solves=1))
        self.assertEqual(arms["without_first"], dict(mode="original", claims=[], supplied=3, solves=1))
        self.assertEqual(arms["original"], arms["without_first"])
        self.assertEqual(replay["epoch"], EPOCH)
        for key in ("selected", "deletion"):
            p = deepcopy(self.plan)
            p["call"]["answer"][key].clear()
            with self.assertRaises(ValueError):
                check_projection(p, EPOCH, self.ledger, set(), None)

    def test_restoration_may_select_a_sibling(self):
        ledger = deepcopy(self.ledger)
        for prefix in ("edit/", "installed/"):
            row = json.loads(ledger[prefix+"0"])
            ledger[prefix+"sibling"] = json.dumps(dict(row, sequence=row["sequence"]+8,
                                                        id="sibling", reads=["sibling"]))
        arms = check_projection(self.plan, EPOCH, ledger, set(), None)["arms"]
        self.assertEqual(arms["without_first"]["claims"], ["sibling"])
        self.assertEqual(arms["without_first"]["supplied"], 1)

    def test_empty_requirement_costs_a_parent_call(self):
        active, ledger = published([["unresolved"]])
        past = [row(1, False, False), row(2, False, True)]
        plan = build(past, self.ports, EPOCH, active)
        plan["call"].update(reduction_ns=1, solve_ns=0, restore_check_ns=2)
        replay = check_projection(plan, EPOCH, ledger, set(), None)
        self.assertEqual(replay["status"], "unseparated")
        self.assertEqual(replay["arms"]["installed"]["solves"], 0)
        for name in ("original", "without_first", "without_last"):
            self.assertEqual(replay["arms"][name], dict(mode="original", claims=[], supplied=0, solves=1))

    def test_projected_representative_preserves_order_and_versions(self):
        past = [row(1, False, False), row(2, True, True, 5), row(3, True, True)]
        legacy = build(past, self.ports, EPOCH, None)
        self.assertIsNone(check_projection(legacy, EPOCH, self.ledger, set(), None))
        plan = build(past, self.ports, EPOCH, self.active, version=2)
        self.assertEqual(plan["representative"], 2)
        self.assertEqual(plan["call"]["answer"], legacy["call"]["answer"])
        self.assertEqual(plan["call"]["answer"]["deletion"], [dict(source=["1", "2"], column=1)])
        plan.update(price=dict(elapsed_ns=10, allocated=7))
        plan["call"].update(reduction_ns=1, solve_ns=0, restore_check_ns=2)
        verify_projection(past, contract(True), plan, version=2)
        replay = check_projection(plan, EPOCH, self.ledger, set(), None)
        self.assertEqual(replay["arms"]["original"]["supplied"], 7)
        self.assertEqual(replay["arms"]["without_last"]["supplied"], 1)
        for v in (None, 1, True, 2.0):
            with self.assertRaises(ValueError):
                verify_projection(past, contract(True), dict(plan, representative=v), version=2)
        with self.assertRaises(ValueError):
            verify_projection(past, contract(True), plan, version=1)
        with self.assertRaises(ValueError):
            check_projection(plan, EPOCH, self.ledger, {"1"}, None)
        with self.assertRaises(ValueError):
            check_projection(dict(plan, active=None), EPOCH, self.ledger, set(), None)

    def test_common_column_alone_is_not_a_proof(self):
        self.assertIsNone(representative([[2, 3], [1, 3]], 2))
        self.assertIsNone(representative([[1, 2], []], 2))
        self.assertIsNone(representative([[1, 2], [2]], 1))
        self.assertEqual(representative([[1, 2], [2], [2]], 2), 2)
        active, _ = published([["first"]])
        sources = [["1", "2"], ["1", "3"]]
        reduced = call_for([[1, 2, 3], [2, 3]], sources, active, version=2)
        self.assertEqual(reduced["inner"][0]["answer"]["requirements"], [dict(source=sources[1], columns=[2])])
        self.assertEqual(reduced["answer"]["deletion"], [dict(source=sources[0], column=2)])
        for rows in ([[2, 3], [1, 3]], [[1], []], [[1], [1, 1]]):
            with self.assertRaises(ValueError):
                call_for(rows, sources, active, version=2)

    def test_tampering(self):
        for key, value in [("solve_ns", True), ("inner", [{}]), ("answer", {}), ("extra", 0)]:
            p = deepcopy(self.plan)
            p["call"][key] = value
            with self.assertRaises(ValueError):
                verify_projection(self.past, contract(True), p)
        p = deepcopy(self.plan)
        p["price"]["allocated"] = -1
        with self.assertRaises(ValueError):
            verify_projection(self.past, contract(True), p)
        with self.assertRaises(ValueError):
            verify_projection(self.past[::-1], contract(True), self.plan)
        with self.assertRaises(ValueError):
            verify_projection(self.past, contract(True), None)

    def test_pair_and_loss(self):
        plan = self.plan
        self.assertEqual(plan["call"]["answer"]["selected"], [1])
        self.assertEqual(plan["call"]["answer"]["deletion"], [dict(source=["1", "2"], column=1)])
        self.assertEqual(plan["baseline"]["status"], "unseparated")
        rows = [dict(projection=plan, changed=y, projection_loss=projection_losses(plan, y, loss))
                for y in (None, True, False)]
        scores = projection_scores(rows)
        self.assertEqual(scores["paired"], 2)
        self.assertEqual(scores["modified_covered"], 3)
        self.assertEqual(scores["brier"], dict(history=.25, external=.25, selected=.5))
        self.assertEqual(scores["allocated"], 21)
        self.assertIsNone(verify_projection(self.past + [self.past[1]]*4, contract(True), None)["projection"])
        conflict = build(self.past + [row(3, True, False)], self.ports, EPOCH, None)
        self.assertEqual(conflict["route"], "history")
        self.assertEqual(conflict["call"]["answer"]["unresolved"], [["2", "3"]])
        with self.assertRaises(ValueError):
            build(self.past+[row(3, True, False)], self.ports, EPOCH, self.active)

    def test_new_coordinate_abstains(self):
        past = [row(1, False, False, 1), row(2, False, True, 2)]
        p = build(past, self.ports, EPOCH, self.active)
        self.assertEqual(p["call"]["mode"], "original")
        self.assertEqual(p["call"]["answer"]["selected"], [6])
        self.assertIsNone(p["external"])
        self.assertIsNone(p["internal"])
        self.assertEqual(p["route"], "history")
