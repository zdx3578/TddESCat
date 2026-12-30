"""No branch can purchase a different use with a shared wire."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import unittest

import numpy as np

from tests.bench.v22_conditional_opening import choose, next_menu
from tests.bench.v22_conditional_live import authorize, measure, append, issue
from tests.bench.v22_generated_prefix import raw_samples


def reply(value, action, *, level=0, state="NOT_FINISHED"):
    frame = np.zeros((64, 64), dtype=np.uint8)
    frame[0, 0] = value
    return dict(frame=[frame.tolist()], action_input=dict(id=action, data={}), levels_completed=level,
                available_actions=[1, 2, 3], state=state, full_reset=not action, win_levels=4)


def prefix():
    history = []
    for i, v in enumerate([1, 5, 9, 1]):
        append("game", history, [i, -1, -1], reply(v, i), dict(sha256="event"+str(i), receipt=str(i)))
    prior = history[-1]["response"]
    samples = raw_samples(history)
    menu = next_menu(None, prior["frame"][-1], prior["available_actions"], 50)
    chosen, _ = choose(samples, prior, menu["commands"], None, 50)
    return history, prior, samples, dict(chosen=chosen, game="game", before=history[-1]["event"],
                                         menu=menu, remaining=3, step=4, budget=50)


class Trial(unittest.TestCase):
    def test_independent_conditional_and_neutral_controls_have_the_same_cost(self):
        _, prior, samples, case = prefix()
        first = reply(5, 1)
        grant = authorize(case, prior, samples, [1, -1, -1], first, dict(sha256="open1"))
        self.assertTrue(grant["eligible"])
        self.assertNotEqual(grant["commands"]["rebind"], grant["commands"]["control"])
        final = reply(9, 2)
        final["frame"][-1][3][4] = 7
        result = measure(case, grant, prior, first, [2, -1, -1], final)
        self.assertEqual((result["cost"], result["members"]["new"], result["members"]["outside"]), (2, 1, 1))
        self.assertTrue(result["earned"])
        self.assertFalse(measure(case, grant, prior, first, [3, -1, -1], reply(9, 3))["earned"])

    def test_missing_prerequisite_or_phase_damage_cannot_borrow_a_second_command(self):
        _, prior, samples, case = prefix()
        first = reply(8, 1)
        grant = authorize(case, prior, samples, [1, -1, -1], first, dict(sha256="open1"))
        self.assertFalse(grant["eligible"])
        self.assertEqual(grant["commands"]["control"], grant["commands"]["rebind"])
        self.assertFalse(measure(case, grant, prior, first, [2, -1, -1], reply(9, 2))["earned"])
        case["chosen"]["use"]["holds"].append([1, 1, 0])
        first = reply(5, 1)
        first["frame"].insert(0, deepcopy(first["frame"][0]))
        first["frame"][0][1][1] = 3
        rejected = authorize(case, prior, samples, [1, -1, -1], first, dict(sha256="open2"))
        self.assertEqual(rejected["check"]["throughout"], 1)
        self.assertFalse(rejected["eligible"])

    def test_direct_achievement_is_not_a_continuation_and_boundary_remains_unknown(self):
        _, prior, samples, case = prefix()
        first = reply(9, 1)
        grant = authorize(case, prior, samples, [1, -1, -1], first, dict(sha256="open1"))
        self.assertTrue(grant["direct"])
        self.assertFalse(grant["eligible"])
        blocked = authorize(case, prior, samples, [1, -1, -1], reply(8, 1, level=1), dict(sha256="next"))
        self.assertEqual(blocked["progress"], 1)
        self.assertIsNone(blocked["members"])
        self.assertFalse(any(blocked["commands"].values()))
        result = measure(case, grant, prior, first, [2, -1, -1], reply(9, 2, level=1))
        self.assertEqual(result["progress"], 1)
        self.assertIsNone(result["members"])
        self.assertIsNone(result["earned"])
        lost = authorize(case, prior, samples, [1, -1, -1], None, dict(sha256="diverged"))
        self.assertIsNone(lost["progress"])
        self.assertFalse(any(lost["commands"].values()))

    def test_preissue_excludes_altered_menu_or_original_arm(self):
        history, prior, samples, case = prefix()
        n = case["menu"]
        original = n["commands"][0]
        claim = dict(before=history[-1]["event"], anchor=history[0]["event"], offer=None,
                     ballot=dict(selected=original, without=original, changed=False))
        announced = issue("game", history, samples, n, claim, 50)
        self.assertEqual(announced["labels"]["ballot"], original)
        self.assertEqual(announced["labels"]["active"], [1, -1, -1])
        for field in ("before", "anchor"):
            with self.assertRaises(ValueError):
                issue("game", history, samples, n, dict(claim, **{field: "other"}), 50)
        claim["ballot"]["without"] = [2, -1, -1]
        with self.assertRaises(ValueError):
            issue("game", history, samples, n, claim, 50)
        with self.assertRaises(ValueError):
            issue("game", history, samples[:-1], n, claim, 50)

    def test_receipt_echo_is_checked(self):
        with self.assertRaises(ValueError):
            append("game", [], [1, -1, -1], reply(1, 2), dict(sha256="event", receipt="receipt"))

    def test_all_branch_commands_are_frozen_before_second_wire(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tests.bench.v22_conditional_live import Live, digest, sequence, branch_key

        class Simulated(Live):
            def submit(self, game, history, command, stamp):
                state = reply([1, 5, 9, 1][command[0]], command[0])
                key = branch_key(game, sequence(game, history), command)
                return dict(status="aligned", sha256=key, receipt=digest(state)), state

        class Original:
            def __call__(self, request, reply=True):
                if "initial" in request:
                    self.anchor = self.last = request["event"]
                elif "response" in request:
                    self.last = request["event"]
                    return dict(boundary="continuous")
                elif reply:
                    command = request["commands"][0]
                    return dict(anchor=self.anchor, before=self.last, offer=None,
                                ballot=dict(selected=command, without=command, changed=False))

        with TemporaryDirectory() as folder:
            controller = Simulated(Path(folder), "fixture", "no_sdk")
            with redirect_stdout(StringIO()):
                rows, history = controller.traversal("anonymous", 12, Original())
            self.assertEqual(len(rows["visits"]), 12)
            claims = [r for r in rows["visits"] if r["case"]["chosen"]]
            self.assertGreater(len(claims), 0)
            self.assertLess(len(claims), len(rows["visits"]))
            self.assertTrue(all(controller.comparison(r, history) for r in claims))
            before = next(r for r in claims if not r["case"]["labels"]["active"])
            altered = dict(before, advance="changed")
            with self.assertRaises(ValueError):
                controller.comparison(altered, history)
            with self.assertRaises(ValueError):
                controller.comparison(dict(before, seal="changed"), history)

            crossed = deepcopy(before)
            crossed["case"]["chosen"]["use"]["output"][0][-1] += 1
            with self.assertRaises(ValueError):
                controller.comparison(crossed, history)

    def test_crossed_first_and_second_action_are_rejected(self):
        _, prior, samples, case = prefix()
        with self.assertRaises(ValueError):
            authorize(case, prior, samples, [2, -1, -1], reply(5, 1), dict(sha256="arm-a"))
        grant = authorize(case, prior, samples, [1, -1, -1], reply(5, 1), dict(sha256="arm-b"))
        with self.assertRaises(ValueError):
            measure(case, grant, prior, reply(5, 2), [2, -1, -1], reply(9, 2))
