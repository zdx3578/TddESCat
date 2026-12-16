"""Transfer has no privilege to borrow a live control or the target's fitted method."""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
import unittest

from tests.bench.v19_binding_transfer import check_replication, transfer


class BindingTransferTests(unittest.TestCase):
    def test_replication_keeps_the_earlier_freeze_and_both_budgets(self):
        design = dict(version=2, registered="2026-01-01T00:00:00+08:00", target_column="point",
                      source_game="a", target_game="b", source_budget=20, target_budget=16)
        raw = json.dumps(design).encode()
        reports = dict(source=dict(game="a", ordinary_action_budget=20, recorded_categories=20),
                       target=dict(game="b", ordinary_action_budget=16, recorded_categories=16))
        start = int(datetime.fromisoformat(design["registered"]).timestamp())
        for delay, report in zip((30, 90), reports.values()):
            report["origin"] = dict(source_sha256="s", agent_template="t", attempt="initial", diagnostic_overrides={})
            reset = dict(mtime_ns=(start + delay) * 10**9)
            report["cost"] = dict(cold_supervisor_start=dict(supervisor_lock_to_confirmed_reset_seconds=1,
                                  first_dispatch=dict(markers=dict(reset=reset))))
        plan = dict(design, version=1, replication_plan_sha256=sha256(raw).hexdigest(),
                    source_commit="fixed", target_commit="fixed", frozen_at="2026-01-01T00:01:00+08:00",
                    source_events=["a1", "a2"])
        check_replication(plan, raw, {"actions": 11}, reports)
        for bad in (dict(plan, target_column="context"), dict(plan, target_commit="other"),
                    dict(plan, replication_plan_sha256=""), dict(plan, source_events=["a1"]),
                    dict(plan, frozen_at="2026-01-01T00:01:31+08:00"),
                    dict(plan, frozen_at="2026-01-01T00:00:15+08:00"),
                    dict(plan, frozen_at="2025-12-31T23:59:00+08:00")):
            with self.assertRaises(ValueError):
                check_replication(bad, raw, {"actions": 11}, reports)
        mismatch = deepcopy(reports)
        mismatch["target"]["origin"]["agent_template"] = "different"
        with self.assertRaises(ValueError):
            check_replication(plan, raw, {"actions": 11}, mismatch)
        reports["target"]["recorded_categories"] = 15
        with self.assertRaises(ValueError):
            check_replication(plan, raw, {"actions": 11}, reports)

    def setUp(self):
        self.plan = dict(source_column="context", target_column="point", source_events=["e1", "e3"])
        fact = dict(context="A", point=[-1, -1], id=2)
        row = dict(usable=True, fact=fact, probes=[fact, dict(fact, context="B")])
        reads = [f"e{i}" for i in range(8)]
        tasks = {k: dict(deepcopy(row), refs=reads[i:i+2]) for k, i in (("e1", 0), ("e3", 2))}
        method = dict(column="context", sources=reads[1::2], reads=reads, groups=reads, definition="test",
                      status="certified", program=[dict(op="join_equal", left="context", right="context",
                                                       input="public_context", restore="witness")])
        repairs = [dict(source=ref, phase="induction", column="context", groups=[ref], new_solution=True, lost=False)
                   for ref in tasks]
        self.a = dict(game="left", chain="a", tasks=tasks,
                      audit=dict(methods=[method], comparisons=repairs, withdrawals=[]))
        click = dict(context="cell", point=[8, 2], id=6)
        query = dict(usable=True, fact=click, probes=[click, click, dict(click, point=[4, 9])], refs=["x", "y", "z"])
        holdout = dict(step=8, source="z", phase="holdout", column="point", groups=["g"])
        self.b = dict(game="right", chain="b", tasks=dict(z=query), audit=dict(comparisons=[holdout]))

    def evaluate(self):
        return transfer(self.a, self.b, self.plan)

    def test_repeated_variable_rebound_before_scoring(self):
        r = self.evaluate()
        self.assertFalse(r["live_transfer"])
        self.assertEqual((r["status"], r["new"], r["lost"]), ("scored", 1, 0))
        self.assertEqual(r["evaluations"][0]["success"], dict(cold=False, order=False, reuse=False,
                                                              unadapted_source=False, transferred=True))
        self.assertEqual(r["derived_withdrawal"], dict(removed="e0", output=None))
        self.b["tasks"]["z"]["probes"][2] = self.b["tasks"]["z"]["fact"]
        same = self.evaluate()
        self.assertEqual(same["program"], r["program"])
        self.assertEqual(same["new"], 0)
        self.b["audit"]["comparisons"] = []
        self.assertEqual(self.evaluate()["status"], "no_target_holdout")

    def test_reject_leaks_wrong_sources_and_changed_grammar(self):
        for k in ("game", "chain"):
            old = self.b[k]
            self.b[k] = self.a[k]
            with self.assertRaises(ValueError):
                self.evaluate()
            self.b[k] = old
        self.b["audit"]["comparisons"][0]["groups"] = ["e7"]
        with self.assertRaises(ValueError):
            self.evaluate()
        self.b["audit"]["comparisons"][0]["groups"] = ["g"]
        self.a["tasks"]["e3"]["refs"].append("e0")
        with self.assertRaises(ValueError):
            self.evaluate()
        self.a["tasks"]["e3"]["refs"].pop()
        self.a["audit"]["methods"][0]["program"][0]["left"] = "point"
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_no_credit_for_omitted_witness_or_withdrawal(self):
        self.a["audit"]["withdrawals"].append(dict(definition="test"))
        revoked = self.evaluate()
        self.assertEqual(revoked["status"], "uncertified_source")
        self.assertIsNone(revoked["program"])
        self.assertEqual(revoked["evaluations"], [])
        self.a["tasks"]["e1"]["probes"].pop()
        with self.assertRaises(ValueError):
            self.evaluate()
