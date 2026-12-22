import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v21_open_programs import checked_program
from tests.bench.v14_numeric_process import checked_partition_interface


class EffectDiagrams(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("TDDE_OPEN_PROGRAMS"), "Bound public programs")
    def test_sources_order_calls_and_identity(self):
        sessions = json.loads(Path(os.environ["TDDE_OPEN_PROGRAMS"]).read_bytes())
        shared = False
        for run in sessions:
            public = Path(run["public"])
            for binding in run["bindings"].values():
                event = json.loads((public / "events" / (binding["event_ref"] + ".json")).read_bytes())
                evidence = json.loads((public / "checks" / (event["command_ref"] + ".json")).read_bytes())["evidence"]
                proof = checked_program(binding, event, evidence)
                shared |= proof["inputs"] < 2*len(binding["effects"])
                for edit in ("origin", "port", "input", "value", "alias", "calls", "stale"):
                    bad = deepcopy(binding)
                    graph = bad["open_program"]["graph"]
                    if edit == "origin":
                        graph["ports"][0]["source"] = "substituted"
                    elif edit == "port":
                        graph["wires"][-1]["args"].reverse()
                    elif edit == "input":
                        graph["wires"][-1]["reads"].reverse()
                    elif edit == "value":
                        bad["open_program"]["result"] = "foreign"
                    elif edit == "alias":
                        bad["role_slots"][0][0] = bad["role_slots"][0][1]
                    elif edit == "calls":
                        bad["open_program"]["calls"] += 1
                    elif edit == "stale":
                        bad["binding_witnesses"][0][bad["interfaces"][0]["before"]] = "lost"
                    with self.subTest(edit=edit, event=binding["event_ref"]), self.assertRaises(ValueError):
                        checked_program(bad, event, evidence)
        self.assertTrue(shared)

    @unittest.skipUnless(os.environ.get("TDDE_PARTITION_READERS"), "Julia partition readers")
    def test_protected_answers_and_deletions(self):
        case = json.loads(Path(os.environ["TDDE_PARTITION_READERS"]).read_bytes())
        checked_partition_interface(**case)
        for key in ("authority", "output", "position", "same_event", "lost"):
            changed = deepcopy(case)
            reader = changed["rewrite"]["reader"]
            if key == "authority":
                reader["control"] = True
            elif key == "output":
                reader["classes"][0]["correction"] = [3]
            elif key == "position":
                changed["samples"][1]["interface_rows"] = changed["samples"][0]["interface_rows"]
            elif key == "same_event":
                reader["after_withdrawal"][0] = 1
            elif key == "lost":
                del reader["rows"][0]
            with self.subTest(key=key), self.assertRaises(ValueError):
                checked_partition_interface(**changed)
