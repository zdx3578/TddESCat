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


class StationaryCensusTests(TestCase):
    def setUp(self):
        from scripts.v21_stationary_opportunities import StationaryCensus
        evidence = StationaryReview()
        evidence.setUp()
        self.rows, self.event, self.decision = evidence.rows, evidence.event, evidence.decision
        self.event["event_id"] = "6"
        self.current = evidence.current
        self.audit = StationaryCensus()
        basis = self.decision["spatial_probe_review"]["basis"]
        self.original = dict(id=2, reason="test_unbound_spatial_action")
        self.domain = dict(template=basis["role"], orientations=[], reads=basis["role_reads"],
                           role=[6, 2], probe_scope=basis["scope"], unlocated_before=0)
        self.decision["stationary_input"] = dict(version=1, before="5", original=self.original, domain=self.domain)
        self.decision["task_arbitration"] = dict(choice=dict(source="spatial", reason=self.decision["spatial_baseline"]["reason"]))
        for key, pos in (("2", [2, 2]), ("4", [4, 2])):
            event, response = self.rows[key]
            move = dict(event=key, after=pos, first_landing=pos, orientation_before=1, orientation_after=1,
                        continuable=True)
            self.audit.observe(event, self.rows[event["before_ref"]][1], response, dict(spatial_feedback=move))
        self.feedback = dict(before="5", original=2, proposed=1, changed=True, issued=True, sponsored=True,
                             receipt=dict(event="6", status="unchanged"))
        self.check = dict(stationary_response=self.feedback)

    def consume(self, response=None):
        return self.audit.consume(self.decision, self.event, self.current, response or self.current,
                                  self.check, self.rows.__getitem__, enabled=True)

    def unreported(self):
        del self.decision["spatial_probe_review"]
        self.decision["spatial_baseline"] = dict(self.original, **self.domain)
        self.check.clear()

    def test_omitted_review_and_input(self):
        self.assertEqual(self.consume(), self.feedback)
        self.unreported()
        with self.assertRaisesRegex(ValueError, "missing or invented stationary comparison"):
            self.consume()
        del self.decision["stationary_input"]
        with self.assertRaisesRegex(ValueError, "original input"):
            self.consume()

    def test_unissued_same_action_and_all_phases(self):
        self.decision["task_arbitration"]["choice"]["source"] = "base"
        with self.assertRaisesRegex(ValueError, "true sponsor"):
            self.consume()
        self.feedback["sponsored"] = False
        response = deepcopy(self.current)
        response["frame"].insert(0, deepcopy(response["frame"][0]))
        response["frame"][0][1][0] = 6
        self.feedback["receipt"]["status"] = "pixels_changed"
        self.assertTrue(self.consume(response)["issued"])
        self.event["action"] = {"id": 2}
        with self.assertRaisesRegex(ValueError, "invented an outcome"):
            self.consume()
        self.feedback.update(issued=False, receipt=None)
        self.assertIsNone(self.consume()["receipt"])

    def test_later_contradiction_or_unusable_support_revokes_opportunity(self):
        self.unreported()
        old = deepcopy(self.rows)
        for field in ("phase", "previous", "orientation", "menu", "duplicate"):
            self.rows = deepcopy(old)
            self.audit.trials[2][0][1]["orientation_before"] = 1
            if field == "phase":
                self.rows["2"][1]["frame"].insert(0, self.rows["0"][1]["frame"][0])
            elif field == "previous":
                self.rows["1"][0]["action"]["id"] = 2
            elif field == "orientation":
                self.audit.trials[2][0][1]["orientation_before"] = 2
            elif field == "menu":
                self.rows["2"][1]["available_actions"].append(3)
            else:
                self.audit.trials[2][1] = self.audit.trials[2][0]
            self.assertIsNone(self.consume(), field)
