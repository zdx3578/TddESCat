from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_goal_producers import (
    GoalProducerAudit, bind_meter, expanded, missing_write, needs, profile_status, typed_established, verify_batch,
)


class GoalWitnesses(unittest.TestCase):
    def test_meter_repetition_and_unknown_writer(self):
        meter = dict(box=[1, 0, 2, 1], source="a", fill=3, rim=2, blank=0, from_end=True)
        alternative = dict(meter, box=[2, 1, 2, 1], source="b")
        self.assertEqual(bind_meter(meter, [alternative, meter]), meter)
        self.assertEqual(bind_meter(meter, [alternative]), alternative)
        self.assertIsNone(bind_meter(meter, [alternative, dict(alternative, source="c")]))
        self.assertEqual(profile_status(dict(writers=["new"], change=None), [[0]], [], True), ("unknown_writer", []))
        patch = dict(moving=[[9, 9, 0, 3]], fixed=[[0, 0, 0, 3]])
        frame = [[0]*5]
        writes = [(i, 0, 3) for i in range(5)]
        self.assertIsNone(missing_write(writes[:4], patch, [meter], frame))
        self.assertEqual(missing_write(writes, patch, [meter], frame),
                         dict(x=4, y=0, old=0, color=3, required=2, capacity=1))
        self.assertEqual(missing_write(writes, patch, [], frame)["x"], 2)

    def test_necessary_rows_do_not_create_joint_support(self):
        goal = dict(query=dict(preparation=dict(kind="role_output", role=[[1, 0, 3]]*2 + [[0, 0, 2]])))
        self.assertEqual(needs(goal, [[2, 0]]), [(1, 0, 3)])
        for kind in ("admissible_contact", "observed_context"):
            self.assertEqual(needs(dict(query=dict(preparation=dict(kind=kind))), [[0]]), "no_successor_menu")
        first = dict(interface=["count"], operand=1, value=2)
        other = dict(first, operand=2)
        self.assertFalse(typed_established([first, other], [first]))
        self.assertFalse(typed_established([first], [first, dict(first, value=3)]))
        self.assertTrue(typed_established([first, other], [other, first]))

    def test_expansion_before_and_after_intersection(self):
        frame = [[4, 4, 0], [4, 0, 3]]
        self.assertEqual(expanded([2, 6], 3, frame), [[2, -1, -1], [6, 1, 1], [6, 2, 0], [6, 2, 1]])
        self.assertEqual(expanded([2], 4096, frame), [[2, -1, -1]])
        self.assertEqual(expanded([6], 1, frame), [[6, 1, 1]])
        self.assertEqual(expanded([6], 0, frame), [])

    @unittest.skipUnless(os.environ.get("TDDE_GOAL_PRODUCERS"), "Requires frozen Julia invocation")
    def test_rule_signatures_actions_and_exclusions(self):
        fixture = json.loads(Path(os.environ["TDDE_GOAL_PRODUCERS"]).read_bytes())
        batch = fixture["reported"]
        profile = next(iter(batch["profiles"]))
        prior = dict(available_actions=[1, 2], frame=[fixture["frame"]])

        def check(b):
            return verify_batch(b, prior, "before", fixture["choice"], [3, 2], 0)

        self.assertEqual(check(batch), dict(pairs=3, excluded=2, retained=1, commands=1, evaluations=1, bindings=1))
        for mutation in (lambda r: r["profiles"][profile]["accepted"].append(4),
                         lambda r: r["profiles"][profile]["exclusions"].pop(),
                         lambda r: r["commands"][0].__setitem__(1, 12),
                         lambda r: r["rules"][0].update(version="mechanism-other"),
                         lambda r: r["rules"][0]["counterexamples"].append("fake"),
                         lambda r: r["evaluations"][0].update(gate="proven"),
                         lambda r: r["evaluations"][0].update(executions=2),
                         lambda r: r["evaluations"][0]["bindings"][0].update(target=3),
                         lambda r: r["context"].update(history=[1, 2]),
                         lambda r: r["pending"].append(1),
                         lambda r: r["programs"].append(dict(target=1, action=None, step=1, established=False))):
            changed = deepcopy(batch)
            mutation(changed)
            with self.assertRaisesRegex(ValueError, "Goal regression"):
                check(changed)

    @unittest.skipUnless(os.environ.get("TDDE_GOAL_PRODUCERS"), "Requires frozen Julia invocation")
    def test_consumption_stays_bound_to_the_program_and_vote(self):
        f = json.loads(Path(os.environ["TDDE_GOAL_PRODUCERS"]).read_bytes())
        prior = dict(available_actions=[1, 2], frame=[f["frame"]])

        def check(b):
            return verify_batch(b, prior, "before", f["choice"], [3, 2], 0, f["arbitration"])

        self.assertEqual(check(f["unused"])["commands"], 0)
        self.assertEqual(check(f["used"])["bindings"], 1)
        for mutation in (lambda p: p["votes"][0].update(ranked=True),
                         lambda p: p["votes"][0].update(served=False),
                         lambda p: p["votes"].pop(),
                         lambda p: p["producer"].update(action=dict(id=2)),
                         lambda p: p.update(definition="other"),
                         lambda p: p.update(target=3)):
            changed = deepcopy(f["used"])
            mutation(changed["programs"][0])
            with self.assertRaisesRegex(ValueError, "Goal regression"):
                check(changed)

    def test_missing_input_rejected_in_new_session(self):
        audit = GoalProducerAudit(dict(goal_batch_version=1), {})
        with self.assertRaisesRegex(ValueError, "input census"):
            audit.consume({}, {}, {}, {}, False)
