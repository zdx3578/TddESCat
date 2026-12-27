import json
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v22_publish_sections import answer, channel, inputs, receipt, seal

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT/"tests/fixtures/v22_sections"
HISTORY = FIXTURE.parent/"v22_joint_fold/pure.jsonl.gz"
LIVE = FIXTURE/"live.jsonl.gz"


class ObservedSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = inputs(HISTORY, LIVE)
        cls.report = json.loads((FIXTURE/"comparison.json").read_bytes())
        cls.demands = json.loads((FIXTURE/"observations.json").read_bytes())

    def test_position_and_port_order(self):
        self.assertEqual(channel([2, [2]]), [2, 1, 2, 1, 2, 2, 0, 1, 1])
        self.assertEqual(channel([4, [4, 1, 4]]), [4, 3, 4, 1, 4, 3, 1, 1, 2, 3, 0, 2, 1, 3, 1, 2])
        self.assertEqual(answer("join", (4, [4, 6, 2, 1])), [1, 2, 4, 4, 3, 1])
        self.assertEqual(answer("join", (1, [2])), [])
        for shape in ((0, [1]), (1, []), (3, [4]), (False, [1]), (2, [False])):
            with self.assertRaises(ValueError):
                channel(shape)

    def test_later_games_use_new_inputs(self):
        groups, population = self.corpus
        earlier = {x[2][0] for g in groups[:2] for x in g}
        self.assertTrue(earlier.isdisjoint(population["held"]))
        keys = [x[3] for g in groups for x in g]
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual([len(g) for g in groups], [67, 232, 1474])
        self.assertEqual(population["live"], 2429)
        self.assertEqual(receipt(groups[-1])["revised"], 7416)

    def test_rebuild(self):
        with patch("scripts.v22_publish_sections.inputs", return_value=self.corpus):
            proof = seal(HISTORY, LIVE, self.demands, self.report)
        self.assertEqual(proof, (ROOT/"gap/ActionCognition/gap/sections.proof").read_bytes())

    def test_service_consumed_the_same_program(self):
        installed = json.loads((FIXTURE/"installed.json").read_bytes())
        self.assertIs(installed["published"], True)
        self.assertIs(self.report["published"], False)
        with patch("scripts.v22_publish_sections.inputs", return_value=self.corpus):
            replay = seal(HISTORY, LIVE, self.demands, installed)
        original = (ROOT/"gap/ActionCognition/gap/sections.proof").read_bytes()
        self.assertEqual(replay.splitlines()[:-6], original.splitlines()[:-6])
        self.assertNotEqual(replay.splitlines()[-6:], original.splitlines()[-6:])

    def test_refuse_misbound_or_slower_method(self):
        for name in ("input", "control", "grant", "site", "duplicate", "withdrawal", "timing", "service", "cost"):
            report = deepcopy(self.report)
            demand = deepcopy(self.demands)
            item = report["records"][1]
            if name == "control":
                report["control"] = True
            elif name == "input":
                item["source"] = report["records"][0]["source"]
            elif name == "grant":
                report["shapes"].reverse()
            elif name == "site":
                demand[0][1].reverse()
            elif name == "duplicate":
                report["records"].append(item)
            elif name == "withdrawal":
                item["changed"] -= 1
            elif name == "timing":
                item["results"][0].pop()
            elif name == "service":
                item["results"][1][0]["sent"] = False
            else:
                item["results"].reverse()
                item["median_ns"].reverse()
            with self.subTest(name=name), patch("scripts.v22_publish_sections.inputs", return_value=self.corpus), \
                    self.assertRaises(ValueError):
                seal(HISTORY, LIVE, demand, report)
