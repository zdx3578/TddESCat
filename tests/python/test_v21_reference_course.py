from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

import numpy as np

from scripts.v21_ordered import net_edits
from scripts.v21_reference_course import origin, recount
from scripts.v21_viewport_audit import endpoint_account, frozen_layer, original_domain, verify_settlement


class ReferenceCourseTests(unittest.TestCase):
    def test_repeated_embedding_and_out_of_domain(self):
        image = np.ones((8, 8), dtype=np.uint8)
        with self.assertRaises(ValueError):
            origin(image, [[0, 0, 1]])
        with self.assertRaises(ValueError):
            origin(image, [[0, 0, 2]])
        image[3, 5] = 4
        self.assertEqual(origin(image, [[0, 0, 4]]), (5, 3))

    @unittest.skipUnless(os.getenv("TDDE_COURSE_CASE"), "needs native phase commitment")
    def test_native_course(self):
        fixture = json.loads(Path(os.environ["TDDE_COURSE_CASE"]).read_bytes())
        width = fixture["width"]

        def image(data):
            return np.frombuffer(bytes.fromhex(data), np.uint8).reshape(-1, width)

        command = tuple(fixture["command"])
        before = image(fixture["before"])
        examples = {k: (command, image(fixture["source"]), list(map(image, fixture[a])))
                    for k, a in (("seed", "brief"), ("loop", "full"))}
        ticket = fixture["ticket"]
        proof = ticket["registration"]
        target = {tuple(e[1:]) for e in ticket["forecast"]["edits"] if not e[0]}
        output = original_domain(ticket, before, command, target, examples)
        self.assertEqual(output, net_edits(before, image(fixture["localnet"])))
        raw = list(map(bytes.fromhex, fixture["actual"]))
        verify_settlement(ticket, fixture["settled"], True, width, raw[-1], prior=before.tobytes(), frames=raw)
        domain = dict(version=1, overlap=224, independent=0, rebound=0, unknown=96)
        signed = dict(ticket, version=53, registration=dict(proof, domain=domain))
        self.assertEqual(original_domain(signed, before, command, target, examples), output)
        result = endpoint_account(before, signed, image(fixture["actual"][-1]))
        self.assertEqual(result["unknown"], dict(cells=96, changes=96))
        self.assertTrue(result["known"]["exact"])
        self.assertFalse(result["whole"]["exact"])
        settled = deepcopy(fixture["settled"])
        settled["registration"]["domain"] = result
        verify_settlement(signed, settled, True, width, raw[-1], prior=before.tobytes(), frames=raw)
        t = ticket["generation"]
        metric = recount(before, list(map(image, fixture["actual"])), t["programs"]["heading"],
                         frozen_layer(before, t), proof["course"])
        self.assertEqual(metric["complete"], 5)
        self.assertEqual(metric["exact"], 5)
        self.assertTrue(metric["stopped"])
        missing = {"seed": examples["seed"]}
        with self.assertRaises(ValueError):
            original_domain(ticket, before, command, target, missing)
        for path, value in [(("duration",), 5), (("pulses", 0, 0, 2), 3),
                            (("loop", "tail"), 0), (("loop", "step", 1), -2),
                            (("loop", "syntax", 2, 0), "finish"), (("loop", "offsets", 1, 1), 3),
                            (("fixed", 0, 2), 251)]:
            change = deepcopy(ticket)
            at = change["registration"]["course"]
            for k in path[:-1]:
                at = at[k]
            at[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                original_domain(change, before, command, target, examples)
        tampered = deepcopy(fixture["settled"])
        tampered["registration"]["course"]["hits"] -= 1
        with self.assertRaises(ValueError):
            verify_settlement(ticket, tampered, True, width, raw[-1], prior=before.tobytes(), frames=raw)
