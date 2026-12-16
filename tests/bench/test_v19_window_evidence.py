"""Counterexamples for independently aggregated final windows."""
import unittest

from tests.bench.v19_window_evidence import compare, meter_balance, read_sets, selected_work


class EvidenceTests(unittest.TestCase):
    def test_repeated_ancestors_and_reset_do_not_create_new_read_sets(self):
        groups = {"a": "x", "b": "x", "c": "y", "d": "z", "e": None}
        queries = [dict(channel="translation-example", reads=list(x))
                   for x in ("ab", "a", "ac", "ca", "d", "ae", "aRESET", "")]
        rows = read_sets(queries, groups, "z", 4)
        self.assertEqual([(r["groups"], r["queries"]) for r in rows], [(["x"], 2), (["x", "y"], 2)])
        with self.assertRaises(ValueError):
            read_sets(queries, groups, "z", 5)

    def test_same_picture_is_not_same_click(self):
        obs = dict(game="public", frames_sha256="unchanged")
        a = [({"id": 0}, obs), ({"id": 6, "x": 2}, obs)]
        b = [a[0], ({"id": 6, "x": 3}, obs)]
        result = compare(a, b)
        self.assertEqual(result["changed_commands"], [1])
        self.assertEqual(result["changed_observations"], [])
        self.assertNotEqual(result["sha256"], result["baseline_sha256"])
        with self.assertRaises(ValueError):
            compare(a, b[:1])
        with self.assertRaises(ValueError):
            compare(a, [b[0], (b[1][0], dict(obs, game="other"))])

    def test_no_omitted_activation_or_retained_reason(self):
        row = dict(step=2, event="e", decision="d", selected_dormant=3, queries=5, absent_inputs=1)
        q = dict(step=2, event="e", decision_sha256="d", omitted=3, expected_count=7,
                 retained_count=4, retained_absent=dict(no_same_value_in_partition=1))
        ledger = dict(manifest="root", omitted=3, checked=[q])
        meter_balance([row], ledger, "root")
        self.assertEqual(row["retained_absent"], q["retained_absent"])
        for bad in (None, dict(ledger, checked=[]), dict(ledger, checked=[q, q]), dict(ledger, manifest="old"),
                    dict(ledger, checked=[dict(q, retained_absent={})]), dict(ledger, checked=[dict(q, event="x")]),
                    dict(ledger, checked=[dict(q, expected_count=6)]), dict(ledger, checked=[dict(q, omitted=2)])):
            with self.assertRaises(ValueError):
                meter_balance([row], bad, "root")

    def test_seal_must_use_exactly_one_computation_including_zero(self):
        vote = dict(selected=0, selected_dormant=2)
        extra = dict(candidates=vote)
        missing = dict(selected=None, selected_dormant=None)
        action = dict(queries=0, scalar_supplement=None)
        self.assertEqual(selected_work(action, vote), 2)
        self.assertEqual(selected_work(dict(action, scalar_supplement=extra), missing), 2)
        for receipt, work in ((action, missing), (dict(action, scalar_supplement=extra), vote),
                              (dict(action, queries=1), vote), (action, dict(vote, selected_dormant=None))):
            with self.assertRaises(ValueError):
                selected_work(receipt, work)
