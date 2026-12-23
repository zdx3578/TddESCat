import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_demand_replay import check_arm, verify


class DemandReplay(unittest.TestCase):
    def test_forged_membership_proof(self):
        pull = dict(first=dict(name="a", pattern=[1, None]), probes=4, examined=3,
                    positions=3, closure_rows=0, reused=0, grouped=1, produced=1,
                    deliveries=1, waits=0, ns=5)
        arm = dict(candidate_first=False, reply="yes", roots=["p"], full=dict(probes=1, ns=4), pull=pull)
        args = ({("p",)}, (), 1, "a", False)
        self.assertEqual(check_arm(arm, *args), "yes")
        for bad in (dict(roots=["q"]), dict(roots=[]), dict(reply="no"), dict(candidate_first=True),
                    *(dict(pull=dict(pull, **fields)) for fields in (
                        dict(produced=2), dict(deliveries=2), dict(closure_rows=4),
                        dict(first=dict(name="a", pattern=[None, None]))))):
            with self.assertRaises(ValueError):
                check_arm(dict(arm, **bad), *args)
        with self.assertRaises(ValueError):
            check_arm(dict(arm, reply="no", roots=[], pull=dict(pull, produced=0)), set(), (), 1, "a", False)

    @unittest.skipUnless(os.getenv("TDDE_DEMAND_REPLAY"), "Requires original membership calls")
    def test_public_membership(self):
        public, source, learned, saved = map(Path, os.environ["TDDE_DEMAND_REPLAY"].split(":"))
        record, data = json.loads(learned.read_bytes()), json.loads(saved.read_bytes())
        report = verify(public, source, record, data)
        for key in ("yes", "no", "unknown", "resumed"):
            self.assertGreater(report["total"][key], 0)
        self.assertEqual(report["hot"]["events"], report["cold"]["events"])
        data["definition"] = "foreign"
        with self.assertRaises(ValueError):
            verify(public, source, record, data)


if __name__ == "__main__":
    unittest.main()
