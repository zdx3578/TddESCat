"""Independently challenge the additional terminal client on raw public windows."""
from copy import deepcopy
from hashlib import sha256
from unittest import TestCase

import numpy as np

from scripts.v22_domain_reads import audit_domain, domain_reads, settle_domain
from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest


def seal(plan):
    plan["seal"] = digest({k: v for k, v in plan.items() if k != "seal"})
    return plan


def scenario(commands, live=2):
    samples = []
    frame = np.array([9, 9, 0], dtype=np.uint8)
    for i, (c, v) in enumerate(commands, 1):
        end = np.array([v, v, 0], dtype=np.uint8)
        command = [c, -1, -1] if isinstance(c, int) else c
        samples.append(original(dict(before_ref=f"a{i-1}", event_id=f"a{i}"), command, frame, [end]))
        frame = end
    command = [live, -1, -1] if isinstance(live, int) else live
    prefix = Prefix(samples, frame.reshape(1, -1), command)
    sites = [1, 2]
    caller = dict(status="inseparable", sites=sites, id=digest([sites, 0, int(frame[0]), None]), path=[], causes=[],
                  prior=int(frame[0]), value=None, conflict=[1, 2], support=list(range(1, len(samples)+1)))
    issue = dict(anchor="a0", before=samples[-1].event, image=sha256(frame.tobytes()).hexdigest(), extent=[1, 3],
                 reads=[s.before for s in samples]+[samples[-1].event], rows=[caller], command=command)
    return prefix, seal(issue)


HISTORY = [(1, 9), (1, 1), (2, 4), (3, 1), (2, 4), (3, 1), (1, 1), (3, 9), (2, 1)]


class DomainTrial(TestCase):
    def test_old_conflict_and_pair_of_changed_inputs(self):
        prefix, old = scenario(HISTORY)
        claim = domain_reads(prefix, old)
        self.assertIs(claim["control"], False)
        row, = claim["rows"]
        self.assertEqual((row["veto"], row["support"], row["value"]), ([1, 2], [3, 5], 4))
        self.assertEqual(row["proof"]["keys"], [[1, 2]])
        self.assertEqual(row["proof"]["witnesses"], [[[1, 7], [2, 9]]])
        self.assertEqual(row["proof"]["rebound"], [None, None])
        self.assertEqual(audit_domain(prefix, old, claim), claim)
        for key, value in (("proof", {}), ("sites", [1]), ("support", [3]), ("value", 1), ("veto", [1, 5])):
            forged = deepcopy(claim)
            forged["rows"][0][key] = value
            forged["id"] = "generated-read/domain/" + digest({k: v for k, v in forged.items() if k != "id"})
            self.assertRaises(ValueError, audit_domain, prefix, old, forged)
        self.assertRaises(ValueError, audit_domain, prefix, old, None)
        self.assertRaises(ValueError, domain_reads, prefix, old, ["a5"])
        self.assertRaises(ValueError, audit_domain, prefix, old, claim, [claim["id"]])
        self.assertEqual(domain_reads(prefix, old, [row["caller"]])["rows"][0]["status"], "withdrawn")
        self.assertEqual(domain_reads(prefix, old, [row["program"]])["rows"][0]["status"], "retired")
        after = np.array([4, 1, 0])
        uses = settle_domain(claim, after, "a10")["uses"]
        self.assertEqual((uses[0]["status"], uses[0]["actual"]), ("refuted", [4, 1]))
        self.assertEqual(settle_domain(claim, None, "a10")["uses"][0]["status"], "unknown")
        self.assertEqual(settle_domain(claim, np.array([4, 4, 0]), "a10")["uses"][0]["status"], "supported")

    def test_no_permission_to_pick_a_position_or_evade_the_original_veto(self):
        prefix, old = scenario(HISTORY)
        for k, v in (("sites", [1]), ("conflict", [3, 4]), ("prior", 7), ("status", "known"), ("support", [1])):
            forged = deepcopy(old)
            forged["rows"][0][k] = v
            self.assertRaises(ValueError, domain_reads, prefix, seal(forged))
        self.assertRaises(ValueError, domain_reads, prefix, seal(dict(old, reads=old["reads"][1:])))
        self.assertRaises(ValueError, domain_reads, prefix, seal(dict(old, rows=[])))
        self.assertEqual(domain_reads(*scenario(HISTORY[:8], 1))["rows"][0]["status"], "veto")
        conflict = domain_reads(*scenario([*HISTORY, (2, 1)]))["rows"][0]
        self.assertEqual((conflict["status"], conflict["split"], conflict["value"]), ("conflict", [3, 10], None))

    def test_complete_click_and_aliases_without_admitting_a_singleton(self):
        x, y = [6, 0, 0], [6, 1, 0]
        begin = [(1, 9), (1, 1), (x, 1), (x, 1)]
        self.assertEqual(domain_reads(*scenario(begin, y))["rows"][0]["status"], "no_support")
        self.assertEqual(domain_reads(*scenario(begin[:-1], x))["rows"][0]["status"], "singleton")
        r = domain_reads(*scenario(begin, x))["rows"][0]
        self.assertEqual((r["status"], r["value"], r["proof"]["keys"], r["proof"]["rebound"]),
                         ("known", 1, [[1], [2]], [[2], [1]]))

    def test_software_binding_requires_live_refusal_and_separate_evidence(self):
        from scripts import v22_search_domain as sd
        from scripts.v22_unified_search import Requests
        prefix, caller = scenario(HISTORY)
        requests = Requests().before(caller, "full")
        self.assertIsNone(sd.before(prefix, caller, [], None, ()))
        self.assertRaises(ValueError, sd.before, prefix, caller, requests, None, ())
        binding = dict(steps=[["domain_reads", 1]], claim=domain_reads(prefix, caller), latest=[1],
                       cost=dict(elapsed_ns=55, allocated=1752, compile_ns=0))
        self.assertEqual(sd.before(prefix, caller, requests, binding, ()), binding)
        for change in [dict(latest=[4]), dict(steps=[["changed", 1]]),
                       dict(claim=dict(binding["claim"], control=True)), dict(cost=None)]:
            with self.assertRaises(ValueError):
                sd.before(prefix, caller, requests, dict(binding, **change), ())
        groups = {f"a{i}":f"o{i}" for i in range(1, 11)}
        for mode, source, verdict in [("full", groups, "separate"),
                                      ("shadow", groups, "separate"),
                                      ("full", dict(groups, a10="o1"), "overlap"),
                                      ("full", dict(groups, a5=None), "unknown")]:
            payment = sd.after(binding, caller["reads"], mode, [4, 4, 0], "a10", source)
            use = payment["comparison"][0]
            self.assertEqual(payment["result"]["uses"][0]["status"], "supported")
            self.assertEqual(payment["separation"], verdict)
            changed = sd.after(binding, caller["reads"], mode, [4, 4, 0], "a10", dict(source, a3="new"))
            self.assertNotEqual(changed["provenance"], payment["provenance"])
            self.assertEqual(use["net"], 2 if verdict == "separate" and mode == "full" else None)
            self.assertEqual(use["net"], use["increment"])
            self.assertFalse(payment["control"])
        wrong = sd.after(binding, caller["reads"], "full", [1, 1, 0], "a10", groups)
        self.assertEqual(wrong["comparison"][0]["net"], -2)
        self.assertEqual(wrong["result"]["uses"][0]["status"], "refuted")
