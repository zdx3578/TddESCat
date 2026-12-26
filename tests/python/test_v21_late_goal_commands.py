from copy import deepcopy
import unittest

from scripts.v18_scalar_work import checked_scalar_work


def stream(action):
    return dict(before="new", version=2, rows=[], bypassed=0, requests=0, evaluations=0, hits=0,
                physical=dict(calls=0, unshared=0, reused=0, aliases=0, checks=0, saved=0, evaluations=0),
                projection=dict(requests=0, covered=0, templates=0, verified=0, rejected=0, reused=0),
                route="no_repeated_projection",
                competition=[dict(action=action, total=0, expanded=0, deferred=0, disputed=0, attempts=[])])


class LateGoalCommands(unittest.TestCase):
    def setUp(self):
        self.prior = dict(available_actions=[6], frame=[[[3, 3, 3]]], levels_completed=1)
        current = dict(id=6, x=1, y=0)
        old = dict(id=6, x=0, y=0)
        self.event = dict(before_ref="new", action=current)
        self.bindings = [dict(action=old, goals=["a", "b"], continuation=None)]
        extra = dict(action=old, reason="uncovered", projected_sources=[], projection_conflicts=[], relation_reads=[])
        self.decision = dict(**self.event, scalar_work=stream([6, 1, 0]), scalar_supplement=None,
                             candidates=[dict(action=current), extra], public_goal_bindings=deepcopy(self.bindings),
                             coordinate_domain=dict(visible_candidates=1),
                             timing_seconds=dict(action_ranking=0, task_arbitration=1, action_binding_and_prediction=1))

    def replay(self, decision, **options):
        return checked_scalar_work(decision, {}, self.event, 2, prior=self.prior, ledger=True,
                                   verified_goal_bindings=options.get("bindings", self.bindings))

    def test_late_probe_does_not_claim_a_current_object_or_authorization(self):
        row, = self.replay(self.decision)["late_goal_commands"]
        self.assertEqual((row["level"], row["pigment"], row["component_size"]), (1, 3, 3))
        self.assertEqual(row["goals"], ["a", "b"])
        self.assertIsNone(row["object_continuity"])
        self.assertIsNone(row["authorization"])

    def test_unproved_click_role_remains_unqualified(self):
        probe = self.decision["candidates"][-1]
        probe["reason"] = "click_role_unproved"
        row, = self.replay(self.decision)["late_goal_commands"]
        self.assertEqual((row["refusal"], row["role"]), ("click_role_unproved", "unselected_probe"))
        self.assertIsNone(row["object_continuity"])
        self.assertIsNone(row["authorization"])
        for change in (dict(reason="published_joint_effects"), dict(reason="click_role_unproved,uncovered"),
                       dict(projected_sources=["foreign"]), dict(relation_reads=["unbound"]),
                       dict(projection_conflicts=["other"])):
            d = deepcopy(self.decision)
            d["candidates"][-1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.replay(d)
        with self.assertRaises(ValueError):
            self.replay(self.decision, bindings=())

    def test_original_checks_remain_strict(self):
        with self.assertRaises(ValueError):
            self.replay(self.decision, bindings=())
        for change in (dict(projected_sources=["old"]), dict(relation_reads=["old"]),
                       dict(projection_conflicts=["old"]), dict(reason="selected"),
                       dict(action=dict(id=6, x=2, y=0)), dict(action=dict(id=6, x=False, y=0))):
            d = deepcopy(self.decision)
            d["candidates"][-1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.replay(d)
        for change in (dict(coordinate_domain=dict(visible_candidates=0)),
                       dict(public_goal_bindings=[]), dict(scalar_work=stream([6, 2, 0])),
                       dict(candidates=self.decision["candidates"]*2)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.replay(self.decision | change)
        self.prior["frame"] = [[[3, 3, 4]]]
        with self.assertRaisesRegex(ValueError, "Incomplete ordinary"):
            self.replay(self.decision)

    def test_no_public_binding_can_hide_missing_selected_supplement(self):
        self.event["action"] = dict(id=6, x=0, y=0)
        self.decision["action"] = self.event["action"]
        with self.assertRaisesRegex(ValueError, "scalar candidate"):
            self.replay(self.decision)
        self.decision["scalar_supplement"] = dict(elapsed_ns=1, work=stream([6, 0, 0]))
        result = self.replay(self.decision)
        self.assertEqual(result["supplement"]["elapsed_ns"], 1)
        self.assertNotIn("late_goal_commands", result)

    def test_independently_reconstruct_the_complete_menu(self):
        self.prior["available_actions"].append(3)
        with self.assertRaisesRegex(ValueError, "Incomplete ordinary"):
            self.replay(self.decision)
        self.decision["scalar_work"]["competition"].extend(stream([3, -1, -1])["competition"])
        self.decision["candidates"].append(dict(action=dict(id=3)))
        self.assertEqual(len(self.replay(self.decision)["late_goal_commands"]), 1)

    def test_repeat_before_goal_binding_requires_its_own_pending_public_history(self):
        from tests.bench.v14_numeric_process import digest

        prior = self.prior
        prior.update(guid="game", game_id="example", state="NOT_FINISHED", win_levels=3)
        initial = dict(prior, frame=[[[3, 3, 4]]])
        action = dict(id=6, x=2, y=0)
        history = {"old": (dict(event_id="old"), initial),
                   "new": (dict(event_id="new", before_ref="old", action=action, completion="confirmed"), prior)}
        original = dict(action=action, before_ref="old")
        group = dict(schema_version=2, status="pending", origin="new", group="new", receipts=[], remaining=1,
                     trigger="public_change", last_event="new", question="reproduce_response", before_ref="old",
                     confirmed_repeats=0, action=action)
        subject = ["new", "reproduce_response", "sequential"]
        offer = dict(action=action, reason="confirm_changed_action", source="repeat_confirmation", subject=subject,
                     question=digest(["repeat_confirmation", subject]), control=False, contrast=True)
        proposal = self.decision
        proposal["task_arbitration"] = dict(candidates=[offer])
        proposal["candidates"].append(dict(action=action))
        proposal["scalar_work"]["competition"] += stream([6, 2, 0])["competition"]

        def validate(candidate=proposal, record=group, events=history, decision=original):
            readers = (events.__getitem__, {"new": decision}.__getitem__,
                       {"new": {"repeat_confirmation": record}}.__getitem__)
            return checked_scalar_work(candidate, {}, self.event, 2, prior=prior, ledger=True,
                                       verified_goal_bindings=self.bindings, confirmation_history=readers)

        result = validate()
        self.assertEqual([v["action"] for v in result["competition"]], [[6, 1, 0], [6, 2, 0]])
        self.assertEqual([row["action"] for row in result["late_goal_commands"]], [dict(id=6, x=0, y=0)])
        self.assertIsNone(result["supplement"])
        with self.assertRaises(ValueError):
            self.replay(proposal)
        for patch in (dict(status="completed"), dict(last_event="old"), dict(question="other"),
                      dict(action=dict(id=6, x=0, y=0)), dict(receipts=["new"]), dict(remaining=0)):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate(record=group | patch)
        for patch in (dict(action=dict(id=6, x=1, y=0)), dict(control=True), dict(question="foreign"),
                      dict(subject=["new", "reproduce_response", "revisit"])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate(candidate=proposal | dict(task_arbitration=dict(candidates=[offer | patch])))
        for patch in (dict(guid="foreign"), dict(frame=prior["frame"]), dict(levels_completed=0),
                      dict(available_actions=[])):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                validate(events=history | {"old": (history["old"][0], initial | patch)})
        with self.assertRaises(ValueError):
            validate(decision=original | dict(repeat_confirmation=dict(origin="other")))
        with self.assertRaises(ValueError):
            validate(candidate=proposal | dict(task_arbitration=dict(candidates=[])))
        removed = deepcopy(proposal)
        removed["scalar_work"]["competition"].pop()
        removed["candidates"].pop()
        removed["task_arbitration"]["candidates"].clear()
        with self.assertRaises(ValueError):
            validate(candidate=removed)
        for i in range(2):
            missing = deepcopy(proposal)
            missing["scalar_work"]["competition"].pop(i)
            with self.assertRaises(ValueError):
                validate(candidate=missing)

    def test_only_independently_replayed_effects_can_supply_an_extra_click(self):
        decision = self.decision | dict(public_goal_bindings=[])
        candidate = decision["candidates"][-1]
        command = candidate["action"]
        candidate["reason"] = "click_role_unproved"
        op = "prepare_observed_effect"
        proof = ("x", (op, command))
        decision["task_arbitration"] = dict(candidates=[dict(question="x", reason=op, action=command)])

        def verify(bindings):
            return checked_scalar_work(decision, {}, self.event, 2, prior=self.prior, ledger=True,
                                       verified_goal_bindings=[], verified_effect_bindings=bindings)

        row, = verify([proof])["late_goal_commands"]
        self.assertEqual(row["experiments"], [dict(question="x", operation=op)])
        self.assertEqual(row["goals"], [])
        self.assertIsNone(row["authorization"])
        reason = "click_role_unproved,learned_condition_unknown,observed_color_precondition"
        candidate["reason"] = reason
        self.assertEqual(verify([proof])["late_goal_commands"][0]["refusal"], reason)
        for invalid in (reason + ",published_joint_effects", reason + ",uncovered",
                        reason + ",selection_already_matches,selection_already_matches",
                        "learned_condition_unknown,click_role_unproved"):
            candidate["reason"] = invalid
            with self.assertRaises(ValueError):
                verify([proof])
        candidate["reason"] = reason
        for bindings in ([], [("x", (op, dict(id=6, x=2, y=0)))]):
            with self.assertRaises(ValueError):
                verify(bindings)
        candidate["projected_sources"] = ["unverified"]
        with self.assertRaises(ValueError):
            verify([proof])
