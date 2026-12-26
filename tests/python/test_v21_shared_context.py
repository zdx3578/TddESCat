"""Recompute the shared public comparison without changing either archived contract."""

from copy import deepcopy
import gzip
import json
from pathlib import Path
from unittest import TestCase

from scripts.v14_public_validation import checked_changed_context_response


class SharedContext(TestCase):
    def test_two_services_share_one_observation(self):
        folder = (Path(__file__).resolve().parents[2] /
                  "docs/changelog/2026-12-26-V21共同程序与参照系/evidence/shared-context")
        files = sorted(folder.glob("*.json.gz"))
        self.assertEqual(len(files), 2)
        for filename in files:
            case = json.loads(gzip.decompress(filename.read_bytes()))
            earlier, old, before, current = case["records"]
            lookup = {ev["event_id"]: (ev, reply) for ev, reply in (earlier, old)}
            relation = case["relation"]
            intervention = deepcopy(case["intervention"])
            settled = case["settled"]
            self.assertEqual(case["original"]["status"], "pending")
            self.assertNotIn("public_query", intervention)
            self.assertEqual(relation["action"], intervention["action"])
            self.assertEqual(intervention["subject"][-1], relation["subject"][-1]["context"])
            intervention["subject"].append(deepcopy(relation["subject"][-1]))
            intervention["public_query"] = deepcopy(relation["public_query"])
            event, response = current
            comparisons = {}

            def observed(contract, row):
                return checked_changed_context_response(
                    contract, row, event, before[1], response, case["check"], lookup.__getitem__,
                    comparisons, True, required=True)

            row = dict(case["original"], observed=settled["observed"], public_query=intervention["public_query"])
            for contract, answer in ((relation, settled), (intervention, row)):
                self.assertEqual(observed(contract, answer), ("resolved", "context_response_observed"))
            self.assertEqual(list(comparisons.values()), [[event["event_id"]]])
            for index, bad in ((0, "other"), (1, [1, -1, -1]), (5, "changed"), (6, None)):
                damaged = deepcopy(intervention)
                damaged["subject"][index] = bad
                with self.assertRaises(ValueError):
                    observed(damaged, row)
            with self.assertRaises(ValueError):
                observed(intervention, dict(row, observed=not row["observed"]))
            with self.assertRaises(ValueError):
                observed(case["intervention"] | {"public_query": relation["public_query"]}, row)
