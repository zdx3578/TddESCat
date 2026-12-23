import unittest
from copy import deepcopy

from tests.bench.v21_member_view import paired


class ProjectionPair(unittest.TestCase):
    def test_require_real_reverse_and_identical_reader_work(self):
        call = dict(result=dict(verdict="unknown_truth", witness=None), work=dict(probes=7))
        row = dict(event="e3", stage="withdraw", request="r", ordinal=1, phase="cold",
                   projected_first=False, rights=["links"], features=[True], target=4,
                   verdict="unknown_truth", witness=None, direct=call, pull=deepcopy(call))
        standard = dict(reverse=False, rows=[row])
        reverse = dict(reverse=True, rows=[deepcopy(row)])
        reverse["rows"][0]["projected_first"] = True
        paired(standard, reverse)
        for change in (dict(phase="retained"), dict(projected_first=False), dict(rights=[]), dict(witness="w"),
                       dict(pull=dict(call, work=dict(probes=6))), dict(direct=dict(call, result={})),
                       dict(ordinal=2), dict(event="e4")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                paired(standard, dict(reverse=True, rows=[dict(reverse["rows"][0], **change)]))
        with self.assertRaises(ValueError):
            paired(standard, dict(reverse=True, rows=[]))
        with self.assertRaises(ValueError):
            paired(standard, standard)
