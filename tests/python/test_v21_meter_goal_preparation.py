"""Recompute the goal-specific experiment from public pixels, without an exact successor."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_effect_readers import meter_goal_requirements, pending_meter_goals
from scripts.v21_queries import check_protocol, verify_batch, wire_hash


class MeterGoalProtocol(unittest.TestCase):
    def test_fixed_session_marker_and_legacy_reader(self):
        session = dict(unified_cognition_version=1, effect_query_version=2)
        batch = dict(transfer=False, effect_query_version=2)
        decision = dict(unified_cognition_version=1, query_batch=batch)
        check_protocol(session, decision)
        current = dict(session, meter_goal_version=1)
        with self.assertRaisesRegex(ValueError, "Meter preparation protocol changed"):
            check_protocol(current, decision)  # Downgrade removed both marker and all new duties.
        batch["meter_goal_version"] = 1
        check_protocol(current, decision)
        with self.assertRaises(ValueError):
            check_protocol(session, decision)
        with self.assertRaisesRegex(ValueError, "Meter preparation protocol changed"):
            check_protocol(dict(current, meter_goal_version=2), decision)
        batch["meter_goal_version"] = 2
        with self.assertRaisesRegex(ValueError, "Meter preparation protocol changed"):
            check_protocol(current, decision)
        current["meter_goal_version"] = 2
        check_protocol(current, decision)
        for invalid in (None, False, True, 0, 1.0, 2.0, "1", 3):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                check_protocol(dict(current, meter_goal_version=invalid), decision)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                check_protocol(current, dict(decision, query_batch=dict(batch, meter_goal_version=invalid)))

    def test_no_meter_does_not_create_a_preparation(self):
        batch = dict(meter_goal_version=2, effect_query_version=2, transfer=False, attempts=[])
        decision = dict(goal_producers=dict(goals=[dict(goal_action=dict(id=1),
                        preparation=dict(kind="joint_public_rows", rows=[[0, 0, 5]]))]))
        self.assertFalse(pending_meter_goals(batch, decision, {}, dict(frame=[[[0]]]), None))

    def test_reverse_vertical_strip_interval(self):
        face = dict(box=dict(x=2, y=1, width=1, height=6), fill=5)
        contract = dict(source=dict(binding=dict(face=face, blank=2, from_end=True)))
        port = dict(port=1, family="measurement", contract=contract, expected=None, complete=True)
        joint = dict(complete=True, gap=None, rows=[dict(values=[3]), dict(values=[5])])
        e = dict(reason="competing_measurement_successors", joint=joint, effects=[port])

        def uses(*rows, version=2):
            goals = [dict(definition="g", preparation=dict(rows=rows))]
            return list(meter_goal_requirements(e, goals, meter_version=version))

        use, = uses((2, 4, 5), (2, 1, 2))
        self.assertEqual((use["kind"], use["lower"], use["upper"]), ("interval", 3, 5))
        self.assertEqual(uses((2, 4, 5), (2, 1, 2), version=1), [use])
        self.assertFalse(uses((2, 3, 5), version=1))
        split, = uses((2, 3, 5))
        self.assertEqual((split["reason"], split["satisfying"]), ("distinguish_goal_rows", [2]))
        joint["rows"].append(dict(values=[3]))
        split, = uses((2, 4, 5), (2, 2, 2))
        self.assertEqual(split["satisfying"], [1, 3])
        self.assertFalse(uses((2, 1, 5)))
        self.assertFalse(uses((2, 3, 5), (2, 2, 2)))  # 4 lies inside the envelope but not in the set.
        self.assertFalse(uses((2, 4, 5), (0, 1, 2)))
        joint["complete"] = False
        self.assertFalse(uses((2, 4, 5)))


@unittest.skipUnless(os.environ.get("TDDE_METER_GOAL_CASES"), "Julia meter preparation fixture")
class MeterGoalReceipts(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads(Path(os.environ["TDDE_METER_GOAL_CASES"]).read_bytes())

    def replay(self):
        heads = {}
        answers = []
        for case in self.fixture["cases"]:
            prefix = {e["event"]["event_id"]: (e["event"], e["response"]) for e in self.fixture["prefix"]
                      if e["event"]["sequence"] < case["event"]["sequence"]}
            self.assertEqual(prefix[case["event"]["before_ref"]][1], case["prior"])
            answers.extend(verify_batch(**case, heads=heads, receipt=prefix.__getitem__, local=set(prefix)).values())
        return answers

    def test_confirmed_shortfall_refutes_only_the_new_goal(self):
        self.assertEqual(self.replay(), [("resolved", "separated"), ("resolved", "neither")])
        case = self.fixture["cases"][-1]
        batch = case["decision"]["query_batch"]
        binding, = batch["attempts"][0]["bindings"]
        self.assertEqual(sum(d["status"] == "due" for d in binding["duties"]), 1)
        check, = case["check"]["query_results"][0]["outcomes"][0]["checks"]
        self.assertFalse(check["value"])
        self.assertEqual(check["verdict"], "refuted")

    def test_split_uses_current_sample_and_rejects_tampering(self):
        if self.fixture["cases"][0]["decision"]["query_batch"]["meter_goal_version"] == 1:
            self.skipTest("Legacy fixture predates split queries")
        self.fixture = original = self.fixture["mixed"]
        self.assertEqual(self.replay(), [("resolved", "separated"), ("resolved", "separated")])
        for change in ("erase", "rows", "failures", "guarantee", "old_length", "verdict"):
            with self.subTest(change=change):
                self.fixture = deepcopy(original)
                case = self.fixture["cases"][-1]
                batch = case["decision"]["query_batch"]
                row, = batch["attempts"]
                binding, = row["bindings"]
                due, = (d for d in binding["duties"] if d["status"] == "due")
                rejected = binding["rejections"][due["rejection"] - 1]
                answers = rejected["plan"]["projection"]["answers"]
                answer = answers[due["use"] - 1]
                query = answer["requirement"]
                self.assertEqual(query["reason"], "distinguish_goal_rows")
                self.assertIsNone(answer["value"])
                self.assertIs(answer["guarantee"], False)
                outcome, = case["check"]["query_results"][0]["outcomes"]
                check, = outcome["checks"]
                joint, = outcome["joint"]
                self.assertIs(check["value"], False)
                self.assertEqual(check["verdict"], "observed")
                self.assertEqual(joint["matching"], answer["failing"])
                if change == "erase":
                    answers.pop()
                    binding["duties"].remove(due)
                    binding["readers"] = []
                elif change == "rows":
                    query["satisfying"] = answer["failing"]
                elif change == "failures":
                    answer["failing"] = []
                elif change == "guarantee":
                    answer["guarantee"] = True
                elif change == "old_length":
                    rows = rejected["evidence"]["joint"]["rows"]
                    joint["matching"] = [i for i, r in enumerate(rows, 1) if r["values"] == [4]]
                else:
                    check["verdict"] = "supported"
                row["version"] = wire_hash(dict(context=batch["context"], bindings=row["bindings"], reason=row["reason"]))
                with self.assertRaises(ValueError):
                    self.replay()

    def test_stale_goal_or_erased_obligation_detected_after_rehash(self):
        original = self.fixture
        for change in ("drop", "exact", "bounds", "joint", "wrong_goal", "history", "source", "calibration", "reads"):
            with self.subTest(change=change):
                self.fixture = deepcopy(original)
                decision = self.fixture["cases"][-1]["decision"]
                batch = decision["query_batch"]
                row, = batch["attempts"]
                b, = row["bindings"]
                plan, = (r["plan"] for r in b["rejections"] if r["evidence"]["effects"][0]["family"] == "measurement")
                answers = plan["projection"]["answers"]
                query = answers[-1]["requirement"]
                self.assertEqual(query["reason"], "goal_public_rows")
                if change == "drop":
                    answers.pop()
                    b["duties"] = [d for d in b["duties"] if d["status"] != "due"]
                    b["readers"] = []
                elif change == "exact":
                    answers[0]["value"] = 4
                elif change == "bounds":
                    query["lower"] -= 1
                elif change == "joint":
                    query["joint"] = "other"
                elif change == "wrong_goal":
                    query["goal"] = "other"
                elif change == "history":
                    b["duties"][-1]["status"] = "waiting"
                elif change == "source":
                    self.fixture["prefix"][3]["response"]["frame"][-1][1][3] = 2
                elif change == "calibration":
                    self.fixture["prefix"][5]["response"]["frame"][-1][1][2] = 2
                else:
                    b["reads"].remove("e-3")
                row["version"] = wire_hash(dict(context=batch["context"], bindings=row["bindings"], reason=row["reason"]))
                with self.assertRaises(ValueError):
                    self.replay()
