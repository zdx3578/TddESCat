from copy import deepcopy
import unittest

from scripts.v14_public_validation import semantic_digest
from scripts.v21_revisit_proofs import interrupted_revisit, missing_pigment_votes
from tests.bench.check_effect_confirmation import projected_response
from tests.bench.v14_computation_process import frame_identity


def state(*colors):
    return dict(guid="session", game_id="sample", levels_completed=0, available_actions=[1, 2, 7],
                state="NOT_FINISHED", win_levels=1, frame=[[[3, 3, c], [4, 4, 4]] for c in colors])


def obs(event, prior, result):
    shape, data = frame_identity(prior["frame"][-1])
    key = [shape, data, prior["state"], prior["levels_completed"], sorted(prior["available_actions"])]
    return dict(event=event["event_id"], before_ref=event["before_ref"], action=event["action"],
                before_digest=semantic_digest(key), response_window="ordered",
                response_projections=dict(ordered=projected_response(prior, result, "ordered")))


class InterruptedRevisit(unittest.TestCase):
    def setUp(self):
        action = {"id": 2}
        one = dict(event_id="one", before_ref="start", action=action)
        gap = dict(event_id="gap", before_ref="one", action={"id": 1})
        self.event = dict(event_id="again", before_ref="gap", action=action)
        self.history = dict(start=({}, state(5)), one=(one, state(6, 7)),
                            gap=(gap, state(5)), again=(self.event, state(6, 7)))
        self.question = dict(subject=["one", "reproduce_response", "revisit"], action=action,
                             before_ref="gap", queries=[], model=None)
        self.decision = dict(repeat_confirmation=dict(mode="revisit", group="one", origin="one",
                             before_ref="gap", question="reproduce_response", ordinal=1, action=action))
        offer = dict(source="repeat_confirmation", action=action)
        self.decisions = dict(one={}, gap=dict(task_arbitration=dict(candidates=[offer])))
        group = dict(schema_version=2, status="pending", origin="one", group="one", before_ref="start",
                     action=action, trigger="public_change", question="reproduce_response", receipts=[],
                     observations=[obs(one, state(5), state(6, 7))], last_event="one",
                     confirmed_repeats=0, remaining=1, followups=[], blocked_command=None,
                     evidence_unit="one_sequential_confirmation_group", effect_stability="not_inferred")
        self.saved = dict(repeat_confirmation=group)
        self.repeat = dict(deepcopy(group), status="interrupted", reason="intervening_public_event",
                           followups=[obs(self.event, state(5), state(6, 7))], revisit=None)

    def proof(self):
        return interrupted_revisit(self.question, self.decision, dict(repeat_confirmation=self.repeat),
                                   self.event, self.history.__getitem__, self.decisions.__getitem__,
                                   {"one": self.saved}.__getitem__, semantic_digest)

    def test_revisited_context_stays_pending(self):
        self.assertEqual(self.proof(), ("pending", "needs_observation"))
        self.history["gap"][0]["action"] = {"id": 7}
        self.assertEqual(self.proof(), ("pending", "needs_observation"))
        self.history["gap"][1]["levels_completed"] = 1
        self.assertIsNone(self.proof())

    def test_original_chain_and_all_intervening_inputs(self):
        for change in (
            lambda: self.repeat.update(confirmed_repeats=1),
            lambda: self.repeat.update(receipts=["one"]),
            lambda: self.repeat.update(effect_stability="inferred"),
            lambda: self.repeat.update(revisit="reproduce_response"),
            lambda: self.repeat["followups"].append(deepcopy(self.repeat["followups"][0])),
            lambda: self.question.update(before_ref="start"),
            lambda: self.history["gap"][0].update(before_ref="gap"),
            lambda: self.history["again"][1].update(frame=state(7)["frame"]),
            lambda: self.decisions["gap"].update(task_arbitration={}),
            lambda: self.repeat["followups"][0].update(before_digest="stale"),
            lambda: self.history["gap"][1].update(frame=state(8)["frame"]),
        ):
            self.setUp()
            change()
            with self.assertRaises(ValueError):
                self.proof()

    def test_terminal_then_same_session_restart_is_only_a_gap(self):
        for defect in ("", "session", "foreign", "full", "level", "shape", "reset", "preceding", "win"):
            with self.subTest(defect=defect):
                self.setUp()
                end = self.history["gap"][1]
                end.update(state="GAME_OVER")
                reset = dict(event_id="reset", before_ref="gap", action={"id": 0})
                opened = dict(state(5), full_reset=False)
                self.history["reset"] = (reset, opened)
                self.event["before_ref"] = self.question["before_ref"] = "reset"
                self.decision["repeat_confirmation"]["before_ref"] = "reset"
                self.repeat["followups"][0]["before_ref"] = "reset"
                if defect:
                    obj, key, value = {
                        "session": (opened, "guid", "unrelated"),
                        "foreign": (end, "game_id", "other"),
                        "full": (opened, "full_reset", True),
                        "level": (end, "levels_completed", 1),
                        "shape": (end, "frame", [[[2]]]),
                        "reset": (reset, "action", {"id": 7}),
                        "preceding": (end, "state", "NOT_FINISHED"),
                        "win": (end, "state", "WIN"),
                    }[defect]
                    obj[key] = value
                    self.assertIsNone(self.proof())
                else:
                    self.assertEqual(self.proof(), ("pending", "needs_observation"))


