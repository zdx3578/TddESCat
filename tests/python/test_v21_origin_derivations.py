"""Reject changed programs, mixed epochs, missing controls and invented reads."""
from copy import deepcopy
import unittest

from scripts.v19_source_capability import _STEPS
from scripts.v21_origin_derivations import checked_calls, library


def price():
    return dict(allocated=24, elapsed_ns=8)


def arm(reason, owners):
    return dict(frozen=dict(reason=reason, path="reuse" if any(owners) else "base",
                            raw=owners.count(0), verification=2),
                by_slot=owners, checked=[1, 2], **price())


def origin_record():
    steps = deepcopy(_STEPS)
    first = dict(slot=1, prefix=[0, 0], selection=price(), active=arm("no_prior", [0, 0]),
                 comparison=dict(status="no_earlier_read"), maintenance=price())
    controls = dict(status="same_witness", passive=arm("observe_only", [0, 0]),
                    removed=arm("no_prior", [0, 0]), passive_lookup=price(), removed_lookup=price())
    second = dict(slot=2, prefix=[1, 0], selection=price(), active=arm("fewer_source_reads", [1, 0]),
                  comparison=controls, maintenance=price())
    return dict(event="now", proofs=[dict(reads=["x"]), dict(reads=["y"])],
                steps=[], derivations=dict(library(steps), calls=[first, second]), execution_ns=180)


class OriginRouting(unittest.TestCase):
    def setUp(self):
        self.record = origin_record()

    def test_held_cache_has_separate_read_and_verification_cost(self):
        self.assertEqual(dict(calls=2, raw=3, verification=4, paired=1, reused=1, primary_ns=48, controls_ns=32),
                         checked_calls(self.record, _STEPS))

    def test_unknown_is_not_free(self):
        for path, value in (
                (["derivations", "base", "frontier", 2, "missing"], []),
                (["derivations", "reuse", "steps", 0, "name"], "lookup"),
                (["derivations", "calls", 1, "prefix"], [1, 1]),
                (["derivations", "calls", 1, "active", "checked"], [2, 1]),
                (["derivations", "calls", 1, "comparison", "passive", "frozen", "raw"], 1),
                (["derivations", "calls", 1, "comparison", "removed", "by_slot"], [1, 0]),
                (["derivations", "calls", 1, "active", "allocated"], True),
                (["derivations", "calls", 1, "maintenance", "elapsed_ns"], -1),
                (["execution_ns"], 79), (["proofs", 1, "reads"], ["x"])):
            record = deepcopy(self.record)
            item = record
            for key in path[:-1]:
                item = item[key]
            item[path[-1]] = value
            with self.assertRaises(ValueError):
                checked_calls(record, _STEPS)
