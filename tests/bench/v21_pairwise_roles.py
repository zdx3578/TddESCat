"""Measure cross-game role matches on relation programs generated from local prefixes."""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import argparse
import json

from v21_pairwise_effects import (AbstractRelation, SetProgram, FIELDS, measure,
                                  require, resolve, run_game)
from v21_pairwise_transfer import source_candidates


def describe_roles(program, guard):
    roles = {}
    values = []

    def bind(unit, value):
        if value is None:
            return (unit,"absent")
        # The same value of one sort must keep the same substitution everywhere.
        key = (unit,value)
        if key not in roles:
            roles[key] = len(values)
            values.append(value)
        return (unit,roles[key])

    structure = [type(program).__name__,bind("value",program.old),
                 bind("value",program.output),bind("value",program.source)]
    if isinstance(program,AbstractRelation) or program.source is not None:
        structure.extend((bind("column_difference",program.dx),bind("row_difference",program.dy)))
    for field,value in guard:
        unit = ("command","column","row","value","command")[field]
        if unit=="command" and value==6:
            unit = "click"
        structure.append((FIELDS[field],bind(unit,value)))
    return tuple(structure), tuple(values)


def match_target(path, library):
    index = defaultdict(set)
    for (program,guard), sources in library.items():
        if sources-{path.stem}:
            structure, values = describe_roles(program,guard)
            index[structure].add(values)
    cache = {}
    distance_counts = Counter()
    meters = defaultdict(Counter)
    labels = ("same_literals","one_change_at_most","compatible_structure","all_local_relations")
    example = {}

    def restrict(event):
        selected = {name:[] for name in labels}
        for program,guard,origin,writes in event.offered:
            if not isinstance(program,(SetProgram,AbstractRelation)):
                continue
            key = program,guard
            if key not in cache:
                structure, bindings = describe_roles(program,guard)
                smallest = min(((sum(first!=second for first,second in zip(values,bindings,strict=True)),
                                 values) for values in index.get(structure,())), default=None)
                cache[key] = smallest
            smallest = cache[key]
            selected["all_local_relations"].append(writes)
            if smallest is None:
                distance_counts["incompatible"] += 1
                continue
            distance, values = smallest
            distance_counts[str(distance)] += 1
            selected["compatible_structure"].append(writes)
            if distance <= 1:
                selected["one_change_at_most"].append(writes)
            if distance == 0:
                selected["same_literals"].append(writes)
            if distance == 1 and not example:
                structure, bindings = describe_roles(program,guard)
                example.update(step=event.number,local_pair=origin[:2],structure=structure,
                               foreign_values=values,local_values=bindings)
        event.filtered_relations = {name:resolve(groups) for name,groups in selected.items()}

    def score(event):
        for name,(writes,conflicts) in event.filtered_relations.items():
            measure(meters[name],writes,conflicts,event)
        del event.filtered_relations

    result = run_game(path,before_return=restrict,after_return=score)
    return dict(offers=distance_counts,scores=meters,example=example,original=result["scores"]["all"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("results",type=Path)
    parser.add_argument("report",type=Path)
    parser.add_argument("--workers",type=int,default=1)
    options = parser.parse_args()
    paths = sorted(options.source.glob("replay-*.js"))
    require(len(paths)>1,"multiple independent recordings required")
    library = defaultdict(set)
    stored = {}
    with ProcessPoolExecutor(max_workers=options.workers) as executor:
        for stem,entries,recomputed in executor.map(source_candidates,paths):
            stored[stem] = json.loads((options.results/(stem[7:]+".json")).read_text())
            require(json.loads(json.dumps(recomputed))==stored[stem],"source mismatch")
            for entry in entries:
                library[entry].add(stem)
        games = {}
        for path,record in zip(paths,executor.map(match_target,paths,[library]*len(paths)),strict=True):
            require(record["original"]==stored[path.stem]["scores"]["all"],"forecast mismatch")
            games[path.stem[7:]] = record
    totals = defaultdict(Counter)
    offers = Counter()
    for record in games.values():
        offers.update(record["offers"])
        for name,score in record["scores"].items():
            totals[name].update(score)
    options.report.write_text(json.dumps(dict(offers=offers,totals=totals,games=games),
                                         sort_keys=True,indent=2)+"\n")
    print(dict(totals))


if __name__ == "__main__":
    main()
