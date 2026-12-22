import json
import os
import unittest
from itertools import product
from pathlib import Path

from scripts.v21_click_domains import minimal_keys
from scripts.v21_operator_monitor import contact_residual
from scripts.v21_response_operator import Screen, forecast


def screen(n, *, altered=False):
    pixels = [[0]*24 for _ in range(10)]
    pixels[0] = [8]*n + [7]*(24-n)
    for x in (4, 8, 12):
        pixels[4][x] = 5
    for y in (3, 4, 5):
        pixels[y][17:20] = [5]*3
    if altered:
        pixels[7][14] = 9
    return Screen(pixels)


def predict(history, x=12, **options):
    return forecast(history, history[-1][0], history[-1][3], (6, x, 4), **options)


class TestClickDomains(unittest.TestCase):
    def setUp(self):
        self.paid = [(str(i), (6, 4*i, 4), screen(i-1), screen(i)) for i in (1, 2)]
        self.mixed = self.paid + [("3", (6, 18, 4), screen(2), screen(3, altered=True))]

    def test_agreement_and_removal(self):
        answer = predict(self.mixed, version=42)
        self.assertEqual(answer["status"], "forecast")
        self.assertEqual(answer["scope"], ["1", "2"])
        self.assertEqual(answer["domain"], dict(events=["1", "2", "3"], quiet=[True, True, False],
                                                reason="consistent", minimal=[[2], [3], [4], [5]],
                                                matches=[[1, 2]]*4))
        for prev in (predict(self.mixed, version=41), predict(self.mixed, version=42, domains=False),
                     predict(self.mixed, version=42, x=17)):
            self.assertEqual(prev["status"], "unseen")
        conflict = self.paid + [("3", (6, 4, 4), screen(2), screen(3, altered=True))]
        self.assertEqual(predict(conflict, version=42)["domain"]["reason"], "inseparable")

    def test_origin_bound_separations(self):
        conflict = self.paid + [("3", (6, 4, 4), screen(2), screen(3, altered=True))]
        sample = os.environ.get("TDDE_SEPARATION_CASE")
        cases = json.loads(Path(sample).read_bytes()) if sample else {}
        for name, rows, count in (("mixed", self.mixed, 4), ("ambiguous", conflict, 0)):
            rows = [(f"e{i}", k, a, b) for i, k, a, b in rows]
            domain = predict(rows, version=49)["domain"]
            proof = domain["separation"]
            self.assertEqual(proof["conflict"]["core"], [1, 3])
            self.assertEqual(len(proof["deletions"]), count)
            self.assertNotIn("separation", predict(rows, version=48)["domain"])
            if sample:
                self.assertEqual(domain, cases[name])

    def test_held_image_cannot_support_novel_form(self):
        held = self.paid + [("3", (6, 12, 4), screen(2), screen(2))]
        self.assertEqual(predict(held, 18, version=41)["status"], "forecast")
        p = predict(held, 18, version=42)
        self.assertEqual(p["status"], "unseen")
        self.assertEqual(p["domain"]["reason"], "new_form")

    def test_withdraw_only_domain_membership(self):
        before = predict(self.mixed, version=42)
        masked = predict(self.mixed, version=42, domain_excluded={"3"})
        self.assertEqual(masked["domain"]["reason"], "uniform")
        self.assertEqual(masked["domain"]["events"], ["1", "2"])
        self.assertEqual(before["parts"], masked["parts"])
        self.assertEqual(before["scope"], masked["scope"])
        self.assertEqual(predict(self.mixed, version=42), before)
        held = self.paid + [("3", (6, 12, 4), screen(2), screen(2))]
        self.assertEqual(predict(held, 18, version=42, domain_excluded={"3"})["domain"]["reason"], "uniform")
        self.assertEqual(predict(held, 18, version=42, domain_excluded={"future"})["domain"]["reason"], "new_form")
        self.assertEqual(predict(self.mixed, 18, version=42, domain_excluded={"3"}),
                         predict(self.mixed, 18, version=42))
        self.assertNotIn("domain", predict(self.mixed, version=42, domain_excluded={"1", "3"}))

    def test_writes_and_temporary_changes(self):
        clocks = predict(self.mixed, version=42)["parts"]
        a, b = self.paid[0][2:]
        self.assertEqual(contact_residual(a, b, clocks*2, 3), (0, 0))
        self.assertEqual(contact_residual(a, b, clocks, 4), (1, 0))
        b.phases = [dict(changes=2), dict(changes=1)]
        self.assertEqual(contact_residual(a, b, clocks, 3), (0, 2))

    def test_independent_alternative_explanations(self):
        rows = [(a, b, int(a != b), 0, 0) for a, b in product((0, 1), repeat=2)]
        self.assertEqual(minimal_keys(rows, [False, True, True, False]), [(0, 1), (2,)])
