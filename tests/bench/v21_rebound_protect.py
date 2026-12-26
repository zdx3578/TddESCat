"""Learn a least-restrictive repair that preserves the local exact steps in each training fold."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v21_dimension_program import encode, identify, require
from tests.bench.v21_rebound_conditions import conditions, family_rows, guard_holds
from tests.bench.v21_state_cuts import StateCuts


def protective_rules(rows, solver, cache, diagrams):
    # A failed candidate on a step the incumbent already missed is not
    # evidence of losing an exact step. Still charge every erroneous write.
    relevant = [r for r in rows if r["success"] or r["protected"]]
    require(not any(r["protected"] and r["success"] for r in rows), "overlapping dispositions")
    guards, stats = conditions(relevant, solver, cache, diagrams)
    rankings = []
    for guard in guards:
        support = [r for r in rows if guard_holds(r["reads"], guard["when"].items())]
        require(not any(r["protected"] for r in support), "retracted a protected observation")
        repaired = [r for r in support if r["success"]]
        families = len({r["source"][1].split("-")[0] for r in repaired})
        utility = len(repaired) - (len(support)-len(repaired))
        if utility > 0:
            rank = (len(guard["when"]), -families, -utility)
            rankings.append((rank, guard))
    if not rankings:
        return [], stats
    best = min(x for x, _ in rankings)
    chosen = [g for rank, g in rankings if rank == best]
    stats.update(fitted=len(rankings), rank=best, protected=sum(r["protected"] for r in rows))
    return chosen, stats


def protect(directory, source, destination, gap, roots):
    basis = json.loads(source.read_text())
    cache, diagrams, folds = {}, {}, {}
    outcomes = Counter()
    with StateCuts(gap, roots, destination.with_suffix(".stderr")) as solver:
        for family, record in basis["folds"].items():
            rows = list(family_rows(directory, family, record["programs"]))
            guards, stats = protective_rules(rows, solver, cache, diagrams)
            folds[family] = dict(guards=guards, provenance=identify(rows), statistics=stats)
            outcomes.update([encode([g["when"] for g in guards])])
    print(outcomes, dict(solver.measure))
    data = dict(parameters=identify(basis), diagrams=diagrams, folds=folds, versions=solver.metadata["versions"])
    with destination.open("x") as stream:
        stream.write(encode(data)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("facts", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("roots")
    args = parser.parse_args()
    protect(args.facts, args.source, args.output, args.gap, args.roots)
