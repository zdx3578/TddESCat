import json
import os
from copy import deepcopy
from pathlib import Path
import unittest

import numpy as np

from scripts import v22_recursive_trials as w
from scripts.v22_generated_reads import original
from scripts.v22_operational import digest
from scripts.v21_source_routes import supplier

COMMAND = [1, -1, -1]
OTHER = [2, -1, -1]
PRIOR = np.zeros(64, dtype=np.uint8)
SOURCE = [3, 5, 6, 5, 6]
CHANGED = [3, 0, 6, 5, 6]


def sample(k, masks):
    current = PRIOR.copy()
    windows = []
    for phase in range(max(3, max(masks).bit_length())):
        for i, bits in enumerate(masks):
            if bits & (1 << phase):
                current[i] ^= 1
        windows.append(current.copy())
    return original(dict(event_id=f"e{k}", before_ref=f"e{k-1}"), COMMAND, PRIOR, windows)


def plan(n=1, mode="full"):
    return dict(mode=mode, protection=dict(remaining=8), anchor="e0", before=f"e{n}", reads=[f"e{k}" for k in range(n+1)])


class WholeTrials(unittest.TestCase):
    def test_no_response_or_authority_in_the_proposal(self):
        samples = [sample(1, SOURCE)]

        def issue(commands=(COMMAND,), groups=None, mode="full", offer=None, invalid=frozenset()):
            return w.propose({}, plan(mode=mode), samples, PRIOR, commands, offer,
                             dict(e1="g1") if groups is None else groups, invalid=invalid)

        q = issue()
        self.assertEqual(q["paths"], [[1, 2], [1, 3]])
        self.assertEqual(q["proof"]["core"], [1, 2, 3])
        self.assertEqual(q["proof"]["failure"]["covers"], [3])
        self.assertEqual(q["proof"]["boundaries"], [[1], [2]])
        self.assertIsNone(issue(commands=[OTHER]))
        self.assertIsNone(issue(groups={}))
        self.assertIsNone(issue(invalid={"e1"}))
        self.assertIsNone(issue(invalid={q["binding"]}))
        self.assertIsNone(issue(offer=dict(kind="prepare")))
        for mode in ("shadow", "no_discovery", "no_retention", "no_opportunity"):
            self.assertIsNone(issue(mode=mode))

    def test_only_paid_distinct_receipts_and_local_positives_count(self):
        q = w.propose({}, plan(), [sample(1, SOURCE)], PRIOR, [COMMAND], None, dict(e1="g1"))
        issued = dict(question=w.probe_for("e1", q)["question"], ranked=True, served=True)
        order = dict(plan(), whole_trial=q, whole_admission=issued, selected=COMMAND)
        data = dict(frame=sample(2, CHANGED).windows)
        groups = dict(e1="g1", e2="g2")
        result = w.measure(order, "e2", "continuous", data, groups, PRIOR)
        self.assertEqual((result["status"], result["gain"], result["failure"]["slots"]), ("refuted", 0, [1]))
        for group in (None, "g1"):
            result = w.measure(order, "e2", "continuous", data, dict(groups, e2=group), PRIOR)
            self.assertEqual(result["status"], "unknown")
            self.assertIsNone(result["gain"])
        result = w.measure(order, "e2", "isolated", {}, groups, PRIOR)
        self.assertEqual((result["status"], result["actual"]), ("unknown", []))
        issued["served"] = False
        self.assertEqual(w.measure(order, "e2", "continuous", {}, groups, PRIOR)["status"], "not_issued")

    def test_exchange_payment_separate_from_support(self):
        self.check_exchange()

    def check_exchange(self, raw=None):
        masks = [3, 5, 6, 9, 10]
        groups = dict(e1="g1", e2="g2")

        def propose(frame, version=2, source=masks):
            return w.propose({}, plan(), [sample(1, source)], frame, [COMMAND, OTHER], None, groups, version=version)

        self.assertIsNone(propose(PRIOR,source=masks+[12]))
        q = propose(PRIOR)
        self.assertEqual(q["substituted_position"], 1)
        legacy = propose(PRIOR, version=1)
        self.assertNotIn("substitutions", legacy["proof"])
        self.assertEqual(legacy["problem"], q["problem"])
        self.assertNotEqual(legacy["binding"], q["binding"])
        self.assertEqual([r["sites"] for r in q["proof"]["substitutions"]], [[2, 4], [3, 5]])
        changed = PRIOR.copy()
        changed[3] = 1
        self.assertEqual([r["active"] for r in propose(changed)["proof"]["substitutions"]], [False, True])
        self.assertEqual(propose(changed)["substituted_position"], 2)
        alias = propose(changed, source=masks+[9])
        self.assertEqual(alias["proof"]["substitutions"][0]["sites"], [2, 6])
        self.assertTrue(alias["proof"]["substitutions"][0]["active"])
        issued = dict(question=w.probe_for("e1", q)["question"], ranked=True, served=True)
        order = dict(plan(), whole_trial=q, whole_admission=issued, selected=COMMAND)
        data = dict(frame=sample(2, [3, 5, 6, 0, 10]).windows)
        outcome = w.measure(order, "e2", "continuous", data, groups, PRIOR)
        self.assertEqual(outcome["status"], "supported")
        self.assertEqual([r["status"] for r in outcome["substitutions"]], ["differs", "agrees"])
        with self.assertRaises(ValueError):
            w.measure(order, "e2", "continuous", data, groups, changed)
        with self.assertRaises(ValueError):
            propose(PRIOR, version=3)
        unverified = w.measure(order, "e2", "continuous", data, dict(groups, e2="g1"), PRIOR)
        self.assertEqual([r["status"] for r in unverified["substitutions"]], ["unknown", "unknown"])
        index = {}
        w.retain(index, dict(order,seal="seal"),dict(boundary="continuous",whole_trial=outcome))
        history = [sample(1,masks),sample(2,[3,5,6,0,10])]
        again = w.propose(index,plan(2),history,PRIOR,[COMMAND,OTHER],None,groups)
        self.assertEqual(again["stage"],"reused")
        self.assertEqual(again["substituted_position"],2)
        self.assertEqual(again["exchange_failures"],[dict(position=1,event="e2",
                          original=[True,True,False],replacement=[False,True,False])])
        self.assertEqual([r["status"] for r in w.substituted(again,PRIOR,{},"unknown",[])],
                         ["withdrawn","unknown"])
        if raw is not None:
            self.assertEqual(digest(q), digest(raw["order"]["whole_trial"]))
            self.assertEqual(digest(outcome), digest(raw["paid"]["whole_trial"]))

    def test_supplier_is_not_a_motion_or_factor_offer(self):
        offer = dict(whole_probe={}, source="effect_discrimination", reason="test_whole_projection", control=False)
        self.assertEqual(supplier(offer), "whole_experiment")
        for changed in (dict(factor_probe={}), dict(generated_probe={}), dict(search_probe={}), dict(control=True)):
            with self.assertRaises(ValueError):
                supplier(dict(offer, **changed))


