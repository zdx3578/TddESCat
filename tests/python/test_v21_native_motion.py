"""A live grant, actual dispatch and paid successor must all occur in the same replay."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_matched_motion import observe, paid_forecasts, pair
from tests.bench.v21_native_motion import MASK, ROLES, compare, contract, encounter, granted


class MotionComparison(unittest.TestCase):
    def test_only_one_setting_can_change(self):
        def launch(role, number=None, **options):
            mode = {} if number is None else {MASK: number}
            return contract(dict(case_sha256=role, diagnostic_overrides=mode),
                            dict(frozen=False, metered_motion_version=1, response_operator_version=49, **mode),
                            dict(environment=dict(base_url="http://127.0.0.1:2144"),
                                 execution=dict(max_ordinary_actions=6, **mode, **options)), role, 6)
        self.assertEqual(launch("recorded"), launch("masked", 6))
        self.assertEqual(launch("recorded"), launch("restored"))
        self.assertNotEqual(launch("recorded"), launch("masked", 6, limit=5))
        for role, number in (("masked", 5), ("masked", True), ("restored", 6), ("masked", None)):
            with self.assertRaises(ValueError):
                launch(role, number)
        with self.assertRaises(ValueError):
            launch("masked", 6, withdraw_click_sequence=4)

    @unittest.skipUnless(os.getenv("TDDE_MOTION_EXPERIMENT"), "Julia motion experiment")
    def test_joined_proof_primary_and_actual_command_split(self):
        data = json.loads(Path(os.environ["TDDE_MOTION_EXPERIMENT"]).read_bytes())
        keys = {k: v["sequence"] for k, v in data["rows"].items()}
        sessions = {"s": 0}

        def ticket(i):
            step, winner = data["stages"][i], data["choices"][i]
            decision, check = step["decision"], step["check"]
            check["event_ref"] = "r"+str(i+6)
            decision["task_arbitration"] = dict(candidates=[winner], choice=winner, ranking_ready=[winner["question"]],
                                                served=[winner["question"]])
            return decision, check
        source = granted(data["choices"][0], *ticket(0), keys, sessions)
        actual, check = ticket(2)
        payment = encounter(actual, check, source, keys, sessions)
        self.assertTrue(payment["supported"])
        self.assertEqual(payment["return_step"], 7)
        alternate = dict(actual, withheld_motions=data["masked"], task_arbitration=dict(candidates=[]))
        excluded = encounter(alternate, {}, source, keys, sessions)
        with self.assertRaises(ValueError):
            encounter(dict(actual, withheld_motions=data["masked"]), check, source, keys, sessions)
        shared = deepcopy(actual)
        shared["question_contracts"][0]["control_use"]["participation"] = "shared"
        with self.assertRaises(ValueError):
            encounter(shared, check, source, keys, sessions)
        before = dict(seq=7, step=5, prefix="before", segment=1, command=1, group=1, visible="r7",
                      encounter=None, confirmation=7)
        target = data["choices"][0]["metered_offer"]["definition"]["target"]
        step = data["applied"]
        step["check"]["event_ref"] = "r8"
        step["decision"]["task_arbitration"] = actual["task_arbitration"]
        payment = encounter(step["decision"], step["check"], source, keys, sessions)
        self.assertEqual(payment["forecasts"]["sample"]["preferred"], "same_site")
        use = step["decision"]["question_contracts"][0]["control_use"]
        result = step["check"]["scoped_settlement"]["motion_application"]
        for change in (dict(selected=None), dict(before_ref="r2"), dict(request="other"), dict(control="wrong"),
                       dict(actual="future"), dict(results=result["results"][:1]), dict(observed=-1)):
            with self.assertRaises(ValueError):
                paid_forecasts(use, dict(result, **change), payment["fact"], keys)
        source["verified"] = True
        payment["independent"] = True
        action = data["rows"]["r8"]
        original, current = data["raw"]["r7"], data["raw"]["r8"]
        measured = observe(target, action, original, current)
        event = dict(before, seq=8, step=6, prefix="start", command=(2, -1, -1), visible="r8", encounter=payment,
                     confirmation=8, exclusions=0, event="r8", motion_observation=measured)
        alt = dict(action, action=dict(id=1))
        # Synthetic intervention with the same strip debit and a distinct landing.
        changed = deepcopy(current)
        changed["action_input"] = alt["action"]
        frame = changed["frame"][-1]
        for i in (1, 2):
            frame[i][0], frame[i][4] = frame[i][4], 0
        absent = dict(event, command=(1, -1, -1), encounter=excluded, visible="different", exclusions=1,
                      motion_observation=observe(target, alt, original, changed))
        measured_pair = pair((event, absent, event))
        self.assertTrue(measured_pair["different_landing"] and measured_pair["same_debit"])
        self.assertEqual(measured_pair["prefixes"], 1)
        self.assertFalse(measured_pair["clock_excluded"])
        for raw, result in ((dict(changed, frame=original["frame"]), "unequal_debit"),
                            (dict(changed, frame=changed["frame"]*2), "unreadable"),
                            (dict(changed, full_reset=True), "unreadable"),
                            (dict(changed, levels_completed=1), "unreadable"),
                            (dict(changed, frame=current["frame"]), "same_landing")):
            alternative = dict(absent, motion_observation=observe(target, alt, original, raw))
            self.assertEqual(pair((event, alternative, event))["status"], result)
        with self.assertRaises(ValueError):
            observe(target, alt, original, current)
        with self.assertRaises(ValueError):
            pair((event, dict(absent, motion_observation=dict(absent["motion_observation"], cost=2)), event))
        runs = {role: dict(game="g", build="version", budget=6, contract="one", chain=role, target=source,
                           events=[before, deepcopy(absent if role == "masked" else event)]) for role in ROLES}
        self.assertEqual(compare(runs)["status"], "confirmed_command_effect")
        self.assertEqual(compare(runs)["intervention"]["status"], "different_landing")
        trial = deepcopy(runs)
        trial["restored"]["events"][1]["encounter"]["forecasts"]["sample"]["preferred"] = "displacement"
        self.assertEqual(compare(trial)["status"], "restored_forecasts_differ")
        trial = deepcopy(runs)
        trial["masked"]["events"][1].pop("motion_observation")
        with self.assertRaises(ValueError):
            compare(trial)
        trial = deepcopy(runs)
        trial["recorded"]["events"][1]["encounter"]["independent"] = False
        self.assertEqual(compare(trial)["status"], "dispatch_without_independent_support")
        for field, value, status in (("prefix", "other", "different_input_prefix"),
                                     ("command", event["command"], "receipts_diverged_under_same_command"),
                                     ("encounter", None, "different_activation")):
            trial = deepcopy(runs)
            trial["masked"]["events"][1][field] = value
            self.assertEqual(compare(trial)["status"], status)
        trial = deepcopy(runs)
        trial["recorded"]["events"][1]["encounter"]["supported"] = False
        self.assertEqual(compare(trial)["status"], "dispatch_without_independent_support")
        trial["recorded"]["events"][1]["encounter"]["status"] = "other_reader"
        self.assertEqual(compare(trial)["status"], "different_command_without_primary_adoption")
        trial["restored"]["target"] = None
        self.assertEqual(compare(trial)["status"], "unmatched_primary_motion_grant")
        trial["restored"]["chain"] = trial["masked"]["chain"]
        with self.assertRaises(ValueError):
            compare(trial)
