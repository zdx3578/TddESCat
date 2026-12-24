"""Transfer unmodified read/write relations without allowing a target's own rules."""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import argparse
import json

from v21_pairwise_effects import (AbstractRelation, Input, SetProgram, episodes, fits,
                                  guard_allows, measure, require, resolve, run_game)


def source_candidates(path):
    successful, incorrect = set(), set()

    def collect(event):
        for program, guard, origin, writes in event.offered:
            if not isinstance(program, (SetProgram, AbstractRelation)):
                continue
            entry = (program,guard)
            if fits(event,writes):
                successful.add(entry)
            else:
                incorrect.add(entry)

    result = run_game(path,after_return=collect)
    return path.stem, successful-incorrect, result


def transfer(path, library):
    # No test-game occurrence can contribute a program to either collection.
    pool = {entry for entry,sources in library.items() if sources-{path.stem}}
    shared = {entry for entry,sources in library.items() if len(sources-{path.stem}) >= 2}
    retired = set()
    scores = defaultdict(Counter)
    previous = None
    for item in episodes(path):
        if item[0] == "prepare":
            _, number, restart, old, width, height, command = item
            if restart:
                previous = None
                retired.clear()
            if not 1 <= command[0] <= 6:
                continue
            event = Input(number,old,width,height,command,previous)
            issued = {}
            for entry in pool:
                program,guard = entry
                if guard_allows(guard,event):
                    writes = program.apply(event)
                    if writes is not None:
                        issued[entry] = writes
            frozen = {
                "unchanged": resolve(issued.values()),
                "multiple_sources": resolve(writes for entry,writes in issued.items() if entry in shared),
                "retire_on_error": resolve(writes for entry,writes in issued.items() if entry not in retired)
            }
            continue
        _, reason, new = item
        if reason != "ordinary":
            previous = None
            retired.clear()
            continue
        event.new = new
        event.changed = [index for index, value in enumerate(new) if old[index]!=value]
        for name,(writes,conflicts) in frozen.items():
            measure(scores[name],writes,conflicts,event)
        retired.update(entry for entry,writes in issued.items() if not fits(event,writes))
        previous = command[0]
    return dict(available=len(pool),multiple_source_rules=len(shared),scores=dict(scores))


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
    sources = {}
    with ProcessPoolExecutor(max_workers=options.workers) as executor:
        for stem,entries,recomputed in executor.map(source_candidates,paths):
            stored = json.loads((options.results/(stem[7:]+".json")).read_text())
            require(json.loads(json.dumps(recomputed))==stored, "source replay mismatch "+stem)
            sources[stem[7:]]=len(entries)
            for entry in entries:
                library[entry].add(stem)
            print("source",stem,len(entries),flush=True)
        results = {}
        for path,record in zip(paths,executor.map(transfer,paths,[library]*len(paths)),strict=True):
            results[path.stem[7:]]=record
            print("target",path.stem,record["scores"]["unchanged"]["exact"],flush=True)
    totals = defaultdict(Counter)
    for record in results.values():
        for name,score in record["scores"].items():
            totals[name].update(score)
    report = dict(source_counts=sources,distinct=len(library),
                  occurrences=Counter(map(len,library.values())),games=results,totals=totals)
    options.report.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(dict(totals))


if __name__ == "__main__":
    main()
