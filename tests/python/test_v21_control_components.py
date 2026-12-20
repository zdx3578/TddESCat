import copy
import json
import os
import unittest
from pathlib import Path

from scripts.v21_control_components import checked_control_components


class ComponentAudit(unittest.TestCase):
    @unittest.skipUnless(os.getenv("TDDE_CONTROL_COMPONENTS"), "Julia component receipt")
    def test_unchanged_sibling_and_unknown_future(self):
        data = json.loads(Path(os.environ["TDDE_CONTROL_COMPONENTS"]).read_bytes())

        def audit(check):
            checked_control_components(data["decision"], check, data["event"], data["before"], data["after"])

        audit(data["check"])
        for key, value in (("progress", "advanced"), ("continuation_status", "supported"),
                           ("authorization", True), ("binding", "unread"), ("joint", "supported")):
            bad = copy.deepcopy(data["check"])
            bad["control_components"][0][key] = value
            with self.assertRaises(ValueError):
                audit(bad)
        bad = copy.deepcopy(data["check"])
        bad["control_components"][0]["ports"][0]["status"] = "refuted"
        with self.assertRaises(ValueError):
            audit(bad)
