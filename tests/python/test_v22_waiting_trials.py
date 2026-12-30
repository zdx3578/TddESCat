"""The opponent and its actual obligations are fixed before later receipts."""
from copy import deepcopy
import unittest

from tests.bench.v22_waiting_trials import price, after_request, overlap, continuation, appointment
from tests.python.test_v22_conditional_live import reply


def ready():
    goal = dict(consumer=[2, -1, -1], goals=[[0, 0, 5]], holds=[], output=[[0, 0, 9]])
    permission = dict(eligible=True, check=dict(throughout=0, endpoint=0))
    response = dict(monitor=dict(holds=[[1, 0, 0]], carried=False, admitted=True))
    second = dict(scheduled=[3, -1, -1], original=[1, -1, -1], monitor=goal["consumer"],
                  physical=goal["consumer"])
    return dict(permit=permission, reply=response, commands=second, end=goal, trailing=[3, -1, -1])


class Stronger(unittest.TestCase):
    def test_two_deadlines_and_three_step_return_to_start(self):
        earlier = ready()
        a, b, c = reply(1, 4), reply(5, 1), reply(9, 2)
        d = reply(1, 3)
        active = price(earlier, a, b, c)
        later = price(earlier, a, b, c, d)
        self.assertTrue(active["attained"] and active["earned"])
        self.assertEqual(active["cost"], 2)
        self.assertEqual(later["cost"], 3)
        self.assertEqual(later["new"], 0)
        self.assertFalse(later["attained"])
        c["frame"].insert(0, deepcopy(c["frame"][0]))
        c["frame"][0][0][1] = 7
        rejected = price(earlier, a, b, c)
        self.assertEqual(rejected["damage"], 1)
        self.assertTrue(rejected["whole"])
        self.assertFalse(rejected["attained"])
        self.assertFalse(price(earlier, a, b, c, reply(9, 3))["attained"])

    def test_no_transfer_and_no_achievement_in_another_level(self):
        order = ready()
        a, b, c = reply(1, 4), reply(5, 1), reply(9, 2)
        order["reply"]["monitor"]["admitted"] = False
        order["reply"]["monitor"]["carried"] = True
        unlicensed = price(order, a, b, c)
        self.assertFalse(unlicensed["earned"])
        self.assertFalse(unlicensed["attained"])
        self.assertTrue(unlicensed["whole"])
        terminal = price(order, a, b, c, reply(1, 3, level=1))
        self.assertIsNone(terminal["attained"])
        self.assertEqual(terminal["progress"], 1)
        with self.assertRaises(ValueError):
            price(order, a, b, c, reply(1, 1))

    def test_unchanged_progress_is_not_assigned_to_an_unissued_command(self):
        order = ready()
        a, b = reply(1, 4), reply(5, 1)
        self.assertIsNone(price(order, a, b, None)["progress"])
        self.assertEqual(continuation(order, b, None), "unmatched")
        self.assertEqual(continuation(order, b, reply(9, 2, state="WIN")), "boundary")
        self.assertEqual(continuation(order, b, reply(9, 2)), "issue")
        after = dict(reply(9, 2), available_actions=[1, 2])
        self.assertEqual(continuation(order, b, after), "illegal")
        self.assertEqual(continuation(dict(order, trailing=None), b, reply(9, 2)), "budget")

    def test_third_command_is_set_before_the_second_result(self):
        a, b = reply(1, 4), reply(5, 1)
        menu = dict(index=2, basis=[[1, -1, -1], [2, -1, -1], [3, -1, -1]], active=[1, 2, 3])
        later, following = appointment(dict(menu=menu, remaining=3, budget=50), a, b)
        self.assertTrue(following in later["commands"])
        self.assertIsNone(appointment(dict(menu=menu, remaining=2, budget=50), a, b)[1])
        self.assertEqual(appointment(dict(menu=menu, remaining=3, budget=50), a, reply(5, 1, level=1)),
                         (None, None))
        fixed = after_request(dict(menu=menu, remaining=2, budget=50), a, b, ready()["end"])
        self.assertIn(ready()["end"]["consumer"], fixed["commands"])

    def test_previous_counterfactual_first_address_is_also_a_preview(self):
        self.assertEqual(overlap("g", "p", {"g": {"p"}}, {"g": {"q"}}), ["development"])
        self.assertEqual(overlap("g", "q", {"g": {"p"}}, {"g": {"q"}}), ["measurement"])
        self.assertEqual(overlap("g", "r", {"g": {"p"}}, {"g": {"q"}}), [])
        self.assertEqual(overlap("g", "r", {"g": {"r"}}, {"g": {"r"}}), ["development", "measurement"])
    def test_the_third_step_cannot_retroactively_pay_a_failed_caller(self):
        order = ready()
        measured = price(order, reply(1, 4), reply(5, 1), reply(1, 2), reply(9, 3))
        self.assertTrue(measured["later_only"])
        self.assertFalse(measured["retained"] or measured["earned"])

    def test_the_native_opponent_is_paid_once_before_returning_to_the_neutral_history(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tests.bench.v22_conditional_live import branch_key, sequence, digest, raw_samples
        from tests.bench.v22_waiting_check import opening
        from tests.bench.v22_waiting_trials import Strong
        from tests.python.test_v22_waiting_check import raw_case

        class Physical(Strong):
            def submit(self, game, history, command, stamp):
                state = reply([1, 5, 9, 1][command[0]], command[0])
                key = branch_key(game, sequence(game, history), command)
                return dict(status="aligned", sha256=key, receipt=digest(state)), state

        previous, samples, menu, data = raw_case()
        selected, caller = [1, -1, -1], [2, -1, -1]
        data["summary"].update(offer=dict(kind="experiment", command=selected), served=True)
        data["summary"]["ballot"].update(selected=selected, changed=True)
        data["watch"]["selected"] = selected
        case = opening("game", previous, samples, menu, data, 50)

        def actor(request):
            event, baseline = request["event"], request["commands"][0]
            return dict(guard=dict(progress=0, boundary="continuous"),
                        later=dict(before=event, served=False, offer=None,
                                   ballot=dict(selected=baseline, without=baseline, changed=False)),
                        monitor=dict(admitted=True, selected=caller, carried=False, preserves=True, holds=[],
                                     single="withdrawn", complete="withdrawn",
                                     outcome=dict(event=event, consumer=caller, status="natural",
                                                  authority=False, ready=True)))

        with TemporaryDirectory() as output:
            controller = Physical(Path(output), "old", "fixture")
            issued = controller.attest(case["prefix"]+"-first", dict(scope="old", case=case))
            record = controller.reserve(case, issued, previous, raw_samples(previous), actor)
            order = dict(record, case=case, seal=issued)
            charges = controller.measure(order, previous)
            self.assertEqual(len(charges), 2)
            self.assertEqual(sum(int(r["second"]["earned"]) for r in charges), 1)
            self.assertEqual(len({tuple(r["third"]["command"]) for r in charges}), 1)
            self.assertEqual(len(previous), 4)
            order["reservation"]["commands"]["monitor"] = [3, -1, -1]
            with self.assertRaises(ValueError):
                controller.measure(order, previous)
