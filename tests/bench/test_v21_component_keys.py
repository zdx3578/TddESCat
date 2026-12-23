from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_component_keys import ComponentKeyAudit, paid_charge
from scripts.v21_membership import window_prices
from tests.bench.v21_member_session import verify_count_proof


def counter_record():
    work = dict(domain_rows=0, key_rows=0, rechecks=0, open=0, inclusions=1)
    source = dict(event="frame", target="role-1", rights=["color-4", "adjacent-4"],
                  scope=["visible-frame", "frame", "components-exact", "color-support-a", "before"])
    grant = dict(ordinal=1, counts=work.copy(), rights=source["rights"])
    use = dict(source, component=grant, choice="demand", approval="approved", route="demand")
    trial = dict(input=source, pull={"work": {"handler": dict(counts=work)}})
    counters = dict(component_issued=2, component_issue_ns=83, component_served_calls=1, route_demand=1,
                    component_served_inclusions=1, component_trial_calls=1, component_trial_inclusions=1)
    return dict(counters=counters, uses=[use]), [trial]


class CountCharges(unittest.TestCase):
    def setUp(self):
        self.audit = ComponentKeyAudit({"component_key_version": 1}, None, 1)

    def test_version_and_separate_payments(self):
        record, trials = counter_record()
        self.assertEqual(self.audit.check(record, trials),
                         Counter(component_trial_unverified=1, component_served_unverified=1))
        for version in (-1, None, True, False, 3, 1.0):
            with self.assertRaises(ValueError):
                ComponentKeyAudit({"component_key_version": version}, None, 1)
        for frozen, revision in ((True, 1), (False, 0)):
            with self.assertRaises(ValueError):
                ComponentKeyAudit({"component_key_version": 1, "frozen": frozen}, None, revision)
        with self.assertRaises(ValueError):
            ComponentKeyAudit({}, None, 0).check(record, trials)
        counts = Counter(screen_ns=10, activation_ns=11, comparison_ns=20, settlement_ns=100,
                         component_issue_ns=83, profile_screen_ns=15, profile_trial_ns=13, pair_view_ns=5)
        self.assertEqual(paid_charge(counts), 239)
        self.assertEqual(window_prices(["test"], counts, [])["paid_check_ns"], 239)

    def test_zero_requires_an_actual_target_and_two_requires_distinct_members(self):
        def certificate(roots, n):
            counts = dict(open=0, duplicates=0, distinct=n, exceeded=int(n > 1), outputs=int(n == 1))
            return dict(roots=roots, work={"handler": {"physical": dict(counts=counts)}},
                        result=dict(witness="completion"))
        common = ["a", "b", "domain"]
        available = {f"m{i}": (f"e{i}", f"color{i}") for i in range(3)}
        for n in range(4):
            expected = (set(common[:2]), {common[2]}, dict(list(available.items())[:n]))
            roots = common + [v for row in list(available.values())[:min(n, 2)] for v in row]
            verify_count_proof(certificate(roots, min(n, 2)), expected)
            for i in range(len(roots)):
                with self.assertRaises(ValueError):
                    verify_count_proof(certificate(roots[:i]+roots[i+1:], min(n, 2)), expected)
            with self.assertRaises(ValueError):
                verify_count_proof(certificate(roots+["a"], min(n, 2)), expected)

    def test_no_implicit_promotion_or_mixed_domain(self):
        for name in ("missing", "version", "route", "repeat", "issue", "paired", "other", "namespace"):
            record, trials = counter_record()
            use = record["uses"][0]
            if name == "missing":
                del use["component"]
            elif name == "version":
                use["component"]["counts"]["inclusions"] = True
            elif name == "route":
                use["route"] = "direct"
            elif name == "repeat":
                record["uses"].append(deepcopy(use))
            elif name == "issue":
                del record["counters"]["component_issue_ns"]
            elif name == "paired":
                trials.clear()
            elif name == "other":
                use["component"]["rights"] = ["adjacent-8", "color-4"]
            else:
                use["scope"][2] = "different"
            with self.assertRaises(ValueError, msg=name):
                self.audit.check(record, trials)


@unittest.skipUnless(os.getenv("TDDE_V21_COMPONENT_COVER"), "Rebuilt sources not mounted")
class KnownFrame(unittest.TestCase):
    def test_same_authority_and_target(self):
        public, packet = map(Path, os.environ["TDDE_V21_COMPONENT_COVER"].split(os.pathsep))
        proof = json.loads((packet/"1-proof.json").read_bytes())
        with (public/"learning/execution.jsonl").open() as stream:
            sources = [r["input"] for line in stream if '"member_activity"' in line
                       for r in json.loads(line)["member_activity"] if r["kind"] == "comparison"]
        audit = ComponentKeyAudit({"component_key_version": 1}, public, 1)
        found = set()
        for key, source in zip(proof["bindings"], sources, strict=True):
            paid = proof["terms"][key]["pull"]["work"]["handler"].get("counts", {})
            if not paid.get("inclusions"):
                continue
            self.assertTrue(audit.verify_binding(source))
            with self.assertRaises(ValueError):
                audit.verify_binding(dict(source, target=source["target"]+"-changed"))
            found.add(key)
        self.assertEqual(len(found), 36)
