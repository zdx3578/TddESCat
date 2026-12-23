from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_effect_invention import InventionAudit, digest, wire_hash
from scripts.v21_effect_transport import fibre, flow, reconstruct


class TransportTests(unittest.TestCase):
    def test_finite_flow_and_coincidences(self):
        self.assertEqual(fibre([[0, 1, 1]], [[1, 1, 0]], 1)["choices"], [[-2, 0], [-1, 0]])
        self.assertEqual(fibre([[1, 0], [0, 0]], [[0, 0], [0, 1]], 1)["choices"], [[1, 1]])
        self.assertEqual(fibre([[0, 1, 1, 0]], [[1, 0, 0, 1]], 1)["status"], "no_ray")
        self.assertEqual(fibre([[0, 1, 1]], [[0, 0, 1]], 1)["status"], "unbalanced")
        self.assertIsNone(flow({(0, 0), (1, 0)}, {(1, 0), (2, 0)}, (-1, 0)))
        with self.assertRaises(ValueError):
            flow(set(), set(), (0, 0))

    def test_negative_coverage_is_required(self):
        rows = [(None, None, [[0, 1, 1, 0]], [[[1, 1, 0, 0]]]),
                (None, None, [[0, 0, 1, 1]], [[[0, 1, 1, 0]]])]
        result = reconstruct(rows, 0, 0, 1, {})
        self.assertEqual(result["good"], [[-1, 0]])
        self.assertEqual(result["exclusions"], [dict(d=[-2, 0], conflict=2, actual=1, predicted=2, matched=1)])
        rows.append((None, None, [[0, 1, 0, 0]], [[[0, 1, 0, 0]]]))
        self.assertEqual(reconstruct(rows, None, 0, 1, {})["status"], "projection_conflict")

    def test_protocol_downgrade_and_unchecked_dispatch(self):
        session = dict(frozen=False, effect_invention_version=1, effect_transport_version=1,
                       confirmation_source_version=2)
        for bad in ({}, {"effect_transport_version": True}, {"effect_transport_version": 2}):
            with self.assertRaisesRegex(ValueError, "transport protocol"):
                InventionAudit().verify(session, bad, {}, {}, None, None)

    @unittest.skipUnless(os.getenv("TDDE_TRANSPORT"), "Needs public originals and a transport replay")
    def test_regenerate_from_receipts_after_resigning(self):
        from tests.bench.v21_effect_invention import review
        original, replay = os.environ["TDDE_TRANSPORT"].split(":")
        root = Path(original)
        run = json.loads(Path(replay).read_bytes())[0]
        self.assertGreater(review(root, run)["transport_used"], 0)
        for change in ("direction", "selection", "moment", "support"):
            edited = deepcopy(run)
            gen, image = next((g, i) for row in edited["rows"] for g in [row["judgment"]["generation"]]
                              for i in g["accepted"] if i["lowering"] == "transport_1")
            old = image["definition"]
            path = image["path"]
            proof = path["route"]["transport"]
            p = image["program"]
            if change == "direction":
                p["readers"][0]["direction"][0] += 1
            if change == "selection":
                r = p["readers"][0]
                r["orientation"] = "pull" if r["orientation"] == "scatter" else "scatter"
            if change == "moment":
                next(a["moment"] for a in proof["samples"] if a["moment"])[0] += 1
            if change == "support":
                proof["origins"].pop()
            path.pop("definition")
            path["definition"] = wire_hash(dict(**path, program=p))
            core = {k: image[k] for k in ("binding", "program", "interface", "lowering")}
            image["definition"] = digest(dict(**core, path=path["definition"]))
            next(a for a in gen["paths"] if a.get("definition") == old)["definition"] = image["definition"]
            with self.assertRaisesRegex(ValueError, "Wrong transport reconstruction|Changed program"):
                review(root, edited)
