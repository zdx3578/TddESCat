"""Finite public frames and optional cross-language control evidence."""
import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v14_control_qualification import control_context, preservation_context, spatial_result
from scripts.v19_spatial_replication import spatial_replication
from scripts.v21_metered_motion import check_metered_offer, motion_scene, transition
from tests.bench.v14_computation_process import digest


def sample(x, n):
    frame = [[0]*16 for _ in range(8)]
    frame[1][x], frame[2][x] = 1, 2
    frame[5][1:13] = [4] * (12-n) + [3] * n
    return dict(frame=[frame], game_id="g", guid="s", levels_completed=0,
                available_actions=[1, 2], state="NOT_FINISHED", full_reset=False)


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.role = [[0, 0, 1], [0, 1, 2]]
        face = dict(box=dict(x=1, y=5, width=12, height=1), fill=3, rim=0, source="r1")
        self.motion = dict(binding=dict(face=face, blank=4, from_end=True, calibrated_at="r2"), cost=1)

    def test_preservation_requires_the_ordinary_context(self):
        decision = dict(metered_motion_version=1, state_definition=dict(qualification="unread"))
        event, previous = dict(before_ref="prior"), dict(action=dict(id=1))

        def unexpected(ref):
            self.fail(f"unqualified history read {ref}")

        def context(n):
            return preservation_context(decision, event, previous, sample(2, n), unexpected)

        self.assertNotEqual(context(9)["scene"], context(6)["scene"])
        self.assertIsNone(context(9)["history"])
        for target in ({}, {"target": None}, {"target": []}):
            with self.assertRaisesRegex(ValueError, "lost its target"):
                control_context(dict(target, context=dict(history=None)), decision, event, previous,
                                sample(2, 9), unexpected)
        decision["state_definition"] = dict(qualification="observed_public_prefix", width=1, receipts=False)
        with self.assertRaisesRegex(ValueError, "missing receipt"):
            preservation_context(decision, event, previous, sample(2, 9),
                                 lambda ref: (_ for _ in ()).throw(ValueError("missing receipt")))

    def test_invertible_scene(self):
        first = motion_scene(sample(2, 9), self.motion)
        self.assertEqual(first, motion_scene(sample(2, 6), self.motion))
        for x, y in ((0, 0), (1, 2), (12, 7)):
            raw = sample(2, 6)
            raw["frame"][0][y][x] = 8
            self.assertNotEqual(first, motion_scene(raw, self.motion))
        for value in (0, 1):
            with self.assertRaises(ValueError):
                motion_scene(sample(2, value), self.motion)
        for x, y in ((0, 5), (2, 5), (9, 5)):
            raw = sample(2, 6)
            raw["frame"][0][y][x] = 8
            with self.assertRaises(ValueError):
                motion_scene(raw, self.motion)

    def test_single_bounded_exclusion(self):
        from scripts.v21_metered_motion import MASK, check_motion_exclusion
        active = {MASK: 6, "max_ordinary_actions": 7}
        session = {MASK: 6, "metered_motion_version": 1, "frozen": False}
        check_motion_exclusion(active, session)
        for invalid in ({}, dict(active, withdraw_click_sequence=6), dict(active, max_ordinary_actions=0),
                        dict(active, frozen_evaluation=True), {MASK: True}, {MASK: 7}):
            with self.assertRaises(ValueError):
                check_motion_exclusion(invalid, session)
        with self.assertRaises(ValueError):
            check_motion_exclusion(active, {**session, MASK: 5})

    def test_change_is_exact(self):
        def verify(raw):
            return transition(self.role, [2, 1], [4, 1], self.motion, sample(2, 6), raw)

        self.assertEqual(verify(sample(4, 5)), dict(input=6, expected=5, observed=5, complete=True))
        for raw in (sample(4, 4), sample(4, 6), sample(5, 5), dict(sample(4, 5), available_actions=[2]),
                    dict(sample(4, 5), state="WIN"), dict(sample(4, 5), levels_completed=1)):
            self.assertFalse(verify(raw)["complete"])
        for y in range(8):
            for x in range(16):
                altered = sample(4, 5)
                altered["frame"][0][y][x] = 8
                self.assertFalse(verify(altered)["complete"])

    @unittest.skipUnless(os.getenv("TDDE_METERED_MOTION"), "Julia metered-motion fixture")
    def test_julia_complete_service(self):
        data = json.loads(Path(os.environ["TDDE_METERED_MOTION"]).read_bytes())
        use, chosen = data["paid"], data["choice"]
        d = use["definition"]
        self.assertEqual(digest(d), use["scope"])
        refs = set(use["replication_basis"])

        def receipt(ref):
            return data["rows"][ref], data["raw"][ref]

        previous, prior = receipt("r7")
        event, after = receipt("r8")
        ctx = control_context(d, {"metered_motion_version": 1}, event, previous, prior, receipt)
        self.assertEqual(ctx, d["context"])
        from scripts.v21_metered_motion import MASK, check_withheld_permissions
        registry = {use["scope"]: dict(grant=use["grant"], definition=d,
                                       withdrawn=False, control_training=use["training"])}
        masked = dict(metered_motion_version=1, withheld_motions=data["excluded"])

        def compare(decision, n, reads=refs):
            check_withheld_permissions({MASK: n}, decision, event, dict(event_reads=reads), registry, receipt)

        compare(masked, 6)
        with self.assertRaises(ValueError):
            compare(masked, 5)
        with self.assertRaises(ValueError):
            compare(masked, 6, refs-{"r6"})
        with self.assertRaises(ValueError):
            compare(dict(masked, withheld_motions=data["excluded"]*2), 6)
        with self.assertRaises(ValueError):
            compare(dict(masked, task_arbitration=dict(candidates=[chosen])), 6)
        self.assertEqual(spatial_result(d["target"], event, prior, after), data["accurate"]["result"])
        self.assertEqual(spatial_replication(dict(use, training=sorted(refs)), receipt), use["replication"])
        check_metered_offer(chosen, previous, refs, ctx, receipt)
        for ref in refs:
            with self.assertRaises(ValueError):
                check_metered_offer(chosen, previous, refs-{ref}, ctx, receipt)
        for key in ("witnesses", "reads"):
            fake = deepcopy(chosen)
            fake["metered_offer"]["proof"][key].pop()
            with self.assertRaises(ValueError):
                check_metered_offer(fake, previous, refs, ctx, receipt)
        for ref in ("r3", "r4", "r6"):
            frame = data["raw"][ref]["frame"][0]
            frame[7][12] = 6
            with self.assertRaises(ValueError):
                check_metered_offer(chosen, previous, refs, ctx, receipt)
            frame[7][12] = 0
        with self.assertRaises(ValueError):
            control_context(d, {}, event, previous, prior, receipt)
