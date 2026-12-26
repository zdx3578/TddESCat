"""Counterexamples for exhaustive physical bounds. Never generate a benchmark answer."""

from pathlib import Path
from types import SimpleNamespace
import os
import tempfile
import unittest

from tests.bench import v21_control_menu_check as audit
from tests.bench import v21_control_menu_dispatch as run
from tests.bench import v21_control_menu_register as registration
from tests.bench.v21_control_cap_inputs import stamp
from tests.python.test_v21_control_limits import state


OPPONENT = (1, -1, -1)
OTHER = (2, -1, -1)
THIRD = (3, -1, -1)
DOMAIN = {OPPONENT, OTHER, THIRD}


def context():
    return SimpleNamespace(index=1, before=state(), rival=state(), baseline=OPPONENT,
                           target=((0, 0, 0, 7), (1, 0, 0, 1)))


def proposal(physical, evidence=None):
    active = audit.Observation(physical, evidence or audit.Native())
    active.record(OPPONENT, result(physical.rival), "continue")
    return active


def result(screen):
    return dict(status="ok", at=1, receipt=screen, wall_ns=1, cpu_ns=1)


class Complement(unittest.TestCase):
    def test_inclusive_public_ranges_and_simple_buttons_without_isolated(self):
        clicks = [(6, x, y) for y in (0, 1) for x in (0, 1, 2)]
        schema = dict(point=dict(x=dict(minimum=0, maximum=2), y=dict(minimum=0, maximum=1)),
                      count=6, digest=stamp(clicks))
        before = SimpleNamespace(menu=[1, 6, 7])
        known = [OPPONENT, clicks[1]]
        full, rest = audit.parameter_space(schema, before, known)
        self.assertEqual(full, {OPPONENT, *clicks})
        self.assertEqual(rest, [clicks[0], *clicks[2:]])
        self.assertEqual(rest, registration.remaining(dict(known=known, remaining=5), clicks))
        for invalid in ([clicks[1]], [*known, OPPONENT], [*known, (7, -1, -1)], [*known, (6, 3, 1)]):
            self.assertRaises(ValueError, audit.parameter_space, schema, before, invalid)

    def test_individual_hits_do_not_compose_into_one_solution(self):
        r = proposal(context())
        r.record(OTHER, result(state((7, 0))), "continue")
        self.assertEqual(r.finish(DOMAIN)["status"], "continue")
        r.record(THIRD, result(state((0, 1))), "continue")
        closed = r.finish(DOMAIN)
        self.assertFalse(closed["missing_members"])
        self.assertEqual(closed["status"], "exhausted")

    def test_success_or_unknown_never_exhausted(self):
        for reply, verdict in ((state((7, 1)), "covered"), (state(level=1), "boundary"),
                               (state(reset=True), "boundary"), (state(status="GAME_OVER"), "boundary")):
            c = context()
            r = proposal(c)
            self.assertEqual(run.disposition(c, OTHER, reply, "ok"), verdict)
            r.record(OTHER, result(reply), verdict)
            self.assertEqual(r.finish({OPPONENT, OTHER})["status"], verdict)
            self.assertRaises(ValueError, r.record, THIRD, result(state()), "continue")
        r = proposal(context())
        r.record(OTHER, dict(status="sdk_error", at=1, receipt=None, wall_ns=1, cpu_ns=1), "unverified")
        self.assertEqual(r.finish({OPPONENT, OTHER})["status"], "unverified")

    def test_repeated_command_rejected(self):
        r = proposal(context())
        self.assertRaises(ValueError, r.record, OPPONENT, result(state()), "continue")
        self.assertRaises(ValueError, r.record, OTHER, dict(result(state()), at=0), "continue")

    def test_no_extra_work_at_integer_cutoff(self):
        self.assertEqual(run.slots(2, 8, 8), 1)
        self.assertEqual(run.slots(2, 7, 8), 0)
        self.assertEqual(run.slots(8, 9, 8), 0)
        self.assertEqual(run.slots(7, 10, 8), 1)

    def test_timing_gaps_keep_original_order(self):
        indexes = [0, 1, 1, 1, 3, 4, 0, None]
        encoded = audit.rolling_order(indexes)
        self.assertEqual([i for i, n in encoded for _ in range(n)], indexes)

    def test_irredundant_joint_obstruction(self):
        roles = [{0, 1}, {1, 2}, {0, 2}, {0, 1}, {0, 1, 2}]
        _, result = audit.common.terms(3, roles)
        self.assertEqual(result["sizes"], [2, 1, 0])
        self.assertEqual(result["tests"], [0, 1, 2])
        _, shorter = audit.common.terms(3, [*roles, set()])
        self.assertEqual(shorter["tests"], [5])
        _, live = audit.common.terms(3, [{0, 1, 2}, {0, 2}, {0, 2}])
        self.assertEqual(live["surviving"], [0, 2])

    def test_registration_does_not_advance_a_partial_menu(self):
        for kind in ("blocked", "measured", "unknown"):
            p = dict(status="fixed", panels=dict(observed=dict(verdict=kind, counts=dict(missing=0, boundaries=0))))
            self.assertEqual(registration.unresolved(p), kind == "unknown")
            p["panels"]["observed"]["counts"]["boundaries"] = 1
            self.assertFalse(registration.unresolved(p))
        self.assertFalse(registration.unresolved(dict(status="original_boundary")))

    @unittest.skipUnless(os.getenv("V21_HISTORY_GAP") and os.getenv("V21_HISTORY_ROOTS"), "requires GAP and CAP")
    def test_native_folds_only_reduce_one_command_at_a_time(self):
        evidence = audit.Native()
        a = proposal(context(), evidence)
        a.record(OTHER, result(state((7, 0))), "continue")
        a.record(THIRD, result(state((0, 1))), "continue")
        b = proposal(context(), evidence)
        b.record(OTHER, result(state((7, 1))), "covered")
        rows = [a.finish(DOMAIN), b.finish(DOMAIN)]
        with tempfile.TemporaryDirectory() as root:
            summary = evidence.proof(Path(root)/"proof.json", os.environ["V21_HISTORY_GAP"],
                                     os.environ["V21_HISTORY_ROOTS"], rows)
        self.assertEqual((summary["labels"], summary["controls"]), (10, 5))
        self.assertEqual([r["status"] for r in rows], ["exhausted", "covered"])
