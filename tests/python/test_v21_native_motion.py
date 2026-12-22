"""A live grant, actual dispatch and paid successor must all occur in the same replay."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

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
        event = dict(before, seq=8, step=6, prefix="start", command=2, visible="r8", encounter=payment,
                     confirmation=8, exclusions=0)
        absent = dict(event, command=1, encounter=excluded, visible="different", exclusions=1)
        runs = {role: dict(game="g", build="version", budget=6, contract="one", chain=role, target=source,
                           events=[before, deepcopy(absent if role == "masked" else event)]) for role in ROLES}
        self.assertEqual(compare(runs)["status"], "confirmed_command_effect")
        for field, value, status in (("prefix", "other", "different_input_prefix"),
                                     ("command", 2, "receipts_diverged_under_same_command"),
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
