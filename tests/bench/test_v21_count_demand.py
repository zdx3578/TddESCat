import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_count_demand import verify, verify_count


class DistinctProducerAudit(unittest.TestCase):
    def test_early_stop_requires_k_plus_one_whole_pairs(self):
        required = {"closed", "target"}
        members = {1: {"edge1", "color1"}, 2: {"edge2", "color2"}, 3: {"edge3", "color3"}}
        counts = dict(domains=1, duplicates=0, inputs=2, distinct=2, exceeded=1, outputs=0, open=0)
        pull = dict(counts=counts, deliveries=1, waits=0, produced=0, ns=5, positions=4)
        r = dict(candidate_first=True, reply="no", roots=sorted(required | members[2] | members[3]),
                 full=dict(ns=7), pull=pull)
        self.assertEqual(verify_count(r, 1, required, members, True, True), "no")
        for bad in ({"edge1", "color1"}, members[1] | members[2] | {"color3"}, members[2] | {"color3", "edge1"}):
            with self.assertRaises(ValueError):
                verify_count(dict(r, roots=sorted(required | bad)), 1, required, members, True, True)
        with self.assertRaises(ValueError):
            verify_count(r, 1, required, members, False, True)
        with self.assertRaises(ValueError):
            verify_count(dict(r, pull=dict(pull, deliveries=2)), 1, required, members, True, True)

    @unittest.skipUnless(os.environ.get("TDDE_COUNT_DEMAND"), "Requires real public count evidence")
    def test_checked_inputs(self):
        public, cases, handler, audit = map(Path, os.environ["TDDE_COUNT_DEMAND"].split(os.pathsep))
        result = verify(public, cases, json.loads(handler.read_bytes()), json.loads(audit.read_bytes()))
        self.assertEqual(result["queries"], 50)
        self.assertEqual(result["subjects"], 32)
        self.assertGreater(result["total"]["not_requested"], 0)
        self.assertGreater(result["total"]["over_bound"], 0)
        self.assertGreater(result["total"]["unknown"], 0)
        self.assertEqual(sum(result["total"][k] for k in ("yes", "no", "unknown")), 1312)


if __name__ == "__main__":
    unittest.main()
