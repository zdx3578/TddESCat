from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_paid_guards import compare, semantic


class PaidGuards(unittest.TestCase):
    def test_cost_is_not_part_of_the_method_but_must_be_measured(self):
        row = dict(elapsed_ns=3, allocated=4, claim="g")
        self.assertEqual(semantic(row), dict(claim="g"))
        for key in ("elapsed_ns", "allocated"):
            for bad in (True, -1, "4"):
                with self.assertRaisesRegex(ValueError, "cost"):
                    semantic(dict(row, **{key: bad}))

    @unittest.skipUnless(os.getenv("TDDE_COMMITTED_GUARDS"), "needs committed dispatch and independent comparison")
    def test_original_payment_all_opportunities_and_parent_retraction(self):
        folder, result = map(Path, os.environ["TDDE_COMMITTED_GUARDS"].split(":"))
        raw, chain, proof = [json.loads((folder/(name+".json")).read_bytes()) for name in ("raw", "chain", "proof")]
        computed = json.loads(result.read_bytes())
        totals = compare(raw, proof, computed, chain)
        self.assertEqual(totals["paid"], proof["adopted_calls"])
        self.assertEqual(totals["withdrawals"], 3*totals["paid"])
        paid = next(i for i, x in enumerate(computed) if x["trial"]["delivered"])
        null = next(i for i, x in enumerate(computed) if not x["trial"]["delivered"])
        with self.assertRaisesRegex(ValueError, "unused reader"):
            compare(raw, proof, computed[:null]+computed[null+1:], chain)
        for alter in (lambda x: x["restored"]["delivered"].update(witness=0),
                      lambda x: x["omit"][0].update(uid="unrelated"),
                      lambda x: x["omit"][2].update(delivered=x["trial"]["delivered"]),
                      lambda x: x["trial"]["delivered"].update(method="other"),
                      lambda x: x["paired"][0].update(enabled=0),
                      lambda x: x["paired"].reverse()):
            changed = deepcopy(computed)
            alter(changed[paid])
            with self.assertRaises(ValueError):
                compare(raw, proof, changed, chain)
        event = computed[paid]["event"]
        changed = deepcopy(chain)
        changed["ingestion"][event]["ledger"] = {}
        with self.assertRaisesRegex(ValueError, "committed parent"):
            compare(raw, proof, computed, changed)
        changed = deepcopy(proof)
        changed["calls"][0]["groups"].reverse()
        with self.assertRaisesRegex(ValueError, "paid result"):
            compare(raw, changed, computed, chain)
