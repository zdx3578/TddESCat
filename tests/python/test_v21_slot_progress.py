"""Opposite outcomes for one complete command, with no post-progress pixel as input."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import minimal_distinction_cover
from scripts.v21_slot_progress import digest, slot_material, slot_choice, verify_slot_goal, verify_slot_progress


class SlotProgress(unittest.TestCase):
    def scene(self, colors, level=0):
        pixels = [0] * (2*len(colors)-1)
        pixels[::2] = colors
        return dict(frame=[[pixels, [0]*len(pixels)]], game_id="g", guid="s", levels_completed=level,
                    state="NOT_FINISHED", available_actions=[1], full_reset=False)

    def ledger(self, scenes):
        self.rows = {}
        before = None
        for sequence, scene in enumerate(scenes, 1):
            key = "e" + str(sequence)
            event = dict(event_id=key, action={"id": int(sequence != 1)}, sequence=sequence,
                         completion="confirmed", before_ref=before)
            self.rows[key] = event, scene
            before = key
        self.event = event
        self.read = self.rows.__getitem__
        return slot_material(event, self.read)

    def setUp(self):
        self.scenes = [self.scene(values) for values in ([1, 2, 3, 4], [4, 1, 2, 3], [3, 4, 1, 2])]
        self.scenes.append(self.scene([8, 8, 8, 8], 1))
        self.material, clauses = self.ledger(self.scenes)
        self.proof = dict(self.material, status="hypothesis", id=digest(self.material),
                          basis=minimal_distinction_cover(clauses, ["e2", "e3"]),
                          factored=dict(factors=[[1, 2, 3, 4]], covers=[[1]], represented="4", visited=2),
                          deletions=[dict(at=1, factor=1, event="e2")])
        self.live = self.scene([3, 2, 4, 1])

    def test_same_scope_pre_action_data(self):
        verify_slot_progress(self.proof, self.event, self.read)
        self.rows["e4"] = self.event, self.scene([4, 5, 8, 1], 1)
        verify_slot_progress(self.proof, self.event, self.read)
        for key, change in (("guid", "different"), ("levels_completed", 1), ("available_actions", [2])):
            row, scene = self.rows["e2"]
            self.rows["e2"] = row, dict(scene, **{key: change})
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_slot_progress(self.proof, self.event, self.read)
            self.rows["e2"] = row, scene

    def test_exclusion_source_and_deletion(self):
        for field in ("fields", "deletions", "factored", "basis"):
            bad = deepcopy(self.proof)
            if field == "fields":
                bad[field][0]["sources"] = [1]
            elif field == "deletions":
                bad[field][0]["event"] = "e4"
            elif field == "factored":
                bad[field]["represented"] = "3"
            else:
                bad[field]["selected"] = [2]
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_slot_progress(bad, self.event, self.read)

    def test_separation_or_unique_anchor_only(self):
        self.assertIsNone(slot_choice(self.material, self.scene([3, 3, 3, 3])))
        self.assertIsNone(slot_choice(self.material, self.scene([3, 2, 4, 1, 5])))
        self.assertIsNone(slot_choice(self.material, self.scenes[-1]))
        self.assertEqual(slot_choice(self.material, self.live), 1)
        self.assertEqual(slot_choice(self.material, self.scene([1, 2, 4, 3])), 1)
        scenes = [self.scene(values) for values in ([1, 1, 2, 2, 3], [3, 1, 1, 2, 2], [2, 3, 1, 1, 2])]
        material, _ = self.ledger([*scenes, self.scenes[-1]])
        self.assertEqual([slot_choice(material, scene) for scene in scenes], [None, 2, 2])

    def test_original_goal_and_command_must_bind(self):
        goal = dict(reads=self.material["refs"], preparation=dict(
            kind="solid_rectangle", box=[0, 0, 0, 0], color=3, slot_progress=dict(id=self.proof["id"], column=1)))
        verify_slot_goal(goal, self.event, self.live, self.read)
        with self.assertRaises(ValueError):
            verify_slot_goal(goal, self.event, self.scenes[-1], self.read)
        goal["preparation"]["slot_progress"]["column"] = 2
        with self.assertRaises(ValueError):
            verify_slot_goal(goal, self.event, self.live, self.read)
