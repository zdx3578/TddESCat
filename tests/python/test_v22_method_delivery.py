"""A frozen calculation is a candidate, not automatic independent support."""
from collections import Counter
from gzip import decompress
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.v22_meta_sources import Positions
from tests.bench.v21_unseen_protocol import RESET
from tests.bench.v22_method_delivery import compare_journals, outcomes
from tests.bench.v22_method_restore import replay, verify
from tests.bench.v22_method_transfer import Bank, Frozen, TRAIN, contrast, propose, token
from tests.python.test_v22_meta_history import PATH, runner, step
from tests.python.test_v22_meta_kernel import factor


class EvidenceTests(unittest.TestCase):
    def test_local_authority_cannot_be_attributed_to_a_template(self):
        overlap = contrast(b"x", b"x", b"a", b"x")
        self.assertEqual((overlap["gained"], overlap["gained_vs_local"]), (1, 0))
        lost = contrast(b"b", b"x", b"b", b"x")
        self.assertEqual((lost["lost"], lost["lost_vs_local"]), (0, 1))
        self.assertEqual(contrast(b"b", b"b", b"b", b"x")["gained_vs_local"], 1)

    def test_restart_after_withdrawal_checks_the_next_seal_and_every_later_one(self):
        gate = SimpleNamespace(factor=factor)
        tape = [dict(kind="reset", aligned=False, event=0, frames=[[[0, 0]]])]
        for i, (action, target) in enumerate(PATH, 1):
            tape.extend([dict(kind="issue", step=i, prior=i-1, command=(action, -1, -1)),
                         dict(kind="receipt", step=i, aligned=True, event=i, frames=[[target]], transcript=str(i))])

        def source():
            return BytesIO(b"".join(json.dumps(r).encode() + b"\n" for r in tape))

        report = verify(source, gate, 5, remove=1)
        self.assertEqual(report["first"]["command"], (2, -1, -1))
        self.assertEqual(report["summary"]["counts"]["commands"], len(PATH))
        with self.assertRaises(ValueError):
            replay(source(), gate, True, 5, expected=report["prefix"])
        tape[2]["frames"] = [[[0, 1]]]
        with self.assertRaises(ValueError):
            replay(source(), gate, True, 5, expected=report["prefix"], remove=1)

    def test_all_votes_are_rebalanced_against_the_issued_base(self):
        answers = {"active": b"a", "corrected": b"b", "hold": b"c"}
        rows = dict(outcomes(answers, b"c", b"b", {"hold": True}))
        self.assertEqual(rows["corrected"]["gained"], 1)
        self.assertEqual(rows["hold"]["fallback"], 1)
        self.assertEqual(rows["hold"]["lost"], 0)
        changed = dict(outcomes(answers, b"c", b"a", {"hold": True}))
        self.assertEqual(changed["hold"]["lost_to_fallback"], 1)
        self.assertEqual(changed["corrected"]["lost"], 1)

    def test_journal_comparison_can_only_ignore_physical_proofs(self):
        with TemporaryDirectory() as folder:
            a, b = Path(folder)/"a", Path(folder)/"b"
            original = {"kind": "receipt", "record": {"sources": {"generated": "v1", "proofs": [1]}}}
            a.write_text(json.dumps(original))
            original["record"]["sources"]["projection"] = {"cuts": [3]}
            b.write_text(json.dumps(original))
            self.assertEqual(compare_journals(a, b, True)["counts"]["physical_proof_differences"], 1)
            with self.assertRaises(ValueError):
                compare_journals(a, b, False)
            original["record"]["sources"]["generated"] = "other"
            b.write_text(json.dumps(original))
            with self.assertRaises(ValueError):
                compare_journals(a, b, True)

    def test_freeze_replay_and_remove_support(self):
        teacher = runner()
        teacher.start((1, 2), bytes([1, 2]))
        step(teacher, (1, [2, 1]))
        step(teacher, (1, [1, 2]))
        book = Bank()
        book.collect(TRAIN[0], "teacher", "demo", token(RESET, bytes([1, 2])),
                     teacher.history, teacher.reader)
        target = BytesIO()
        with self.assertRaises(ValueError):
            book.seal(target, "index", set(), [])
        book.seal(target, "index", set(), [{"batch": t} for t in TRAIN for _ in range(25)])
        frozen = json.loads(decompress(target.getvalue()))
        parent = Frozen(frozen, "index")
        self.assertEqual(parent.counts["supported"], 1)
        m = runner()
        m.start((1, 2), bytes([3, 5]))
        ticket = m.kernel.ask((1, -1, -1))
        plan = m.history.issue(ticket)
        fresh = Positions(m.kernel.grid)
        fresh.open(ticket)
        values, traces, _ = parent.proposals(plan, fresh, {0})
        self.assertEqual(propose(values, traces, {0}, ticket), (bytes([5, 3]), None, False))
        self.assertEqual(propose(values, traces, set(), ticket), (None, None, False))
        self.assertEqual(parent.proposals(plan, fresh, set()), ({}, {}, Counter()))
        self.assertEqual(m.history.meter, Counter())
        with self.assertRaises(ValueError):
            Frozen(frozen, "other")
        key = next(iter(frozen["definitions"]))
        frozen["definitions"][key][0] = []
        with self.assertRaises(ValueError):
            Frozen(frozen, "index")

    def test_conflicting_outputs_abstain(self):
        m = runner()
        ticket = m.kernel.ask((1, -1, -1))
        self.assertEqual(propose({b"xy": {1}, b"zy": {2}}, {}, {1, 2}, ticket), (None, None, True))
        self.assertEqual(propose({b"xy": {1}, b"zy": {2}}, {}, {2}, ticket), (b"zy", None, False))
