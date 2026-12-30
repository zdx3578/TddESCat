"""A waiting consumer is not a first-action bidder or a claim on an existing continuation."""
import unittest

from tests.bench.v22_conditional_opening import next_menu
from tests.bench.v22_waiting_check import opening, guarded, reverse_menu
from tests.python.test_v22_conditional_live import prefix


def raw_case():
    history, prior, samples, plan = prefix()
    chosen = plan["chosen"]
    first = plan["menu"]["commands"][0]
    summary = dict(anchor=history[0]["event"], before=plan["before"], offer=None, served=False, question=None,
                   ballot=dict(selected=first, without=first, changed=False))
    payment = dict(mode=chosen["mode"], use=chosen["use"], before=plan["before"], selected=first,
                   refs=chosen["qualification"]["witnesses"], groups=chosen["qualification"]["groups"],
                   authority=False, reads=[s.event for s in samples], ticket="signed")
    return history, samples, plan["menu"], dict(summary=summary, watch=payment)


class Waiting(unittest.TestCase):
    def test_monitor_does_not_select_the_producer_or_use_future_witnesses(self):
        history, samples, menu, data = raw_case()
        case = opening("game", history, samples, menu, data, 50)
        self.assertEqual(case["first"], menu["commands"][0])
        self.assertNotEqual(case["chosen"]["suggested"], case["first"])
        self.assertFalse(case["authority"])
        for key, value in (("selected", case["chosen"]["suggested"]), ("authority", True),
                           ("refs", ["later"]), ("groups", ["same", "same"])):
            with self.assertRaises(ValueError):
                opening("game", history, samples, menu, dict(data, watch=dict(data["watch"], **{key: value})), 50)
        with self.assertRaises(ValueError):
            opening("game", history, samples, menu, dict(data, watch=None), 50)

    def test_protected_or_already_served_continuation_cannot_be_displaced(self):
        native, caller = [6, 2, 3], [6, 3, 2]
        for can, prior, stable, expected in ((True, False, True, caller), (True, True, True, native),
                                              (True, False, False, native), (False, False, True, native)):
            selected, admitted = guarded(native, caller, can, prior, stable)
            self.assertEqual(selected, expected)
            self.assertEqual(admitted, selected == caller)
        self.assertEqual(guarded(native, native, True, True, False), (native, True))
        self.assertEqual(guarded(native, native, False, True, False), (native, False))

    def test_reverse_tour_still_covers_every_ordered_pair_once_and_restarts(self):
        forward = back = None
        a, b = [], []
        for _ in range(25):
            forward = next_menu(forward, [[0]], range(1, 6), 50)
            back = reverse_menu(back, [[0]], range(1, 6), 50)
            a.append(tuple(forward["commands"][0]))
            b.append(tuple(back["commands"][0]))
        self.assertEqual(a[::-1], b)
        self.assertEqual(len(set(zip(b, b[1:]+b[:1]))), 25)
        self.assertNotEqual(a[0], b[0])
        self.assertEqual(reverse_menu(back, [[0]], [6, 7], 50)["index"], 0)
