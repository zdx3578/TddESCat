from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

import numpy as np

from scripts.v21_ordered import net_edits
from scripts.v21_viewport_audit import (audit_prefix, composed_runs, endpoint_account, matching_runs, motion, original_domain,
                                        registered, strongest, transverse, verify_native, verify_settlement)
from tests.bench.v21_viewport_compare import partition


class TestRegistration(unittest.TestCase):
    def test_unobserved_cells_never_count_as_stable_or_as_hits(self):
        before = np.zeros((5, 4), dtype=np.uint8)
        task = dict(heading=dict(origin=[0, 1], step=[1, 0], output=[[0, 0, 4]]),
                    sweeps=[dict(axis=[0, 0, 1, 0, 4, 1, 2])])
        domain = dict(version=1, overlap=12, independent=5, rebound=0, unknown=3)
        proof = dict(mode="visible", shift=[0, 2], source=None, changes=[], domain=domain)
        t = dict(version=53, registration=proof, generation=dict(programs=task),
                 forecast=dict(edits=[[0, 1, 1, 0, 4]]))
        after = before.copy()
        after[1, 1:3] = [4, 5]
        result = endpoint_account(before, t, after)
        self.assertEqual(result["unknown"], dict(cells=3, changes=1))
        self.assertTrue(result["known"]["exact"])
        self.assertEqual(result["known"]["hits"], 1)
        self.assertEqual(result["independent"]["cells"], 5)
        self.assertFalse(result["whole"]["exact"])
        settled = dict(registration=dict(status="settled", original=0, revised=0, unresolved=0, domain=result))
        verify_settlement(t, settled, True, 4, after.tobytes(), prior=before.tobytes())
        result["unknown"]["changes"] = True
        with self.assertRaises(ValueError):
            verify_settlement(t, settled, True, 4, after.tobytes(), prior=before.tobytes())
        t["forecast"]["edits"].append([0, 2, 1, 0, 5])
        with self.assertRaises(ValueError):
            endpoint_account(before, t, after)
        t["forecast"]["edits"].pop()
        domain["unknown"] = 0
        with self.assertRaises(ValueError):
            endpoint_account(before, t, after)

    def test_crop_every_direction(self):
        x = np.arange(60, dtype=np.uint8).reshape(10, 6)
        for dx, dy in ((1, 0), (-2, 0), (0, -1), (0, 3)):
            z = np.roll(x, (dy, dx), axis=(0, 1))
            self.assertEqual(strongest(x, z), (dx, dy))
            _, _, common, q = registered(x, z, (dx, dy), True)
            self.assertTrue(common.all())
            self.assertEqual(q["classes"], x.size+q["lost"])
            self.assertEqual((q["common"], q["entered"]), (common.size, x.size-common.size))
        self.assertIsNone(strongest(x, x))
        with self.assertRaises(ValueError):
            registered(x, x, (0, 10), False)

    def test_termination_and_discontinuity(self):
        x = np.arange(60, dtype=np.uint8).reshape(10, 6)
        a, b = np.roll(x, 1, axis=0), np.roll(x, 2, axis=0)
        self.assertEqual(motion(x, [x, a, b, b], [0, 2]), dict(start=2, stop=3, shift=[0, 1]))
        self.assertFalse(matching_runs(x, [a, a, b], [0, 2]))
        c = np.roll(x, 3, axis=0)
        self.assertEqual(composed_runs(x, [a, c], [0, 3]),
                         [dict(start=1, stop=2, steps=[(0, 1), (0, 2)])])
        self.assertFalse(composed_runs(x, [a, a, c], [0, 3]))
        with self.assertRaises(ValueError):
            motion(x, [a, b, x, a, b], [0, 2])

    def test_partial_evidence(self):
        pose = dict(origin=[1, 4], step=[2, 0], mode="step", background=6,
                    output=[[0, 0, 1], [1, 1, 1]])
        f = np.zeros((9, 7), dtype=np.uint8)
        f[1:6, 3:5] = 6
        self.assertEqual(transverse(f, pose), [0, 3])
        self.assertEqual(transverse(f.T, dict(pose, origin=[4, 1], step=[0, 2])), [3, 0])
        f[6:8, 3:5] = 6
        self.assertIsNone(transverse(f, pose))
        f[6:8, 3:5] = 0
        f[0, 3:5] = 6
        self.assertIsNone(transverse(f, pose))
        self.assertIsNone(transverse(f, dict(pose, mode="held")))

    def test_partition_all_actual_not_only_successes(self):
        roles = partition(2, bytes([0, 1, 2, 3]), {(0, 2), (2, 0), (3, 4)}, {(3, 9)}, {(2, 0)}, [0, 1])
        self.assertEqual(set(roles), {"moved", "residual", "entering"})
        self.assertEqual(sum(c["actual"] for c in roles.values()), 3)
        self.assertEqual(roles["moved"]["prior"], 1)
        self.assertEqual(sum(c["correct"] for c in roles.values()), 0)

    def test_incomplete_certificate(self):
        with self.assertRaises(ValueError):
            verify_native(dict(native=None), True)
        with self.assertRaises(ValueError):
            verify_native(dict(native=dict(calls=1, queries=2, sent=5, received=5), visibility=[]), True)
        with self.assertRaises(ValueError):
            original_domain({"registration": None, "generation": {"ordered": {"status": "registered"}}},
                            None, None, set(), {})

    @unittest.skipUnless(os.getenv("TDDE_VIEW_CASE"), "needs Julia registration")
    def test_issued_diagram(self):
        fixture = json.loads(Path(os.environ["TDDE_VIEW_CASE"]).read_bytes())
        w = fixture["width"]

        def image(s):
            return np.frombuffer(bytes.fromhex(s), dtype=np.uint8).reshape(-1, w)

        t = fixture["ticket"]
        cmd = tuple(fixture["command"])
        before = image(fixture["previous"])
        frames = list(map(image, fixture["images"]))
        source = image(fixture["start"])
        cases = {"src": (cmd, source, frames)}
        final = {tuple(row[1:]) for row in t["forecast"]["edits"]}
        self.assertEqual(original_domain(t, before, cmd, final, cases), net_edits(before, image(fixture["localnet"])))
        slot = ("scope", 0, w, before.tobytes(), (), cmd)
        history = {"src": ((*slot[:3], source.tobytes(), (), cmd), [x.tobytes() for x in frames])}
        audit_prefix(t, history, slot, before.tobytes(), w, cmd)
        view = dict(t["registration"], course=None,
                    domain=dict(version=1, overlap=81, rebound=18, unknown=0, independent=0))
        signed = dict(t, registration=view, version=53)
        audit_prefix(signed, history, slot, before.tobytes(), w, cmd)
        result = endpoint_account(before, signed, frames[-1])
        self.assertTrue(result["rebound"]["exact"])
        self.assertEqual(result["whole"], result["known"])
        with self.assertRaises(ValueError):
            audit_prefix(signed, {}, slot, before.tobytes(), w, cmd)
        verify_settlement(t, fixture["settled"], True, w, frames[-1].tobytes())
        verify_settlement(t, {"registration": {"status": "boundary"}}, False, w, None)
        with self.assertRaises(ValueError):
            verify_settlement(t, fixture["settled"], False, w, None)
        with self.assertRaises(ValueError):
            original_domain(t, before, cmd, final, {})
        for field in ("run", "shift", "source", "mode", "changes", "visibility", "native", "windows"):
            edited = deepcopy(t)
            proof = edited["registration"]
            if field == "visibility":
                proof[field][-1]["residual"] += 1
            elif field == "windows":
                edited["generation"]["ordered"][field].pop()
            elif field == "run":
                proof[field]["stop"] += 1
            elif field == "native":
                proof[field] = {"calls": -1}
            else:
                proof[field] = {"shift": [0, 1], "changes": []}.get(field, "bad")
            with self.subTest(field=field), self.assertRaises(ValueError):
                original_domain(edited, before, cmd, final, cases)
