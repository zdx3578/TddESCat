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
    for phase in range(3):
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

    def test_supplier_is_not_a_motion_or_factor_offer(self):
        offer = dict(whole_probe={}, source="effect_discrimination", reason="test_whole_projection", control=False)
        self.assertEqual(supplier(offer), "whole_experiment")
        for changed in (dict(factor_probe={}), dict(generated_probe={}), dict(search_probe={}), dict(control=True)):
            with self.assertRaises(ValueError):
                supplier(dict(offer, **changed))


@unittest.skipUnless(os.environ.get("TDDE_WHOLE_CASES"), "Julia prospective whole receipts")
class NativeWholes(unittest.TestCase):
    def test_receipts(self):
        rows = json.loads(Path(os.environ["TDDE_WHOLE_CASES"]).read_bytes())
        self.assertEqual(len(rows), 3)
        ledger, groups = {}, {"e1": "g1"}
        samples = [sample(1, SOURCE)]
        invalid = set()
        for i, raw in enumerate(rows, 1):
            signed, paid = raw["order"], raw["paid"]
            self.assertEqual(signed["reads"], plan(i)["reads"])
            self.assertEqual(signed["before"], samples[-1].event)
            if i == 3:
                invalid.add(ledger[(tuple(COMMAND), 1)]["proofs"]["compact"])
            bid = w.propose(ledger, plan(i), samples, PRIOR, [COMMAND, OTHER], None, groups, invalid=invalid)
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