class MissingPigment(unittest.TestCase):
    def setUp(self):
        self.event = dict(event_id="after", before_ref="prior", action={"id": 1})
        self.query = dict(definition="d", definition_version=1, semantic_digest="s", context="context",
                          reads=["source"], qualification="qual", channel="pigment-0-0", phase=-1,
                          operand=[[0, 0, 3], [1, 0, 3]], query_ref="q", action=self.event["action"],
                          window="final", before_ref="prior", port=1, guard="proven", holds=True,
                          semantics="sufficient", value=True)
        self.row = dict(self.query, event="after", independent=True, observable=False, status="unknown",
                        observation_reason="local_receipt_incomplete", applicability="applicable",
                        agreement="unknown", joint_status="unresolved", actual=None, raw_value=None, raw_effect=None)
        self.prediction = dict(query_scope=["claim-q"], event_reads=["source"],
                               predicted_values={"claim-q": deepcopy(self.query)})
        self.trace = [dict(changed_pixels=1, response_frame=i) for i in range(2)]
        self.evidence = dict(complete=False, public_delta=dict(response_trace=self.trace), effects=[],
                             alternatives=["intermediate_frames_require_separate_interpretation"])
        self.check = dict(effect_query_checks=[self.row], evidence=self.evidence)

    def proof(self, result=None):
        return missing_pigment_votes({"q"}, {"q": self.query}, self.check, self.prediction,
                                     self.event, state(5), result or state(6, 7))

    def test_only_independent_unknown_is_confirmed(self):
        self.assertEqual(self.proof(), {"q": "unknown"})
        self.assertEqual(self.proof(state(7)), {})
        self.assertEqual(self.proof(state(7, 7)), {})
        self.assertEqual(self.proof(state(3, 7)), {})  # member merges then reappears
        self.assertEqual(self.proof(dict(state(6, 7), levels_completed=1)), {})
        self.query.update(semantics="total", guard="disproven", holds=False)
        self.prediction["predicted_values"]["claim-q"] = deepcopy(self.query)
        self.row["applicability"] = "inapplicable"
        self.assertEqual(self.proof(), {"q": "unknown"})

    def test_rejects_incomplete_member_or_scope(self):
        for invalid in (dict(port=2), dict(operand=[[0, 0, 3]]), dict(operand=[[0, 0, 6], [1, 0, 3]]),
                        dict(channel=None), dict(binding={}), dict(phase=0)):
            self.setUp()
            self.query.update(invalid)
            self.assertEqual(self.proof(), {})
        self.setUp()
        self.trace[0]["changed_pixels"] = 0
        self.assertEqual(self.proof(), {})

    def test_rejects_forged_reading_or_fact(self):
        for invalid in (dict(observable=True), dict(status="supported"), dict(actual=2),
                        dict(event="prior"), dict(semantic_digest="changed"), dict(independent=False)):
            self.setUp()
            self.row.update(invalid)
            with self.assertRaises(ValueError):
                self.proof()
        self.setUp()
        self.prediction["query_scope"] = []
        with self.assertRaises(ValueError):
            self.proof()
