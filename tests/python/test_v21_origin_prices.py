"""Replay a price only after both independent windows have closed."""
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v14_public_validation import check_origin_pricing
from scripts.v19_source_capability import check_source_capability
from scripts.v21_origin_prices import OriginPrices


def replay(records, version=2):
    groups = ConfirmationGroups(a="a", b="b", x=None)
    total = Counter()
    for index, record in enumerate(records, 1):
        event = f"e{index}"
        groups[event] = "g1" if index == 11 else None if index == 12 else f"g{index}"
        refs = (["a"], ["a", "b"], ["a", "b", "x"], ["a", "b"], ["a", event])
        requests = [dict(query_ref=str(i), reads=reads) for i, reads in enumerate(refs)]
        decision = dict(source_capability_version=1, origin_derivations_version=version, effect_declarations=requests)
        check = dict(effect_query_checks=requests, event_ref=event, coverage=dict(confirmation_group=groups[event]),
                     source_independence=record)
        total.update(check_source_capability(1, groups, event, decision, check, derivations=version)["derivations"])
    return groups.origin_prices, total


class SourcePricing(unittest.TestCase):
    def test_session_must_match(self):
        configured = dict(max_ordinary_actions=20, measure_origin_prices=True)
        paid = dict(origin_derivations_version=2, frozen=False)
        check_origin_pricing(configured, paid)
        check_origin_pricing(configured, dict(paid, origin_derivations_version=3))
        check_origin_pricing({}, {})
        check_origin_pricing({}, dict(origin_derivations_version=1))
        for settings, session in (
                (configured, {}), ({}, paid), (configured, dict(paid, frozen=True)),
                (configured, dict(paid, origin_derivations_version=1)),
                (dict(configured, max_ordinary_actions=True), paid), (dict(configured, measure_origin_prices=1), paid),
                (dict(configured, frozen_evaluation=True), paid)):
            with self.assertRaises(ValueError):
                check_origin_pricing(settings, session)

    def test_incomparable_quotes_and_missing_sources(self):
        evidence = OriginPrices()
        machine = dict(machine="host", cpu="processor", julia="1.12", threads=1, optimization=0, word=64)
        evidence.start("a", machine)
        query = (("e", "s"), (1, 0), False, True)
        first = evidence.forecast(*query)
        self.assertEqual(first["probe"], "measure")
        self.assertEqual(evidence.forecast(*query)["probe"], "already_measured")
        evidence.closed[first["key"]] = dict(window=2, windows=2, direction="base")
        self.assertEqual(evidence.forecast(*query)["path"], "base")
        self.assertEqual(evidence.forecast(*query[:-1], False)["status"], "need_windows")
        evidence.start("b", dict(machine, threads=2))
        self.assertEqual(evidence.forecast(*query)["status"], "need_windows")
        evidence.start(None, machine)
        self.assertEqual(evidence.forecast(*query)["probe"], "dependent_group")
        evidence.start("c", machine)
        evidence.closed[first["key"]]["direction"] = "mixed"
        self.assertEqual(evidence.forecast(*query)["status"], "unstable")

    @unittest.skipUnless(os.environ.get("TDDE_ORIGIN_PRICES"), "Julia source cost windows required")
    def test_julia_call_stream_and_forgeries(self):
        records = json.loads(Path(os.environ["TDDE_ORIGIN_PRICES"]).read_text())
        self.assertEqual(len(records), 17)
        evidence, total = replay(records)
        self.assertEqual(len(evidence.groups), 15)
        self.assertEqual((total["calls"], total["controls"]), (68, 2 * total["paired"]))
        # Once a base route wins, a later request may encounter a cold
        # reuse plan for the first time. It must start its own series.
        self.assertEqual(sum(row["windows"] == 3 for row in evidence.closed.values()), 3)
        self.assertTrue(all(1 <= row["windows"] <= 3 for row in evidence.closed.values()))
        for index, keys, value in (
                (0, ("calls", 1, "estimate", "windows"), 2),
                (0, ("calls", 1, "estimate", "key"), "alias"),
                (0, ("calls", 1, "active", "checked"), [1]),
                (0, ("calls", 1, "estimate", "shape", "self"), True),
                (0, ("calls", 1, "monitor", "allocated"), -1),
                (0, ("calls", 1, "comparison", "removed", "by_slot"), [1, 0, 0]),
                (1, ("calls", 1, "comparison", "status"), "dependent_group"),
                (4, ("pricing", "closed", 0, "groups"), 9),
                (9, ("pricing", "closed", 0, "windows"), 9),
                (10, ("pricing", "eligible"), True),
                (11, ("pricing", "eligible"), True),
                (13, ("pricing", "machine", "threads"), 0),
                (16, ("pricing", "closed"), [])):
            altered = deepcopy(records)
            parent = altered[index]["derivations"]
            for key in keys[:-1]:
                parent = parent[key]
            parent[keys[-1]] = value
            with self.subTest(index=index, keys=keys), self.assertRaises(ValueError):
                replay(altered)

    @unittest.skipUnless(os.getenv("TDDE_ORIGIN_FORECASTS"), "Julia cost and confirmation order")
    def test_prices_issued_before_measuring_and_grading(self):
        data = json.loads(Path(os.environ["TDDE_ORIGIN_FORECASTS"]).read_bytes())
        evidence, total = replay(data, 3)
        self.assertEqual((len(evidence.groups), total["calls"]), (15, 68))
        issued = [g for r in data for g in r["derivations"]["pricing"]["graded"]]
        self.assertEqual(len(issued), total["paired"])
        self.assertTrue(any(g["status"] == "unknown" for g in issued))
        self.assertTrue(any("upper" in g for g in issued))
        with self.assertRaises(ValueError):
            replay(data, 2)
        for i, change in (
                (0, lambda d: d["pricing"]["graded"].pop()),
                (0, lambda d: d["pricing"]["graded"][0].update(status="supported")),
                (4, lambda d: d["pricing"]["closed"][0]["period"].update(windows=2)),
                (5, lambda d: d["calls"][1]["estimate"].update(forecast=None)),
                (5, lambda d: d["pricing"]["graded"][0].update(absolute_twice_ns=-1)),
                (5, lambda d: d["pricing"]["graded"][0].update(selected_twice_ns=-1)),
                (5, lambda d: d["calls"][1]["estimate"].update(margin_twice_ns=None)),
                (5, lambda d: d["calls"][1]["estimate"]["forecast"].update(estimator="other")),
                (9, lambda d: d["pricing"]["closed"][0]["period"].update(preference="wrong")),
                (12, lambda d: d["calls"][1]["estimate"].update(last=3)),
                (16, lambda d: d["pricing"]["closed"].pop())):
            altered = deepcopy(data)
            change(altered[i]["derivations"])
            with self.assertRaises(ValueError):
                replay(altered, 3)
