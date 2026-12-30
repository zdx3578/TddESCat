"""Only a paid missing use can ask whether the next window will cover a role."""
from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest
from scripts.v22_phase_availability import audit_availability, prepare_availability, settle_availability

A, B = [1, 1, 0], [1, 1, 1]
CMD = [1, -1, -1]


def history(*, constant=False):
    end = A if constant else B
    first = payment("e0", "e1", A, [A, [5, 5, 0], end])
    seed = Prefix([first], np.array([end], dtype=np.uint8), CMD)
    old = plan(seed, [])
    assert old["phases"][0]["phase"] == 2 and "phase_availability" not in old
    miss = payment("e1", "e2", end, [end])
    ticket, waiting = settle_availability(old, [], "e2", miss)
    assert ticket["received"] == waiting
    return Prefix([first, miss], np.array([end], dtype=np.uint8), CMD), waiting


def payment(before, event, current, frames):
    return original(dict(before_ref=before, event_id=event), CMD, np.array(current, dtype=np.uint8),
                    [np.array(f, dtype=np.uint8) for f in frames])


def plan(p, waiting, *, retired=(), phases=None):
    reads = [r.before for r in p.samples]+[p.samples[-1].event]
    ticket = dict(command=p.command, before=reads[-1], reads=reads, anchor=reads[0],
                  extent=[1, p.width], rows=[], phases=list(p.phases()) if phases is None else phases)
    draft = prepare_availability(p, ticket, waiting, retired)
    if draft is not None:
        ticket["phase_availability"] = draft
    ticket["seal"] = digest(ticket)
    return ticket


class Availability(TestCase):
    def test_a_paid_failure_revises_the_condition_without_overwriting_the_original(self):
        prefix, waiting = history()
        old = waiting[0]
        issue = plan(prefix, waiting)
        self.assertNotIn("phase_availability", plan(prefix, []))
        first = issue["phase_availability"]
        self.assertEqual(first["trials"][0]["mode"], "defer")
        self.assertEqual(first["programs"][0]["path"], [[0, 3, 1]])
        self.assertEqual(first["programs"][0]["witnesses"], [[1, 1]])
        self.assertEqual(old["sites"], [1, 2])
        self.assertEqual(old["source"], "e2")
        self.assertFalse(first["control"])
        sample = payment("e2", "e3", B, [B, B, B])
        result, next_waiting = settle_availability(issue, waiting, "e3", sample)
        self.assertEqual(len(result["retired"]), 1)
        self.assertEqual(result["uses"][0]["status"], "refuted")
        self.assertIsNone(result["uses"][0]["colours"])
        self.assertEqual(result["uses"][0]["missed"], 2)
        self.assertEqual(next_waiting[0]["parent"], old["id"])
        self.assertEqual(next_waiting[0]["failure"], result["retired"][0])
        self.assertEqual(next_waiting[0]["generation"], 2)
        p = Prefix([*prefix.samples, sample], np.array([B], dtype=np.uint8), CMD)
        restored = plan(p, next_waiting)
        second = restored["phase_availability"]
        self.assertEqual(second["trials"][0]["mode"], "read")
        self.assertIn([1, 3, 1], second["programs"][0]["path"])
        self.assertNotIn(second["programs"][0]["id"], result["retired"])
        after = payment("e3", "e4", B, [B, [5, 6, 1], B])
        checked, rest = settle_availability(restored, next_waiting, "e4", after)
        self.assertFalse(rest)
        self.assertEqual(checked["uses"][0]["colours"], [5, 6])
        self.assertEqual(checked["uses"][0]["status"], "supported")
        self.assertEqual(checked["uses"][0]["disagreed"], 1)
        self.assertEqual(checked["uses"][0]["agreed"], 1)
        self.assertEqual(old["generation"], 1)

    def test_no_current_frame_no_colour_and_no_borrowed_trial(self):
        p, waiting = history()
        original_issue = plan(p, waiting)
        for sample in (None, payment("e2", "e3", B, [B])):
            checked, rest = settle_availability(original_issue, waiting, "e3", sample)
            self.assertFalse(rest)
            use = checked["uses"][0]
            self.assertEqual(use["status"], "boundary" if sample is None else "supported")
            self.assertEqual(use["agreed"]+use["disagreed"]+use["missed"], 0)
            self.assertIsNone(use["colours"])
        self.assertNotIn("phase_availability", plan(p.with_command([2, -1, -1]), waiting))
        altered = Prefix(p.samples, np.array([[1, 9, 1]], dtype=np.uint8), CMD)
        self.assertNotIn("phase_availability", plan(altered, waiting))
        p, waiting = history(constant=True)
        uncertain = plan(p, waiting)["phase_availability"]
        self.assertEqual(uncertain["programs"][0]["status"], "inseparable")
        self.assertEqual(uncertain["trials"][0]["mode"], "unanswered")

    def test_terminal_permission_and_partial_or_duplicate_roles_cannot_take_a_colour(self):
        p, waiting = history()
        for members, expected in (([[0, 0]], "partial"), ([[0, 0], [1, 0]], "existing")):
            old = [dict(phase=2, members=members)]
            ticket = plan(p, waiting, phases=old)["phase_availability"]
            self.assertEqual(ticket["trials"][0]["mode"], expected)
            self.assertEqual(ticket["programs"], [])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            plan(p, waiting*2)
        for key in ("id", "issuer", "source", "origin"):
            retired = {waiting[0][key]}
            if key == "source":
                with self.assertRaisesRegex(ValueError, "withdrawn"):
                    plan(p, waiting, retired=retired)
            else:
                proposal = plan(p, waiting, retired=retired)["phase_availability"]
                self.assertEqual(proposal["trials"][0]["mode"], "withdrawn")
                self.assertFalse(proposal["programs"])

    def test_removing_the_ticket_or_resealing_a_different_program_fails(self):
        p, waiting = history()
        current = plan(p, waiting)
        self.assertEqual(audit_availability(p, current, waiting, (), strict=True), current["phase_availability"])
        self.assertRaises(ValueError, audit_availability, p, current, waiting, (), strict=False)
        self.assertRaises(ValueError, audit_availability, p, current, waiting, (), strict=1)
        stripped = plan(p, [])
        self.assertRaisesRegex(ValueError, "missing", audit_availability, p, stripped, waiting, (), strict=True)
        self.assertIsNone(audit_availability(p, stripped, waiting, (), strict=False))
        for field in ("witnesses", "active", "path", "key"):
            tampered = deepcopy(current)
            program = tampered["phase_availability"]["programs"][0]
            program[field].clear()
            tampered["seal"] = digest({k: v for k, v in tampered.items() if k != "seal"})
            self.assertRaisesRegex(ValueError, "changed", audit_availability, p, tampered, waiting, (), strict=True)
        self.assertRaises(ValueError, settle_availability, current, waiting, "e3",
                          payment("e0", "e3", B, [B]))
