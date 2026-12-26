"""Require native exports, re-admit every service round and check the independent ranking."""
from copy import deepcopy
from pathlib import Path
import argparse
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python/src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests/python"))
from scripts.v21_source_routes import check_source_routes
from scripts.v22_operational import supplier_inventory
from tests.bench.v14_program_process import Fairness
from tests.bench.check_real_public import frozen_offer_ranking
from test_v21_dispatch_inventory import DispatchInventory
from test_v21_information_routes import InformationRoutes
from test_v21_source_routes import SourceRoutes


def previous(case):
    prior = Fairness()
    prior.remaining = dict.fromkeys(case["previous"])
    prior.round_number = case["number"]
    return prior


def verify(case):
    arb = case["arb"]
    supplier_inventory(arb)
    trace = check_source_routes(arb, previous(case), set(), enabled=True)
    actual = trace["actual"]
    candidates = [p for p in arb["candidates"] if p["ready"]]
    checked, _, _ = frozen_offer_ranking(candidates, set(arb["ranking_ready"]), arb["service_index"],
                                         priority=set(actual["priority"]), compatible=True, arbitration=arb,
                                         check_report=True)
    if checked != arb["choice"] or trace["contrasts"][0]["source"] != "operational":
        raise ValueError("relabelled winner")


def review(path):
    cases = json.loads(path.read_bytes())
    if len(cases) != 10:
        raise ValueError("missing supplier counterfactuals")
    for case in cases:
        verify(case)
    for change in (lambda a: a["candidates"][1].update(control=True),
                   lambda a: a["candidates"][1].update(operational_vote="wrong"),
                   lambda a: a["source_replay"]["contrasts"][0].update(removed=[1]),
                   lambda a: a["comparison"]["operational_experiment"].update(changed_command=False),
                   lambda a: a["candidates"][1]["operational_probe"].update(priority=[9]*7),
                   lambda a: a["ranking_ready"].pop(),
                   lambda a: a["source_replay"]["contrasts"][0]["restored"].update(action=dict(id=7))):
        case = deepcopy(cases[0])
        change(case["arb"])
        try:
            verify(case)
        except ValueError:
            continue
        raise ValueError("accepted a modified supplier or route")
    return dict(rounds=len(cases), faults=7)


def native_cases(directory):
    original = json.loads((directory/"round.json").read_bytes())
    live = json.loads((directory/"live-round.json").read_bytes())
    for legacy, case in zip(original, live, strict=True):
        verify(case)
        compared = deepcopy(case)
        del compared["arb"]["native_agenda"]
        if legacy != compared:
            raise ValueError("Frozen and native decisions differ")
    for key in ("votes", "ties", "order", "diagrams", "commands"):
        item = deepcopy(live[0])
        item["arb"]["native_agenda"][key] = []
        try:
            verify(item)
        except ValueError:
            continue
        raise ValueError("accepted a modified native order")
    return dict(matched=len(live), faults=5)


def prior_cases(directory):
    DispatchInventory.inventory = directory / "inventory.json"
    SourceRoutes.routes = directory / "sources.json"
    SourceRoutes.phases = directory / "phases.json"
    InformationRoutes.routes = directory / "information.json"
    loaded = unittest.defaultTestLoader
    suite = unittest.TestSuite(loaded.loadTestsFromTestCase(cls) for cls in (DispatchInventory, SourceRoutes, InformationRoutes))
    checked = unittest.TextTestRunner(verbosity=2).run(suite)
    if checked.skipped or not checked.wasSuccessful():
        raise ValueError("unchecked predecessor fixtures")
    return checked.testsRun


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--rounds", default="round.json")
    args = parser.parse_args()
    report = review(args.directory / args.rounds)
    print(json.dumps(dict(report, previous=prior_cases(args.directory), native=native_cases(args.directory))))
