"""Cross-check Julia's frozen scope counters and independent supervisor routing."""
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.v21_reuse_analysis import audit_reuse, check_group
from tddesc_tools.review_service import ReviewService
from tddesc_tools.reuse_analysis import CompressionReview, analyze_reuse, inspect_reuse


def example():
    return dict(scopes=2, requests=10, first=3, same=6, eligible=5, reused=3, compared=1, declined=1,
                unlicensed=1, unbound=1, invalidations=1, executions=7,
                largest=dict(scope=1, source=2, last_use=5, uses=4))


class ReuseTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        (self.path / "learning").mkdir()
        self.trace = self.path / "learning" / "execution.jsonl"

    def test_compression_summary_preserves_local_witness_and_actionable_counts(self):
        review = CompressionReview()
        self.assertEqual(review.report()["finding"], "unmeasured")
        controlled = dict(example(), declined=0, compared=2)
        review.include(dict(reuse=dict(numeric_term=controlled), sequence=6))
        partial = review.report()
        self.assertEqual(partial["finding"], "unresolved_binding")
        self.assertFalse(partial["targets"])
        review.include(dict(reuse=dict(numeric_term=example(), method_cover=example()), sequence=7))
        report = review.report()
        self.assertEqual(report["targets"], ["method_cover", "numeric_term"])
        self.assertEqual(report["unresolved"], report["targets"])
        local = report["by_operation"]["numeric_term"]
        self.assertEqual((local["scopes"], local["requests"], local["first"], local["avoidable"]), (4,20,6,1))
        self.assertEqual((local["largest"]["close"], local["largest"]["uses"]), (6,4))
        self.assertEqual((local["controls"], local["protected"], local["unknown"]), (3,2,2))
        self.assertEqual(partial["by_operation"]["numeric_term"]["requests"], 10)
        self.assertIsNone(report["saved_ns"])

    def test_conservation_and_unknowns(self):
        group = example()
        expected = dict(avoidable=1, executed=7, saved_calls=3, controls=1, protected=1, unknown=1,
                        gap="eligible_repeated_execution", saved_ns=None)
        self.assertEqual(analyze_reuse(group), expected)
        self.assertEqual(check_group(group)[1], expected)
        for changes in (dict(requests=11), dict(first=True), dict(unlicensed=-1), dict(compared=0),
                        dict(scopes=1), dict(largest=None), dict(largest=dict(group["largest"], source=4)),
                        dict(largest=dict(group["largest"], scope=3)), dict(reused=4), dict(executions=6)):
            for fn in (analyze_reuse, check_group):
                with self.assertRaises(ValueError, msg=str(changes)):
                    fn(dict(group, **changes))
        control = dict(group, compared=2, declined=0)
        self.assertEqual(analyze_reuse(control)["gap"], "unresolved_binding")
        self.assertEqual(analyze_reuse(dict(control, unbound=0, first=4))["gap"], "no_witness_in_scope")

    def test_supervisor_rebinds_completed_stage_and_rejects_counter_drift(self):
        base = dict(generation="j", command="c1", before="e", reuse_version=1, calls=[], reuse={}, counters={})
        a = dict(base, sequence=1, stage="startup", monotonic_ns=0, previous_ns=None)
        b = dict(base, sequence=2, stage="ranking", monotonic_ns=5, previous_ns=5)
        c = dict(base, sequence=3, command="c2", before="e2", stage="closed", monotonic_ns=21, previous_ns=16,
                 counters=dict(numeric_read_requests=10), reuse=dict(numeric_term=example()))
        self.trace.write_text("".join(json.dumps(i)+"\n" for i in (a,b,c)))
        log = self.review()
        self.assertEqual((log[1]["command"], log[1]["stage"], log[1]["sequence"]), ("c1", "ranking", 2))
        self.assertEqual(audit_reuse(self.path, log, True)["by_operation"]["numeric_term"]["reused"], 3)
        with self.assertRaisesRegex(ValueError, "Missing reuse review"):
            audit_reuse(self.path, log[:1], True)
        with self.assertRaisesRegex(ValueError, "Spurious"):
            audit_reuse(self.path, log+log[1:], True)
        log[1]["diagnosis"]["saved_ns"] = 16
        with self.assertRaisesRegex(ValueError, "Changed"):
            audit_reuse(self.path, log, True)
        with self.assertRaisesRegex(ValueError, "Unversioned"):
            audit_reuse(self.path, log, False)
        with self.assertRaisesRegex(ValueError, "producer costs"):
            inspect_reuse(b, dict(c, counters=dict(numeric_read_requests=7)))
        self.assertIsNone(audit_reuse(self.path, [dict(kind="start")], False))

    def test_goal_uses_bind_the_same_preconditions_and_preserve_declined_calls(self):
        body = dict(scopes=2, requests=6, first=2, same=4, eligible=4, reused=2, compared=1, declined=1,
                    unlicensed=0, unbound=0, invalidations=0, executions=4,
                    largest=dict(scope=1, source=1, last_use=3, uses=3))
        base = dict(generation="j", command="c1", before="e", reuse_version=1, calls=[], reuse={}, counters={})
        start = dict(base, sequence=1, stage="startup", monotonic_ns=0, previous_ns=None)
        before = dict(base, sequence=2, stage="programs", monotonic_ns=1, previous_ns=1)
        after = dict(base, sequence=3, stage="closed", monotonic_ns=12, previous_ns=11,
                     reuse=dict(goal_producer=body), counters=dict(goal_producer_applications=6,
                                                                   goal_producer_evaluations=4))
        self.trace.write_text("".join(json.dumps(i)+"\n" for i in (start, before, after)))
        ledger = self.review()
        self.assertEqual(ledger[1]["diagnosis"]["avoidable"], 1)
        self.assertEqual(audit_reuse(self.path, ledger, True)["by_operation"]["goal_producer"]["executions"], 4)
        after["counters"]["goal_producer_evaluations"] = 3
        self.trace.write_text("".join(json.dumps(i)+"\n" for i in (start, before, after)))
        with self.assertRaisesRegex(ValueError, "goal producer"):
            inspect_reuse(before, after)
        with self.assertRaisesRegex(ValueError, "goal producer"):
            audit_reuse(self.path, ledger, True)

    def test_component_work_follows_the_original_program_frame(self):
        entry = dict(scopes=2, requests=31, first=2, same=29, eligible=29, reused=29, compared=0, declined=0,
                     unlicensed=0, unbound=0, invalidations=0, executions=2,
                     largest=dict(scope=1, source=1, last_use=23, uses=23))
        base = dict(generation="j", command="c1", before="e", reuse_version=1, calls=[], reuse={}, counters={})
        a = dict(base, sequence=1, stage="startup", monotonic_ns=0, previous_ns=None)
        b = dict(base, sequence=2, stage="programs", monotonic_ns=5, previous_ns=5)
        c = dict(base, sequence=3, stage="closed", monotonic_ns=21, previous_ns=16,
                 reuse=dict(guard_components=entry))
        self.trace.write_text("".join(json.dumps(i)+"\n" for i in (a,b,c)))
        log = self.review()
        self.assertEqual(log[1]["body"], "owner_and_groups_within_one_ranked_frame")
        self.assertEqual(audit_reuse(self.path, log, True)["by_operation"]["guard_components"]["executions"], 2)
        changed = dict(entry, scopes=1, largest=dict(scope=1, source=1, last_use=23, uses=23))
        altered = dict(c, reuse=dict(guard_components=changed))
        self.trace.write_text("".join(json.dumps(i)+"\n" for i in (a,b,altered)))
        with self.assertRaisesRegex(ValueError, "candidate frame"):
            audit_reuse(self.path, log, True)
        self.trace.write_text("".join(json.dumps(i)+"\n" for i in (a,b,c)))
        log[1]["stage"] = "closed"
        with self.assertRaisesRegex(ValueError, "Changed"):
            audit_reuse(self.path, log, True)

    def test_identity_comparisons_are_charged_and_bound_to_programs(self):
        group = dict(example(), first=5, unlicensed=0, unbound=0, same=5)
        base = dict(generation="j", command="c1", before="e", reuse_version=1, calls=[], reuse={}, counters={})
        a = dict(base, sequence=1, stage="startup", monotonic_ns=0, previous_ns=None)
        b = dict(base, sequence=2, stage="programs", monotonic_ns=5, previous_ns=5)
        c = dict(base, sequence=3, stage="arbitration", monotonic_ns=21, previous_ns=16,
                 reuse=dict(mechanism_identity=group))
        self.trace.write_text("".join(json.dumps(i)+"\n" for i in (a,b,c)))
        log = self.review()
        self.assertEqual(log[1]["diagnosis"]["avoidable"], 1)
        counts = audit_reuse(self.path, log, True)["by_operation"]["mechanism_identity"]
        self.assertEqual((counts["executions"], counts["compared"], counts["reused"]), (7,1,3))
        b["stage"] = log[1]["stage"] = "ranking"
        self.trace.write_text("".join(json.dumps(i)+"\n" for i in (a,b,c)))
        with self.assertRaisesRegex(ValueError, "frozen program"):
            audit_reuse(self.path, log, True)

    def review(self):
        stream = StringIO()
        service = ReviewService(self.path, dict(max_workers=1), stream, None)
        service.log("start", reuse_version=1)
        service.phases.refresh()
        service.phases.refresh()
        return list(map(json.loads, stream.getvalue().splitlines()))

    def test_producers_from_native_julia(self):
        case = os.environ.get("TDDE_REUSE_CASES")
        if not case:
            self.skipTest("Set TDDE_REUSE_CASES to the optional Julia interval trace")
        self.trace.write_bytes(Path(case).read_bytes())
        log = self.review()
        flags = json.loads(self.trace.read_bytes().splitlines()[0])
        result = audit_reuse(self.path, log, True, node_witness="reuse_nodes_version" in flags)
        if "reuse_nodes_version" in flags:
            self.assertEqual(result["consumer_graphs"]["numeric_term"]["physical"], 3)
        ops = result["by_operation"]
        if "guard_components" in ops:
            self.assertEqual(result["reviews"], 4)
            self.assertEqual(ops["guard_components"]["first"], 1)
        else:
            self.assertEqual(result["reviews"], 3)
        self.assertEqual((ops["program_root"]["reused"], ops["numeric_term"]["reused"]), (1, 4))
        self.assertGreater(ops["method_cover"]["reused"], 0)
        self.assertTrue(all(r["diagnosis"]["saved_ns"] is None for r in log[1:]))
