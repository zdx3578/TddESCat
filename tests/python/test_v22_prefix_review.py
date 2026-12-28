"""Nonterminal independent review must be bounded by an actual paid receipt."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from scripts.v22_evidence_effects import EvidenceEffects
from scripts.v22_health_watch import describe
from scripts.v22_live_health import LiveHealth, root_for
from scripts.v22_prefix_review import boundary, review_prefix
from tests.bench.v21_common_online import audit


def put(file, value):
    file.parent.mkdir(exist_ok=True, parents=True)
    file.write_text(json.dumps(value))
    return file


class PrefixReview(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.public = Path(tmp.name)/"public"
        self.monitor = root_for(self.public)
        self.journal = self.public/"learning"/"cognitive-journal"

    def receipt(self, n, paid, *, ready=True):
        cmd = f"c{n:09d}"
        ref = ("e-b-" if n < 3 else "e-a-")+cmd
        put(self.public/"events"/(ref+".json"), dict(event_id=ref, command_ref=cmd, action=dict(id=int(bool(paid)))))
        if ready:
            put(self.journal/(ref+"-settled.json"), {})
            if paid:
                put(self.public/"checks"/(cmd+".json"), {})
                put(self.monitor/f"step-{paid:06d}.json", {})
        return ref

    def test_resets_and_future_files_do_not_change_paid_boundary(self):
        self.receipt(1, 0)
        first = self.receipt(2, 1)
        self.receipt(3, 0)
        last = self.receipt(4, 2)
        (self.public/"events"/"e-a-c000000005.json").write_text("unpublished")
        self.assertEqual(boundary(self.public, 1), ((2, first), None))
        self.assertEqual(boundary(self.public, 2), ((4, last), None))

    def test_settling_tail_yields_no_credit(self):
        self.receipt(1, 0)
        self.receipt(2, 1)
        ref = self.receipt(3, 2, ready=False)
        result = review_prefix(self.public, 2)
        self.assertEqual(result["waiting"], dict(available=1, event=ref, missing=["checkpoint", "check", "reading"]))
        self.assertNotIn("health", result)
        self.assertTrue(result["partial"])
        self.assertFalse(result["formal"])
        self.assertFalse((self.monitor/"latest.json").exists())

    def test_absent_ordinary_receipt_is_unknown(self):
        self.receipt(1, 0)
        self.assertEqual(review_prefix(self.public, 1)["waiting"]["missing"], ["receipt"])

    def test_missing_interior_evidence_cannot_be_skipped(self):
        self.receipt(1, 0)
        self.receipt(2, 1, ready=False)
        self.receipt(3, 2)
        with self.assertRaisesRegex(ValueError, "interior"):
            review_prefix(self.public, 2)

    def test_lost_published_reading_and_closed_tail_fail(self):
        self.receipt(1, 0)
        self.receipt(2, 1)
        (self.monitor/"step-000001.json").unlink()
        for state in ("observing", "observed_tail", "failed"):
            put(self.monitor/"latest.json", dict(status=state, steps=1))
            with self.assertRaisesRegex(ValueError, "lost published|missing evidence"):
                review_prefix(self.public, 1)

    def test_bounded_read_never_final(self):
        with self.assertRaisesRegex(ValueError, "always partial"):
            audit(self.public, event_limit=1)
        for value in (-1, 0, True, 2.0):
            with self.assertRaisesRegex(ValueError, "always partial"):
                audit(self.public, partial=True, event_limit=value)
            with self.assertRaisesRegex(ValueError, "action count"):
                review_prefix(self.public, value)

    def test_prefix_reading_does_not_publish_or_attest_a_closed_tail(self):
        view = LiveHealth(self.public, None, "game", 5, verify=True)
        view.started = True
        stale = put(self.monitor/"latest.json", dict(status="observed_tail"))
        self.assertEqual(view.reading()["status"], "observing")
        self.assertEqual(json.loads(stale.read_text()), dict(status="observed_tail"))
        with self.assertRaisesRegex(ValueError, "stale monitor tail"):
            view.snapshot(final=True)

    def test_unchecked_consumers_remain_outstanding(self):
        view = LiveHealth(self.public, None, "game", 5, verify=True)
        report = dict(view.reading(), status="prefix_checked", effects={})
        message = describe(report, "73")
        self.assertIn("前缀已复核，整批待验收", message)
        self.assertIn("待复核", message)
        self.assertNotIn("已逐步复核", message)

    def blob(self, value):
        raw = json.dumps(value).encode()
        digest = sha256(raw).hexdigest()
        target = self.public/"blobs"/digest
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return digest

    def checkpoint(self, n, parent, rows):
        return self.blob(dict(event="a", sequence=n, parent=parent, changes=dict(phase="settled"),
                              cognitive_progress=dict(closed=rows)))

    def payment(self):
        row = dict(event="a", command="c", action=[1, -1, -1], check="check", decision="decision",
                   dispatch="dispatch", sequence=2)
        empty = self.checkpoint(2, None, [])
        proof = self.blob(dict(check="check", decision="decision", event="a", stage="event_fit",
                               necessary_complete=True, verdict="L"))
        verdict = dict(event="a", dispatch="dispatch", verdict="L", proof=proof)
        paid = self.checkpoint(3, empty, [verdict])
        marker = put(self.journal/"a-adjudication.json", dict(manifest=paid))
        put(self.public/"learning"/"cognitive-current.json", dict(manifest=paid))
        obj = SimpleNamespace(public=self.public, last_checkpoint=empty, events=[dict(action=[0]), row],
                              groups=SimpleNamespace(expected={"a": 1}))
        return obj, paid, marker, verdict

    def test_later_adjudication_cannot_retroactively_clear_open_receipt(self):
        obj, paid, _, _ = self.payment()
        self.assertEqual(EvidenceEffects.verify_payments(obj),
                         [dict(command="c", kind="settlement", stage="confirmed_unsettled")])
        self.assertNotIn("verdict", obj.events[-1])
        obj.last_checkpoint = paid
        self.assertEqual(EvidenceEffects.verify_payments(obj), [])
        self.assertEqual(obj.events[-1]["settled_at"], 3)

    def test_identical_verdict_in_another_checkpoint_is_not_a_payment(self):
        obj, paid, marker, verdict = self.payment()
        obj.last_checkpoint = paid
        put(marker, dict(manifest=self.checkpoint(4, None, [verdict])))
        with self.assertRaisesRegex(ValueError, "detached adjudication"):
            EvidenceEffects.verify_payments(obj)
