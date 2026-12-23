import os
from pathlib import Path
import unittest

from scripts.check_v13_process import public_response
from tests.bench.v21_cross_family_invention import ARMS, LIMIT, MANIFEST, STAGES, check_source, checksum, load
from tests.bench.v21_fresh_sources import phase_id, preregistration


class TestFreshSources(unittest.TestCase):
    def test_fixed_groups(self):
        first = load(MANIFEST)["groups"]
        selected = preregistration()
        expected = [dict(stage=s, games=[e["game"] for e in first if e["stage"] == s][:3]) for s in STAGES]
        self.assertEqual(selected["groups"], expected)
        ids = [game for e in expected for game in e["games"]]
        self.assertEqual(len(set(ids)), 15)
        self.assertEqual(selected["old_phases"], sorted(set(selected["old_phases"])))
        self.assertEqual(selected["agent_sha256"], checksum(MANIFEST.parents[2] / "config/v14_public25.toml"))
        self.assertEqual((selected["language"], selected["arms"], selected["limit"]), ("open", list(ARMS), LIMIT))
        self.assertEqual((selected["ordinary_budget"], selected["exclude_through"]), (20, 10))

    def test_extent_is_part_of_the_key(self):
        self.assertNotEqual(phase_id([[0, 1]]), phase_id([[0], [1]]))
        with self.assertRaises(ValueError):
            phase_id([[0], [1, 0]])

    @unittest.skipUnless(os.environ.get("TDDE_CROSS_FAMILY"), "requires original twenty public games")
    def test_visible_phase_exclusions(self):
        directory = Path(os.environ["TDDE_CROSS_FAMILY"].split(os.pathsep)[0])
        excluded = set()
        for entry in load(MANIFEST)["groups"]:
            public, files = check_source(directory, entry)
            for event in files:
                excluded.update(map(phase_id, public_response(public, load(event))["frame"]))
        self.assertEqual(preregistration()["old_phases"], sorted(excluded))
