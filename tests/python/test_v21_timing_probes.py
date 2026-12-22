from collections import Counter
from copy import deepcopy
import unittest

from scripts.v21_operator_monitor import check_primitive_contract, verify_primitive_menu
from scripts.v21_response_operator import Screen
from scripts.v21_response_clocks import trace
from scripts.v21_timing_probes import context, opportunities, settle, verify_service


def prefix():
    rows = []
    pictures = []
    for i, aid in enumerate((0, 1, 3, 2, 1), 1):
        f = [[0]*13 for _ in range(6)]
        f[0][:12] = [2]*(13-i) + [4]*(i-1)
        if i == 4:
            f[4][3] = 8
        b = Screen(f)
        b.context = context(dict(levels_completed=0, available_actions=[1, 2, 3]))
        b.origin = f"s{i}"
        if pictures:
            a = pictures[-1]
            b.ticks = trace(a, b)
            rows.append((b.origin, (aid, -1, -1), a, b))
        pictures.append(b)
    return rows, pictures[-1]


def dispatch():
    history, screen = prefix()
    probe = opportunities(history, screen, [1, 2, 3])
    action = dict(id=2)
    candidate = dict(source="intervention", action=action, question="new", control=False,
                     reason="sample_action_alternative", operator_probe=dict(version=5, history=None, timing=probe[2]))
    arb = dict(choice=candidate, candidates=[candidate], served=["new"])
    ticket = dict(question="new", primary=True, test=probe[2])
    decision = dict(task_arbitration=arb, timing_experiment=ticket)
    event = dict(before_ref="s5", event_id="s6", action=action)
    prior = dict(frame=[screen.pixels], game_id="g", guid="s", levels_completed=0, state="NOT_FINISHED")
    after = deepcopy(prior)
    after["frame"][0][0][7] = 4
    after["frame"][0][4][3] = 8
    groups = {f"s{i}": f"g{i}" for i in range(1, 7)}
    check = dict(timing_experiment=settle(ticket, event, prior, after, groups))
    return probe, decision, check, event, prior, after, groups


class TemporalProbeTests(unittest.TestCase):
    def test_exclusions_and_opportunities(self):
        history, screen = prefix()
        p = opportunities(history, screen, [1, 2, 3])
        self.assertEqual(set(p), {2})
        self.assertEqual(p[2]["reads"], ["s1", "s2", "s3", "s4", "s5"])
        self.assertEqual((p[2]["direct"]["writes"], p[2]["lag"]["writes"]), ("03040008", ""))
        self.assertFalse(opportunities(history, screen, [1, 3]))
        history[1][3].timing = True
        self.assertFalse(opportunities(history, screen, [2]))
        history[1][3].timing = False
        history[2][2].context = ()
        self.assertFalse(opportunities(history, screen, [2]))

    def test_pending_primitive_not_released(self):
        history, screen = prefix()
        offer = dispatch()[1]["task_arbitration"]["choice"]
        prior = dict(levels_completed=0, available_actions=[1, 2, 3])
        menu = dict(version=2, ordinal=4, menu=[1, 2, 3], scheduled=[1, 2, 3], presented=[2])
        dec = dict(primitive_menu=menu, task_arbitration=dict(candidates=[offer]))
        options = {}
        verify_primitive_menu(dec, prior, (history, screen), {}, 4, timing=options)
        self.assertEqual(set(options), {2})
        with self.assertRaises(ValueError):
            verify_primitive_menu(dec, prior, (history, screen), {(0, 2): (2, 7)}, 4, timing={})
        with self.assertRaises(ValueError):
            verify_primitive_menu(dec, prior, (history, screen), {}, 4)
        dec["task_arbitration"]["candidates"] = []
        dec["primitive_menu"]["presented"] = []
        with self.assertRaises(ValueError):
            verify_primitive_menu(dec, prior, (history, screen), {}, 4, timing={})

    def test_served_and_frozen(self):
        args = dispatch()
        counts = Counter()
        verify_service(*args, counts)
        self.assertEqual(counts, dict(offered=1, primary=1, measured=1, separate=1, exclusive=1, refutations=2))
        for modify in (lambda d, c: d["task_arbitration"]["served"].clear(),
                       lambda d, c: d.pop("timing_experiment"),
                       lambda d, c: c["timing_experiment"].update(control=True),
                       lambda d, c: d["timing_experiment"].update(primary=False),
                       lambda d, c: c["timing_experiment"].update(origin="unknown"),
                       lambda d, c: c["timing_experiment"]["excluded"].pop()):
            changed = deepcopy(args)
            modify(*changed[1:3])
            with self.assertRaises(ValueError):
                verify_service(*changed, Counter())
        _, decision, _, event, prior, after, groups = args
        ticket = decision["timing_experiment"]
        after["frame"][0][4][3] = 0
        self.assertEqual(settle(ticket, event, prior, after, groups)["matches"], ["cadence", "lag"])
        for group in ("g1", "g3", None):
            self.assertFalse(settle(ticket, event, prior, after, dict(groups, s6=group))["excluded"])
        self.assertFalse(settle(ticket, event, prior, prior, groups)["excluded"])
        after["frame"] *= 2
        self.assertEqual(settle(ticket, event, prior, after, groups)["status"], "unread")

    def test_invalid_experiment_protocol(self):
        session = dict(timing_effect_version=1, response_operator_version=50, timing_probe_version=1,
                       primitive_probe_version=1, frozen=False)
        plan = dict(planning=dict(autonomous=True))
        check_primitive_contract(session, plan)
        for options in (dict(timing_probe_version=True), dict(timing_probe_version=0),
                        dict(timing_effect_version=0), dict(frozen=True)):
            with self.assertRaises(ValueError):
                check_primitive_contract(dict(session, **options), plan)
