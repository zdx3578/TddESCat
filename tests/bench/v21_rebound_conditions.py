"""Generate minimal guarded extensions from missing and contradicted source writes."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from scripts.v21_dimension_program import encode, identify, require
from scripts.v21_effect_frontier import Frontier
from tests.bench.v21_state_cuts import StateCuts


def fit(solver, cache, diagrams, atoms):
    """A difference set is one disjunction of sufficient distinguishing inputs."""
    columns = sorted(set().union(*atoms))
    code = [sorted(a) for a in atoms]
    fingerprint = identify(code)
    if fingerprint not in cache:
        edges = [(0, j+1) for j in range(len(atoms))]
        vectors = [[1] + [1 + int(k in row) for row in atoms] for k in columns]
        picks, unresolved, work = solver.solve(edges, vectors, [1]*len(columns), 1 << len(columns))
        require(not unresolved and work["verified"], "uncertified separating condition")
        selected = [columns[i] for i in picks]
        diagrams[fingerprint] = dict(differences=code, dimensions=selected)
        cache[fingerprint] = selected
    return cache[fingerprint], fingerprint


def conditions(rows, solver, cache, diagrams):
    good, bad = defaultdict(list), defaultdict(list)
    index = Frontier()
    for row in rows:
        key = tuple(sorted(row["reads"].items()))
        target = good if row["success"] else bad
        target[key].append(tuple(row["source"]))
    for key in sorted(bad):
        index.put(key, dict(key))
    learned, conflicts = {}, 0
    for key in sorted(good):
        if key in bad:
            conflicts += 1
            continue
        witnesses = sorted(index.query(dict(key)), key=lambda x: x.different)
        if not witnesses:
            continue
        chosen, problem = fit(solver, cache, diagrams, [set(x.different) for x in witnesses])
        guard = tuple((k, v) for k, v in key if k in chosen)
        if guard in learned:
            continue
        require(not any(guard_holds(dict(x), guard) for x in bad), "counterexample escaped")
        basis = [min(good[key])]
        for entry in witnesses:
            # All tied labels remain reconstructible from the original records.
            basis.append(min(min(bad[k]) for k in index.witnesses(entry.records)))
        examples = [r for x in good if guard_holds(dict(x), guard) for r in good[x]]
        learned[guard] = dict(when=dict(guard), proof=problem, witnesses=sorted(set(basis)),
                              matches=len(examples), families=len({r[1].split("-")[0] for r in examples}))
    optimal = [v for k, v in learned.items() if not any(set(other) < set(k) for other in learned)]
    return sorted(optimal, key=lambda v: encode(v["when"])), dict(good=len(good), bad=len(bad), conflicts=conflicts,
                                                                  work=index.work)


def guard_holds(row, conditions):
    return all(row[k] == value for k, value in conditions)


def family_rows(directory, family, programs):
    parameters = {(p["bindings"]["old_port"], p["bindings"]["new_port"]): p["bindings"]["quarter_turns"]
                  for p in programs}
    for path in sorted(directory.glob("*.jsonl.gz")):
        with gzip.open(path) as stream:
            for line in stream:
                row = json.loads(line)
                if row["source"][1].split("-")[0] == family:
                    continue
                if parameters.get(tuple(row["role"])) == row["power"]:
                    yield row


def compile_all(directory, source, destination, gap, roots):
    basis = json.loads(source.read_text())
    cache, diagrams, folds = {}, {}, {}
    counts = Counter()
    with StateCuts(gap, roots, destination.with_suffix(".stderr")) as solver:
        for family, record in basis["folds"].items():
            rows = list(family_rows(directory, family, record["programs"]))
            guards, stats = conditions(rows, solver, cache, diagrams)
            folds[family] = dict(guards=guards, provenance=identify(rows), statistics=stats)
            counts.update([len(guards)])
            print(family, len(rows), len(guards), stats["conflicts"], flush=True)
    print(counts, dict(solver.measure))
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
    compile_all(args.facts, args.source, args.output, args.gap, args.roots)
