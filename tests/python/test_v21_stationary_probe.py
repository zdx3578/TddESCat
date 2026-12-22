"""The scheduling comparison has to survive rereading both original public responses."""
from copy import deepcopy
from unittest import TestCase

from scripts.v14_public_validation import checked_stationary_probe_review, semantic_digest
from tests.bench.v14_computation_process import action_key, frame_identity


class StationaryReview(TestCase):
    def setUp(self):
        self.rows = {}
        for i, (x, cmd) in enumerate([(1,0), (2,1), (2,2), (4,1), (4,2), (6,1)]):
            frame = [[0] * 10 for _ in range(5)]
            frame[2][x] = 3
            event = dict(event_id=str(i), before_ref=str(i-1), action={"id": cmd}, sequence=i)
            response = dict(game_id="world", guid="same", levels_completed=0, win_levels=1,
                            state="NOT_FINISHED", full_reset=False, available_actions=[1,2], frame=[frame])
            self.rows[str(i)] = (event, response)
        before, self.current = self.rows["5"]
        self.event = dict(before_ref="5", sequence=6, action={"id": 1})
        role = [[0, 0, 3]]
        context = semantic_digest([0, *frame_identity(self.current["frame"][-1]), [1,2], action_key(before["action"])])
        basis = dict(id=2, previous=1, binding=dict(point=[6,2], orientation=1), role=role,
                     orientations=[], role_reads=["0","1"], scope=semantic_digest([context, role, []]),
                     witnesses=[dict(origin=[2,2], before="1", event="2"), dict(origin=[4,2], before="3", event="4")])
        review = dict(before="5", basis=basis, changed=True, proposed=1, reason="experiment_at_learned_spatial_frontier")
        self.decision = dict(spatial_probe_review=review, spatial_baseline=dict(id=1, reason=review["reason"]))

    def check(self, *, enabled=True):
        checked_stationary_probe_review(self.decision, self.event, self.current, self.rows.__getitem__, enabled=enabled)

    def test_distinct_public_predecessors_without_a_claim_about_the_outcome(self):
        self.check()
        self.event["action"] = {"id": 2}  # the arbiter need not adopt this proposal
        self.check()
        with self.assertRaisesRegex(ValueError, "Unbound"):
            self.check(enabled=False)
        self.decision["spatial_baseline"]["id"] = 2
        with self.assertRaisesRegex(ValueError, "proposal"):
            self.check()

    def test_reject_flicker_changed_experiment_and_duplicate_support(self):
        first = self.rows["2"][1]["frame"]
        early = deepcopy(first[0])
        early[0][9] = 2
        first.insert(0, early)
        with self.assertRaisesRegex(ValueError, "unchanged receipt"):
            self.check()
        first.pop(0)
        for key in ("3", "4"):
            self.rows[key][1]["frame"][0][2][5] = 6
        with self.assertRaisesRegex(ValueError, "contact boundary"):
            self.check()
        witnesses = self.decision["spatial_probe_review"]["basis"]["witnesses"]
        witnesses[1] = deepcopy(witnesses[0])
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.check()
