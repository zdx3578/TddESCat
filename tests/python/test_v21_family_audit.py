import unittest
from copy import deepcopy

import numpy as np

from scripts.v21_family_audit import centre, check_family


class FamilyProofTests(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((23, 31), dtype=np.uint8)
        self.proof = dict(
            version=1, size=[23, 31], observed=[2, 1], selected=1, updated=1,
            points=[[-1, -1], [1, 1]], hubs=[[1, 0], [0, -1]], interior=5,
            anchors=[[5, 7], [15, 7], [6, 16], [21, 16]], tags=[9, 9, 3, 3],
            programs=["lower_mean", "bounds_centre"], previous=[10, 7], result=[12, 7],
            links=[[11, 7, 13, 7, 9], [10, 6, 12, 6, 9], [10, 7, 12, 7, 5]],
            conditions=[],
        )
        self.claim = dict(status="issued", reads=["1", "3"], support=["1", "3"],
                          counterexamples=["3"], edits=[])
        self.exterior = dict(sources=["1", "3"], mode="move", family=self.proof)

    def verify(self, command=(6, 9, 7), version=43, **replace):
        trace = deepcopy(self.exterior)
        trace["family"].update(replace)
        check_family(version, self.claim, trace, command, self.frame)

    def test_relation_integrity(self):
        self.verify()
        for key, value in (
            ("size", [31, 23]), ("version", True), ("tags", [9, 3, 3, 3]),
            ("programs", ["lower_mean", "median_site"]), ("programs", ["unknown"]),
            ("result", [13, 7]), ("links", self.proof["links"][:-1]),
            ("selected", True), ("updated", 2), ("observed", [2, 0]),
            ("links", self.proof["links"] + self.proof["links"][:1]),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_family(43, self.claim, dict(self.exterior, family=dict(self.proof, **{key: value})),
                             (6, 9, 7), self.frame)
        with self.assertRaises(ValueError):
            self.verify(version=42)
        self.claim["reads"] = ["1"]
        with self.assertRaises(ValueError):
            self.verify()

    def test_holds_and_selection(self):
        self.proof.update(links=[], result=[10, 7])
        self.exterior.update(mode="hold")
        self.verify((6, 4, 8))
        with self.assertRaises(ValueError):
            self.verify()
        self.verify(conditions=[["point", 4, "3"]])
        with self.assertRaises(ValueError):
            self.verify(conditions=[["point", 4, "future"]])
        self.exterior.update(mode="switch")
        self.verify((6, 6, 16), updated=3)
        with self.assertRaises(ValueError):
            self.verify((6, 6, 16), updated=4)

    def test_axis_conventions(self):
        sites = [(0, 1), (3, 4), (6, 5), (9, 8)]
        self.assertEqual(centre("upper_mean", sites), (5, 5))
        self.assertEqual(centre("median_site", sites), (3, 4))
        self.assertEqual(centre("nearest_mean", sites), (4, 4))
        with self.assertRaises(ValueError):
            centre("nearest_mean", [])


class CohortTests(unittest.TestCase):
    def test_column_scope(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from tests.bench.v21_development_replay import compare_columns

        with TemporaryDirectory() as d:
            a, b = Path(d) / "prior", Path(d) / "later"
            data = "capture\tstep\tprior\tgenerated\nx\t1\told\thold\n"
            a.write_text(data)
            b.write_text(data.replace("hold", "unknown"))
            self.assertEqual(compare_columns(a, b), {"x": 1})
            for row in (data.replace("old\t", "new\t"), data + "x\t2\told\thold\n", ""):
                b.write_text(row)
                with self.assertRaises(ValueError):
                    compare_columns(a, b)

    def test_independent_issued_forecast(self):
        from tests.bench.v21_development_replay import match_issue

        frame = np.arange(6, dtype=np.uint8).reshape(2, 3)
        order = dict(version="1", status="direct", unknown="none", count="1", windows="1,0,1,2",
                     sources="1", counterexamples="")
        details = dict(version=1, status="direct", unknown="none", count=1, windows=[[[1, 0, 1, 2]]],
                       sources=["1"], counterexamples=[])
        command = [2, -1, -1]
        forecast = dict(command=command, edits=[[0, 1, 0, 1, 2]], expects_empty=False)
        ticket = dict(generation=dict(ordered=details, programs={}), forecast=forecast)
        row = dict(ticket=ticket, command=command, shape=[2, 3], screen=frame.tobytes(order="F").hex())
        endpoint = dict(generated="1,0,1,2")
        self.assertEqual(match_issue(row, endpoint, order, frame, command), "other")
        for check in (dict(row, command=[3, -1, -1]), dict(row, screen=frame.tobytes().hex())):
            with self.assertRaises(ValueError):
                match_issue(check, endpoint, order, frame, command)
        with self.assertRaises(ValueError):
            match_issue(row, endpoint, dict(order, sources="4"), frame, command)
        with self.assertRaises(ValueError):
            match_issue(row, dict(generated="hold"), order, frame, command)
