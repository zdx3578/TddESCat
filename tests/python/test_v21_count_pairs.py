"""Cross-check a Julia physical definition request using the dispatch frame."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_count_pairs import check_origin, proof_sources
from scripts.v21_count_settlement import verify_count_settlement


@unittest.skipUnless(os.getenv("TDDE_COUNT_CASE"), "Julia definition reader input")
class DefinitionPairs(unittest.TestCase):
    def setUp(self):
        self.d = json.loads(Path(os.environ["TDDE_COUNT_CASE"]).read_bytes())

    def test_frozen_prefix_replay(self):
        result = verify_count_settlement({}, self.d, frame=[[1]])
        self.assertEqual((result["definition_pairs"], result["groups"]), (1, 1))
        with self.assertRaises(ValueError):
            verify_count_settlement({}, self.d, frame=[[2]])
        source, = proof_sources(self.d).values()
        guards = [json.loads(p["guard"]) for p in source["predicates"]]
        check_origin(source, "rule", "count-a", guards)
        for args in (("another", "count-a", guards), ("rule", "count-a", guards[::-1])):
            with self.assertRaises(ValueError):
                check_origin(source, *args)

    def test_reader_contracts(self):
        d = self.d
        if "count_capability_version" not in d:
            self.skipTest("Historical dispatch without typed count receipts")
        verify_count_settlement({}, d, frame=[[1]])
        for field in ("version", "calls", "meaning", "name"):
            for name in ("schedule", "settlement"):
                changed = deepcopy(d)
                receipt = changed["count_settlement"]["ledger"]["capabilities"][name]
                receipt[field] = True if field != "meaning" else dict(receipt[field], purpose="authorization")
                with self.assertRaises(ValueError):
                    verify_count_settlement({}, changed, frame=[[1]])
        del d["count_settlement"]["ledger"]["capabilities"]
        with self.assertRaises(ValueError):
            verify_count_settlement({}, d, frame=[[1]])

    def test_negative_controls(self):
        for change in (lambda p: p["readers"].clear(),
                       lambda p: p["readers"].append(p["readers"][0]),
                       lambda p: p["readers"][0].update(position=2),
                       lambda p: p["readers"][0].update(monitoring_ns=0),
                       lambda p: p["readers"][0].update(eager_first=False),
                       lambda p: p["readers"][0]["sparse"].update(output="invented"),
                       lambda p: p["readers"][0]["eager"].update(generated=10),
                       lambda p: p["readers"][0]["observed"].update(n=9),
                       lambda p: p["readers"][0]["comparison"].update(net_ns=0),
                       lambda p: p["readers"][0]["comparison"].update(equivalent=False),
                       lambda p: p["inputs"].update(extra={}),
                       lambda p: next(iter(p["inputs"].values()))["expressions"].reverse()):
            d = deepcopy(self.d)
            change(d["count_settlement"]["ledger"]["definition_pairs"])
            with self.assertRaises(ValueError):
                verify_count_settlement({}, d, frame=[[1]])