@unittest.skipUnless(os.environ.get("TDDE_WHOLE_CASES"), "Julia prospective whole receipts")
class NativeWholes(unittest.TestCase):
    def test_receipts(self):
        data = json.loads(Path(os.environ["TDDE_WHOLE_CASES"]).read_bytes())
        if isinstance(data, dict):
            self.assertEqual(data["version"], 2)
            self.assertTrue(data["exchange"])
            WholeTrials.check_exchange(self, data["exchange"])
            rows = data["chain"]
            expected = 2
        else:
            rows, expected = data, 1
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(case["order"]["whole_trial"]["version"] == expected for case in rows))
        ledger, groups = {}, {"e1": "g1"}
        samples = [sample(1, SOURCE)]
        invalid = set()
        for i, raw in enumerate(rows, 1):
            signed, paid = raw["order"], raw["paid"]
            self.assertEqual(signed["reads"], plan(i)["reads"])
            self.assertEqual(signed["before"], samples[-1].event)
            if i == 3:
                invalid.add(ledger[(tuple(COMMAND), 1)]["proofs"]["compact"])
            bid = w.propose(ledger, plan(i), samples, PRIOR, [COMMAND, OTHER], None, groups, invalid=invalid,
                            version=signed["whole_trial"]["version"])
            self.assertEqual(digest(bid), digest(signed["whole_trial"]))
            issued = w.admission(raw["ar"], signed, COMMAND)
            self.assertEqual(issued, signed["whole_admission"])
            new = sample(i+1, CHANGED)
            groups[new.event] = f"g{i+1}"
            collected = w.measure(signed, new.event, "continuous", dict(frame=new.windows), groups, PRIOR)
            self.assertEqual(digest(collected), digest(paid["whole_trial"]))
            self.assertEqual(collected["status"], "refuted" if i == 1 else "supported")
            w.retain(ledger, signed, paid)
            with self.assertRaises(ValueError):
                w.retain(ledger, signed, paid)
            forged = deepcopy(raw["ar"])
            cut = next(row for row in forged["source_replay"]["contrasts"] if row["source"] == "whole_experiment")
            cut["removed"] = []
            with self.assertRaises(ValueError):
                w.admission(forged, signed, COMMAND)
            samples.append(new)
