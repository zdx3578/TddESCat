"""Reread every guard payment with one labelled output withheld from its recipient."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
from time import perf_counter

from scripts.v22_guard_blind import SealedGuards, stamp
from scripts.v22_operational import digest, require
from tests.bench.v22_guard_feedback import Delivery
from tests.bench.v22_guard_occurrences import legacy, line, menu
from tests.bench.v22_guard_results import FROZEN


def measure(observer, adapter, row, raw, output, batch):
    case = row["game"].split("-")[0]
    previous = batch.cases[case]
    source = batch.folder/(case+".jsonl.gz")
    require(stamp(source) == previous["trace"], "changed prior guard audit")
    path = output/source.name
    first = perf_counter()
    with gzip.open(source, "rb") as expected, path.open("xb") as records, \
            gzip.GzipFile(filename="", fileobj=records, mode="wb", mtime=0, compresslevel=3) as trace:
        def save(actual):
            require(expected.readline() == line(actual), "a withheld outcome leaked into the control arm")
            trace.write(line(observer.extra))
        identity = adapter(row, raw, observer, save)
        require(not expected.read(1), "incomplete guard replay")
    require(stamp(source) == previous["trace"] and dict(**identity, **observer.finish(),
            trace=previous["trace"]) == previous, "changed counts or interrupted study")
    result = dict(game=case, cohort=batch.expected, control=previous["trace"], trace=stamp(path),
                  actions=len(observer.seen), **observer.detail())
    (output/(case+".json")).write_bytes(line(result))
    print(line(dict(game=case, seconds=round(perf_counter()-first, 3), actions=result["actions"],
                    peak_kib=getrusage(RUSAGE_SELF).ru_maxrss, size=path.stat().st_size,
                    strict=sum(r["strict"] for r in result["effects"].values()))).decode().strip(), flush=True)
    return result


def run(root, controls, output, kind, manifest, select):
    batch = SealedGuards(controls, FROZEN[kind])
    if kind == "ordinary":
        from tests.bench.v22_guard_ordinary import ordinary
        require(manifest and manifest.is_file(), "original receipt list required")
        adapter = ordinary
        rows = json.loads(manifest.read_bytes())["cases"]
    elif kind == "legacy":
        from tests.bench.v22_phase_holdout import enrollment
        adapter = legacy
        rows = [row for row in enrollment()["cases"] if row["case"] == "legacy"]
    else:
        from tests.bench.v22_phase_menu_withdrawal import STUDY_RESULT, RESULT_STAMP
        require(stamp(STUDY_RESULT) == RESULT_STAMP, "changed active-trial source")
        adapter = menu
        rows = json.loads(STUDY_RESULT.read_bytes())["cases"]
    require([r["game"].split("-")[0] for r in rows] == list(batch.cases), "changed experiment order")
    if select:
        rows = [r for r in rows if r["game"].split("-")[0] in select]
        require(len(rows) == len(select), "missing selection")
    output.mkdir(parents=True)
    results = [measure(Delivery(), adapter, row, root, output, batch) for row in rows]
    summary = dict(case=kind, cohort=batch.expected, games=[r["game"] for r in results], selected=bool(select),
                   commitments=digest(results), actions=sum(r["actions"] for r in results),
                   published=sum(r["published"] for r in results))
    for key in ("effects", "unanswered"):
        task = defaultdict(Counter)
        for r in results:
            for k, v in r[key].items():
                task[k].update(v)
        summary[key] = task
    (output/"summary.json").write_bytes(line(summary))
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("kind", choices=list(FROZEN))
    cli.add_argument("raw", type=Path)
    cli.add_argument("controls", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--manifest", type=Path)
    cli.add_argument("--select", nargs="+")
    opts = cli.parse_args()
    run(opts.raw, opts.controls, opts.output, opts.kind, opts.manifest, opts.select)
