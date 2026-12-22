from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_reader_parent import verify


@unittest.skipUnless(os.getenv("TDDE_READER_PARENT"), "needs withdrawn parent and same-input fit")
class ParentStudy(unittest.TestCase):
    def test_raw_and_learned_fit_under_one_grammar(self):
        report, folder = map(Path, os.environ["TDDE_READER_PARENT"].split(":"))
        data, chain, raw = [json.loads(p.read_bytes()) for p in (report, folder/"chain.json", folder/"raw.json")]
        result = verify(data, chain, raw)
        self.assertTrue(result["equivalent"])
        self.assertGreater(result["successors"], 0)
        if "derivation" in data["learned"]:
            for arm in ("learned", "base", "restored"):
                new = deepcopy(data)
                new[arm]["derivation"]["work"] = -1
                with self.assertRaisesRegex(ValueError, "Changed trial"):
                    verify(new, chain, raw)
        for change in (lambda r: r.update(removed="no such claim"),
                       lambda r: r.update(check=r["source"]),
                       lambda r: r.update(restored=r["learned"]),
                       lambda r: r["base"]["roots"].reverse(),
                       lambda r: r["learned"]["trials"][1].update(counterexample=None),
                       lambda r: r["times"][0].update(enabled=0),
                       lambda r: r["times"][-1].update(allocated=False),
                       lambda r: r["validation"]["arms"].reverse(),
                       lambda r: r["after"].pop(),
                       lambda r: r["after"][0]["arms"][1]["answers"].clear()):
            with self.subTest(change=change):
                new = deepcopy(data)
                change(new)
                with self.assertRaises(ValueError):
                    verify(new, chain, raw)
