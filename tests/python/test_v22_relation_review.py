"""Keep post-settlement effects separate from live requests and action credit."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v22_health_catalog import CONFIG, bind, coverage, live_rates, reviewed_rates
from scripts.v22_health_watch import describe, reviewed_snapshot, snapshots
from scripts.v22_live_health import VERSION
from scripts.v22_relation_review import (RelationReview, order_observations, order_windows, relation_batch)
from tests.python import test_v21_open_programs as role_examples
from tests.python import test_v22_origin_routes as source_examples
from tests.python.test_v21_order_replay import frontier_case


class SettlementTests(unittest.TestCase):
    def example(self, **changes):
        work = role_examples.HandoffMonitor()
        work.setUp()
        self.addCleanup(work.doCleanups)
        _, _, event = work.entry(1)
        work.write("learning/session.json", dict(role_resolution_version=1, open_program_version=1,
                                                 unclaimed_version=2, confirmation_source_version=2,
                                                 action_object_stability_version=1,
                                                 source_capability_version=1, origin_derivations_version=1))
        def load(path):
            return json.loads((work.root/path).read_bytes())
        reviewer = RelationReview(work.root, 5)
        reset = load("events/e-c0.json")
        prior = load("blobs/"+reset["response_blob"])
        reviewer.check(reset, None, None, None, prior, None)
        source = source_examples.OriginRouteTests()
        source.previous = reset["event_id"]
        _, decision, check = source.receipt(event["event_id"], slower=True)
        check.update(load("checks/c1.json"), action=event["action"])
        decision.update(action=event["action"], command_id=event["command_ref"])
        event["dispatch"] = dict(decision_sha256="frozen")
        actual = dict(event=event["event_id"], segment=1, step=1, action=[1, -1, -1], before="e-c0",
                      decision="frozen", command="c1", boundary="continuous")
        actual.update(changes)
        reviewer.check(event, decision, check, prior, load("blobs/"+event["response_blob"]), actual)
        summary = dict(game="test", actions=1, last_prefix="bound")
        health = dict(actions=1, **reviewer.finish(summary))
        return dict(game="test", receipts=summary, health=health)

    def test_one_receipt_and_one_clock_sample_despite_several_consumers(self):
        row = self.example()
        self.assertEqual(row, json.loads(json.dumps(row)))
        report = relation_batch([row])["relations"]
        self.assertEqual(report["rates"]["role_available"], dict(hits=1, trials=1, rate=1.0))
        self.assertEqual(report["rates"]["source_not_slower"], dict(hits=0, trials=1, rate=0.0))
        self.assertIsNone(report["rates"]["order_separation"]["rate"])
        self.assertIsNone(report["control_gain"])
        self.assertIsNone(report["prediction_gain"])
        empty = coverage(live_rates(Counter()), {}, expanded=True)
        self.assertFalse(empty["tasks"]["36"]["reconciled"])
        actual = coverage(live_rates(Counter()), {}, expanded=True, reviewed=report["rates"])
        self.assertEqual(actual["tasks"]["36"]["state"], "reviewed")
        self.assertFalse(actual["tasks"]["36"]["measured"])
        self.assertNotIn("33", actual["groups"]["reviewed"])

    def test_reject_foreign_action_segment_or_payment(self):
        for field, value in dict(event="later", segment=0, step=2, before="other", command="c2",
                                 action=[6, 1, 1], decision="future").items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.example(**{field: value})
        row = self.example()
        for field in ("command", "segment", "receipt", "step", "event", "before"):
            wrong = deepcopy(row)
            wrong["health"]["relations"]["origins"]["steps"][0][field] = "foreign"
            self.assertRaises(ValueError, relation_batch, [wrong])
        bad = deepcopy(row)
        bad["health"]["relations"]["counts"]["source_timed"] += 1
        self.assertRaises(ValueError, relation_batch, [bad])
        bad = deepcopy(row)
        bad["health"]["relations"]["control_gain"] = 1
        self.assertRaises(ValueError, relation_batch, [bad])
        self.assertRaises(ValueError, relation_batch, [row, dict(health={})])

    def test_preserve_unknowns_and_refuse_missing_measurements(self):
        config = json.loads((CONFIG/"v22_health_metrics.json").read_bytes())
        plan = json.loads((CONFIG/"v22_workplan.json").read_bytes())
        config["reviewed"]["33"].pop()
        self.assertRaises(ValueError, bind, plan, config)
        self.assertRaises(ValueError, reviewed_rates, Counter(source_not_slower=1))
        self.assertTrue(all(value["rate"] is None for value in reviewed_rates({}).values()))

    def test_watch_joins_only_one_completed_attempt(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        game = "test"
        output = root/"checks"/game/"health.json"
        output.parent.mkdir(parents=True)
        sample = self.example()
        scores = live_rates(Counter())
        caps = coverage(scores, {})
        report = dict(sample["health"], game=game, version=VERSION, totals={}, chain="original",
                      requests={}, capabilities=caps, rates=scores)
        output.write_text(json.dumps(report))
        attempt = root/"captures"/game/game
        current = attempt/"grade"/"step-health/latest.json"
        current.parent.mkdir(parents=True)
        observed = dict(game=game, version=VERSION, totals={}, chain="original", requests={},
                        capabilities=caps, rates=scores, steps=1, status="observed_tail")
        current.write_text(json.dumps(observed))
        self.assertEqual(set(snapshots(root)), {current, output})
        self.assertIn("待实收后复算", describe(observed, "36"))
        replay = reviewed_snapshot(output, report)
        self.assertIn("role_available 1/1", describe(replay, "36"))
        self.assertIn("order_separation 未知", describe(replay, "33"))
        self.assertRaises(ValueError, reviewed_snapshot, output, dict(report, chain="foreign"))
        duplicate = attempt/"transport-retry"/"grade"/"step-health/latest.json"
        duplicate.parent.mkdir(parents=True)
        duplicate.write_text(current.read_text())
        self.assertRaises(ValueError, reviewed_snapshot, output, report)
        current.write_text(json.dumps(dict(observed, status="observing")))
        self.assertEqual(reviewed_snapshot(output, report), replay)
        from scripts.v22_collection_io import save_health, save_large
        seal = dict(scope="bounded_diagnostics", budget=50, games=[game], window_storage="json-gzip-v2",
                    step_health_version=VERSION, effect_review_version=1, health_reference_version=1)
        save_large(root/"captures/collection-start.json", seal)
        receipts = dict(game=game, actions=1, last_prefix="a"*64)
        report.update(chain="b"*64, evidence=receipts)
        duplicate.write_text(json.dumps(dict(observed, chain=report["chain"])))
        status = dict(game=game, receipts=receipts)
        status["health_reference"] = save_health(output, dict(status, health=report), seal)
        save_large(output.with_name("status.json"), status)
        # A valid binding cannot give this deliberately partial monitor
        # the missing independent checks. Corruption must fail even earlier.
        with self.assertRaisesRegex(ValueError, "partial independent effects"):
            reviewed_snapshot(output, report)
        output.write_bytes(output.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError, "replaced game report"):
            reviewed_snapshot(output, report)

    def test_replayed_recalls_check_cutoff_content_and_omission(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        folder = root/"learning"/"operations"
        folder.mkdir(parents=True)
        info, sequence = frontier_case()
        raw = json.dumps(dict(family="orders", operation="recall", cutoff="rival", body=info)).encode()
        name = folder/(sha256(raw).hexdigest()+".json")
        name.write_bytes(raw)
        (folder/"m-sampled.json").write_text(json.dumps(dict(family="orders", operation="recall",
                                                               cutoff="rival", status="sample_limit")))
        segments = dict(rival=(1, 6))
        report = order_observations(root, sequence, segments, 5)
        self.assertEqual(report["omitted_markers"], {"sample_limit": 1})
        self.assertEqual(report["counts"]["compared"], 1)
        self.assertEqual(report["counts"]["verified"], 1)
        self.assertIsNone(report["control_gain"])
        first = report["rows"][0]["recalls"][0]
        calls = dict(rival=[first, first], later=[dict(first, cutoff="later")])
        other = order_windows(calls, {}, dict(sequence, later=9), dict(segments, later=(2, 7)), 5)
        self.assertEqual(other["counts"]["compared"], 2)
        self.assertEqual([next(iter(row["histories"].values()))["trials"] for row in other["rows"]], [1, 1])
        self.assertRaises(ValueError, order_observations, root, {}, segments, 5)
        name.write_bytes(raw+b" ")
        self.assertRaises(ValueError, order_observations, root, sequence, segments, 5)
        name.unlink()
        name.symlink_to(folder/"m-sampled.json")
        self.assertRaises(OSError, order_observations, root, sequence, segments, 5)
