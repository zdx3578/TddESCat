"""Freeze extra ordinary commands for the fixed goal before reading any intervention evidence."""

import argparse
from collections import Counter
from pathlib import Path

from tests.bench import v21_control_extensions_terms as terms
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import digest, require, save
from tests.bench.v21_control_residual_issue import AGENDA, PUBLIC
from tests.bench.v21_target_control_terms import Ledger


def openings(public, frozen):
    require(digest(public) == PUBLIC and digest(frozen/"frozen.json") == AGENDA, "wrong original series")
    header = read(frozen/"frozen.json")
    agenda = frozen/"agenda.jsonl.gz"
    require(digest(agenda) == header["files"][agenda.name], "changed original choices")
    ledger = Ledger()
    for q, plan in zip(records(public), records(agenda), strict=True):
        ledger.advance(q)
        require(all(q[k] == plan[k] for k in ("stream", "step", "game", "prefix")), "moved fixed question")
        fixed = [a for a in plan["answers"] if a["kind"] == "fixed"]
        require(len(fixed) == int(bool(q["target"])) and (not fixed or fixed[0]["target"] == stamp(q["target"])),
                "wrong original goal")
        yield q, ledger, (fixed[0] if fixed else None)


def sources():
    paths = (Path(__file__), Path(terms.__file__), Path(__file__).with_name("v21_target_control_terms.py"))
    return {f.name: digest(f) for f in paths}


def export(public, frozen, output):
    output.mkdir(parents=True)
    data = output/"points.jsonl.gz"
    costs = Counter()
    with writer(data) as emit:
        for q, ledger, fixed in openings(public, frozen):
            points, expense = terms.generate(q, fixed, ledger)
            emit(dict(game=q["game"], step=q["step"], prefix=q["prefix"], target=stamp(q["target"]),
                      prior=fixed["command"] if fixed else None, points=points, costs=expense))
            costs.update(expense)
            costs.update(openings=1, queried=bool(points), fixed=bool(fixed))
    save(output/"registered.json", dict(agenda=AGENDA, public=PUBLIC, source=sources(),
                                       ledger=digest(data), costs=costs))
    print(digest(output/"registered.json"), costs)


def public_points(root):
    name = root/"points.jsonl.gz"
    seal = read(root/"registered.json")
    require(seal["source"] == sources() and seal["public"] == PUBLIC and seal["agenda"] == AGENDA
            and seal["ledger"] == digest(name), "different registered contacts")
    return records(name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("public", "frozen", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    export(args.public, args.frozen, args.output)
