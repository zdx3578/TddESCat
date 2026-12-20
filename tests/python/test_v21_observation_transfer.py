import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v21_observation_transfer import READERS, split, validate_transfer, verify_cut
from tests.bench.v14_computation_process import canonical


class InputReadings(unittest.TestCase):
    def test_reordering_full_weighted_domain_is_observable(self):
        task = dict(events=["first", "second"], rows=[[1, 2], [1]])
        rule = dict(reader=READERS[-1])
        call = dict(status="generated", rule=rule, kept_events=task["events"], answer=None,
                    cut=dict(kept=[1, 2], recovery=[1, 2], unsatisfied=[]))
        self.assertEqual(verify_cut(task, call, rule), (0, 4))
        call["kept_events"] = ["second", "first"]
        call["cut"].update(kept=[2, 1], recovery=[2, 1])
        with self.assertRaisesRegex(ValueError, "source order"):
            verify_cut(task, call, rule)

    def test_any_does_not_inherit_universal_deletion(self):
        task = dict(events=["a", "b"], rows=[[1], [1, 3]])
        rule = dict(reader=READERS[1])
        call = dict(status="generated", rule=rule, kept_events=["a"], answer=None,
                    cut=dict(kept=[1], recovery=[1, 1], unsatisfied=[]))
        with self.assertRaises(ValueError):
            verify_cut(task, call, rule)
        call.update(kept_events=["b"])
        call["cut"]["kept"] = [2]
        self.assertEqual(verify_cut(task, call, rule), (1, 4))

    @unittest.skipUnless(os.getenv("TDDE_OBSERVATION_TRANSFER") and os.getenv("TDDE_TRANSFER_CASE"),
                         "Reopened public support problems")
    def test_revised_program_with_independent_roots_and_its_removal(self):
        source = json.loads(Path(os.environ["TDDE_TRANSFER_CASE"]).read_bytes())
        data = json.loads(Path(os.environ["TDDE_OBSERVATION_TRANSFER"]).read_bytes())
        self.assertEqual(data["source"], canonical(source))
        tasks = [p for p in source["problems"] if p["use"] == "support"]
        packet = split(tasks)
        self.assertEqual(data["packet"], packet)
        result = data["result"]
        self.assertEqual(validate_transfer(packet, result), data["metrics"])
        borrowed = deepcopy(packet)
        borrowed["targets"][0]["game"] = packet["sources"][0]["game"]
        with self.assertRaises(ValueError):
            validate_transfer(borrowed, result)
        changed = deepcopy(result)
        changed["removed"] = changed["updated"]
        with self.assertRaises(ValueError):
            validate_transfer(packet, changed)
        for arm in ("updated", "after"):
            result[arm][0]["calls"][0]["rule"]["method"] = "stale"
        with self.assertRaises(ValueError):
            validate_transfer(packet, result)
