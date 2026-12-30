"""Bind each new diagnostic consumer to both live delivery and an independent replay."""
from copy import deepcopy
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from scripts import v19_reflection_audit as reflection, v21_review_delivery as reports
from scripts.v21_review_delivery import audit_delivery, published_delivery
from tddesc_tools.deep_review import inspect
from tddesc_tools.review_service import ReviewService
from tests.python import test_v21_review_delivery as delivery
from tests.python.test_v19_checkpoint_pressure import graph


class ReviewConsumers(TestCase):
    def setUp(self):
        self.buffer = StringIO()
        self.review = ReviewService(Path("."), dict(max_workers=2, max_gap_seconds=8, review_seconds=30),
                                    self.buffer, None)
        self.review.log("start", review_delivery_version=1, review_followups_version=1)

    start = delivery.ReviewDelivery.start
    finish = delivery.ReviewDelivery.finish
    close = delivery.ReviewDelivery.close

    def send(self, task, result):
        key = task["kind"]+"/"+task["event"]
        self.review.submit(key, task)
        self.finish(self.start(key), result)

    def audit(self, rows):
        return audit_delivery(rows, True, followups=True, public=self.review.public)

    def owner(self, repeated):
        manifest, rows = graph()
        if repeated:
            rows[0][3].append(["ref", 8])
            manifest["changes"]["reachable"] += 1
        blobs = dict(types="[]", page=json.dumps(rows), m=json.dumps(manifest))
        self.enterContext(patch("scripts.v14_public_prefix.public_blob", side_effect=lambda public, key: blobs[key]))
        task = dict(kind="owners", event="e-a", manifest="m", followups=1)
        result = inspect(self.review.public, task)
        legacy = inspect(self.review.public, {k: v for k, v in task.items() if k != "followups"})
        self.assertEqual(legacy, {k: v for k, v in result.items() if k != "followup"})
        self.send(task, result)
        return self.close()

    def test_actual_owner_edge_and_no_missing_read(self):
        rows = self.owner(False)
        summary = self.audit(rows)
        self.assertEqual(summary["consumer_reads"][0]["evidence"]["proof"],
                         dict(owner_kind="array", target_kind="answer_map", instances=4))
        for names in (("owner_followup", "review_read"), ("review_read",), ("owner_followup",)):
            with self.assertRaises(ValueError):
                self.audit([row for row in rows if row["kind"] not in names])
        with self.assertRaises(ValueError):
            audit_delivery(rows, True)
        for attrs in [dict(operation="factor_repeated_answers"), dict(target=8), dict(manifest="other"),
                      dict(owners=[True])]:
            changed = deepcopy(rows)
            next(r for r in changed if r["kind"] == "owner_followup")["evidence"].update(attrs)
            with self.assertRaises(ValueError):
                self.audit(changed)

    def test_window_outcomes_preserve_the_independent_owner_consumer(self):
        rows = self.owner(True)
        rows[0].update(review_outcomes_version=1)
        value = audit_delivery(rows, True, followups=True, outcomes=True, public=self.review.public)
        self.assertEqual(value["followups"], [])
        self.assertEqual(value["consumer_reads"][0]["reader"], "owner_followup")
        self.assertEqual(value["consumer_reads"][0]["evidence"]["owners"], [3, 4])
        self.assertEqual(value["readers"], {"owner_followup": 1})
        rows = [r for r in rows if r["kind"] not in ("owner_followup", "review_read")]
        with self.assertRaises(ValueError):
            audit_delivery(rows, True, followups=True, outcomes=True, public=self.review.public)

    def test_original_and_new_combined_producers_have_one_unambiguous_format(self):
        rows = self.pair(True)
        rows[0].update(review_outcomes_version=1)
        computed = audit_delivery(rows, True, outcomes=True, followups=True, public=self.review.public)
        self.assertEqual(computed["consumer_reads"][0]["inputs"], [2, 1])
        self.assertEqual(computed["first_reads"], 2)
        legacy = "d1d9957ca2f364f93cb8be3c58db905b927479be"
        old = reflection.delivery_format(legacy, computed)
        self.assertNotIn("consumer_reads", old)
        self.assertNotIn("consumer_reads_version", old)
        writer = Path(reports.__file__).read_bytes()
        new = published_delivery(computed, writer)
        self.assertEqual(new["consumer_reads_version"], 1)
        self.assertEqual(new["consumer_reads"], computed["consumer_reads"])
        self.assertEqual({k: new[k] for k in old}, old)
        self.assertRaises(ValueError, published_delivery, old, writer)
        self.assertRaises(ValueError, published_delivery, computed, b"unversioned")

    def test_reopen_legacy_without_backfill_and_reject_downgrade_or_forged_first_read(self):
        rows = self.pair()
        self.enterContext(patch.object(reflection, "physical_readers", return_value=True))
        rows[0].update(review_outcomes_version=1, implementation="c"*40, checker="checker",
                       config="cfg", build="source")
        origin = dict(launch_identity="verified", state="FINISHED",
                      implementation_commit="c"*40, config_sha256="cfg", solver_source_sha256="source",
                      introspection_log="ledger")
        self.enterContext(patch.object(reflection, "original_run_status", return_value=origin))
        self.enterContext(patch.object(reflection, "ledger", return_value=(rows, "seal")))
        events = [dict(event="reset", action=[0, -1, -1]), dict(event="after", action=[2, -1, -1])]
        actual = audit_delivery(rows, True, outcomes=True, followups=True, public=self.review.public)
        legacy = reflection.delivery_format("d1d9957ca2f364f93cb8be3c58db905b927479be", actual)
        new = published_delivery(actual, Path(reports.__file__).read_bytes())
        audit = dict(implementation="c"*40, source_sha256="source", checker="checker", config="cfg",
                     ledger_sha256="seal", ordinary=1, resets=1)
        for expected in (legacy, new):
            with patch.object(reflection, "delivery_format", return_value=expected.copy()):
                for original in (legacy, new):
                    submitted = dict(audit, review_delivery=dict(original, unread_reset_dispatches=[]))
                    if original is not expected:
                        self.assertRaises(ValueError, reflection.reopen_consumers, self.review.public, submitted, events)
                        continue
                    saved = deepcopy(submitted)
                    reopened = reflection.reopen_consumers(self.review.public, submitted, events)
                    self.assertIs(reopened["published"], expected is new)
                    self.assertEqual(reopened["reads"][0]["reader"], "reset_boundary")
                    self.assertEqual(saved, submitted)
                    submitted["review_delivery"]["first_reads"] += 1
                    self.assertRaises(ValueError, reflection.reopen_consumers, self.review.public, submitted, events)

    def test_pre_consumer_worker_retains_unread_reset_and_no_physical_column(self):
        older = "7f4304fcf2ca8d086c218b899600d016155d06ae"
        original = "8cc4a44bb25c5615eb8e249f7117aef1907999d8212f0af4c87b991932ac7dc4"
        newer = "6863a8f51db69f175b6e9803cd818c16ac7cc235"
        worker = "afc1373f71cd449a4dc33f79f21ed5331ef856f1045cd81f2a9e5d80efcc501a"
        self.assertTrue(reflection.physical_readers(newer, worker))
        self.assertFalse(reflection.physical_readers(older, original))
        self.assertRaises(ValueError, reflection.physical_readers, newer, original)
        self.assertRaises(ValueError, reflection.physical_readers, older, worker)
        rows = [r for r in self.pair() if r["kind"] not in ("reset_boundary", "review_read")]
        rows[0].pop("review_followups_version")
        rows[0].update(review_outcomes_version=1, implementation=older, checker=original, config="cfg", build="src")
        origin = dict(launch_identity="verified", state="FINISHED",
                      implementation_commit=older, config_sha256="cfg", solver_source_sha256="src",
                      introspection_log="ledger")
        self.enterContext(patch.object(reflection, "original_run_status", return_value=origin))
        self.enterContext(patch.object(reflection, "ledger", return_value=(rows, "seal")))
        events = [dict(event="reset", action=[0, -1, -1]), dict(event="after", action=[2, -1, -1])]
        actual = audit_delivery(rows, True, outcomes=True)
        submitted = dict(implementation=older, source_sha256="src", checker=original, config="cfg", ledger_sha256="seal",
                         ordinary=1, resets=1, review_delivery=dict(actual, unread_reset_dispatches=[1]))
        replay = reflection.reopen_consumers(self.review.public, submitted, events)
        self.assertFalse(replay["supported"])
        self.assertFalse(replay["published"])
        self.assertIsNone(replay["reads"])
        self.assertEqual(actual["currently_unread"], [1, 2])
        forged = dict(submitted, review_delivery=dict(submitted["review_delivery"], consumer_reads=[]))
        self.assertRaises(ValueError, reflection.reopen_consumers, self.review.public, forged, events)
        origin["launch_identity"] = "unsealed_origin"
        self.assertRaises(ValueError, reflection.reopen_consumers, self.review.public, submitted, events)
        origin["launch_identity"] = "verified"
        rows[0]["review_followups_version"] = 1
        self.assertRaises(ValueError, reflection.reopen_consumers, self.review.public, submitted, events)

    def test_shared_tuple_requires_two_distinct_mutable_maps(self):
        rows = self.owner(True)
        proof = self.audit(rows)["consumer_reads"][0]["evidence"]
        self.assertEqual(proof["proof"], dict(shared_reads=1, distinct_maps=2, ordered_slots=1))
        self.assertEqual(proof["owners"], [3, 4])
        for owners in ([3, 3], [1, 4]):
            changed = deepcopy(rows)
            next(r for r in changed if r["kind"] == "checked")["result"]["followup"]["owners"] = owners
            with self.assertRaises(ValueError):
                self.audit(changed)

    def pair(self, reverse=False, status="verified"):
        digest = sha256(bytes([1, 3, 2, 4])).hexdigest()
        origin = dict(sequence=1, command_ref="c1", response_blob="r1", before_ref=None, action=dict(id=0))
        after = dict(sequence=2, command_ref="c2", response_blob="r2", before_ref="reset", action=dict(id=2),
                     dispatch=dict(before_response="r1", before_frame_sha256=digest))
        events = dict(reset=(origin, None, dict(frame=[[[1, 2], [3, 4]]], available_actions=[2, 3])),
                      after=(after, None, None))
        self.enterContext(patch("tddesc_tools.deep_review._event", side_effect=lambda public, key: events[key]))
        pairs = [(dict(kind="dispatch", event="reset", previous=None),
                  dict(status=status, command="c1", response="r1", action=dict(id=0))),
                 (dict(kind="dispatch", event="after", previous="reset"),
                  dict(status="verified", command="c2", response="r2", action=dict(id=2), before="reset",
                       available=[2, 3], before_frame=digest))]
        for task, result in reversed(pairs) if reverse else pairs:
            self.send(task, result)
        return self.close()

    def test_boundary_uses_reopened_before_image_and_exact_next_action(self):
        rows = self.pair()
        self.assertEqual(self.audit(rows)["first_reads"], 2)
        for changed in (dict(before_frame="wrong"), dict(action=dict(id=3)), dict(available=[3])):
            damaged = deepcopy(rows)
            next(r for r in damaged if r.get("obligation") == "dispatch/after" and
                 r["kind"] == "checked")["result"].update(changed)
            with self.assertRaises(ValueError):
                self.audit(damaged)

    def test_next_action_checked_before_reset(self):
        rows = self.pair(reverse=True)
        self.assertEqual(self.audit(rows)["consumer_reads"][0]["inputs"], [2, 1])
        with self.assertRaises(ValueError):
            self.audit(rows[:-1] + rows[-3:])

    def test_unresolved_no_read_credit(self):
        summary = self.audit(self.pair(status="inconclusive"))
        self.assertEqual(summary["consumer_reads"], [])
        self.assertEqual(summary["currently_unread"], [1, 2])
