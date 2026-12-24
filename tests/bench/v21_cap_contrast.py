"""Freeze both legal forecasts, then evaluate the paired target cells separately."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import subprocess
import tempfile

from v21_cap_routes import digest, encode, events, measured
from v21_cap_stream import require


def classify(options, *, menu=False):
    destination = options.output
    entry = Path(__file__)
    destination.mkdir(exist_ok=False, parents=True)
    with tempfile.TemporaryFile(mode="w+") as stream:
        for path in sorted(options.capture.glob("*.jsonl.gz")):
            encode(path, stream, include_issued=True)
        stream.seek(0)
        with (destination/"predictions.tsv").open("w") as result:
            subprocess.run([options.julia, "--startup-file=no", entry.with_suffix(".jl"), *(["--menu"] if menu else [])],
                           check=True, stdin=stream, stdout=result)
    with (destination/"predictions.tsv").open() as source, (destination/"kinds.txt").open("w") as result:
        subprocess.run([options.gap, "-l", options.gap_root, "-b", "-q", "-r", "-A",
                        "--quitonbreak", "--alwaystrace", entry.with_suffix(".g")],
                       stdin=source, stdout=result, check=True)


def audit(capture, trials, destination):
    buckets = defaultdict(Counter)
    cases = defaultdict(Counter)
    forecast = defaultdict(list)
    with (destination/"predictions.tsv").open() as stream, (destination/"kinds.txt").open() as kinds:
        for row, kind in zip(csv.reader(stream,delimiter="\t"),kinds,strict=True):
            source,step,*values = row
            values = list(map(int,values))
            alternate = values[-1]
            expected = "unknown" if alternate==-1 else "shared" if alternate==values[-2] else "distinct"
            require(expected==kind.strip(), "CAP conflict classification mismatch")
            forecast[source,int(step)].append((values, expected))
    totals = Counter()
    manifest = json.loads((trials/"summary.json").read_bytes())
    for game,info in manifest["games"].items():
        if not info["counts"].get("paired"):
            continue
        archive = trials/(game+".jsonl.gz")
        file = capture / archive.name
        paired = events(archive)
        start = next(paired)
        require(digest(archive)==info["sha256"] and start["source_sha256"]==digest(file), "history mismatch")
        prior = command = None
        for event in events(file):
            if event["kind"]=="dispatch":
                command = event["value"]
            if event["kind"]!="receipt":
                continue
            previous, prior = prior, event["value"]
            dispatched, command = command, None
            if not dispatched or max(dispatched["action"][1:])<0:
                continue
            targets = [edit for edit in dispatched["forecast"]["edits"] if edit[0]==0]
            if not targets:
                continue
            commit, result = next(paired), next(paired)
            step = event["number"]
            require(commit["targets"]==targets and commit["step"]==step==result["step"]
                    and commit["selected"]==dispatched["action"],"nonmatching frozen target")
            if commit["match"] is None:
                continue
            rows = forecast.pop((game,step))
            alternate = dict(result["header"],frame=result["frame"])
            selected = commit["selected"]
            other = commit["match"]["alternative"]
            require(len(rows)==len(targets) and result["command"]==other, "action pair mismatch")
            for (values,kind), target in zip(rows,targets,strict=True):
                require(values[:-1]==selected+other+target[1:], "unmatched paired query")
            if measured(previous,prior,selected,targets) is None or measured(previous,alternate,other,targets) is None:
                totals["boundary"] += 1
                continue
            outcomes = []
            for (values,kind), target in zip(rows,targets,strict=True):
                _,column,vertical,initial,after = target
                require(previous["frame"][-1][vertical][column]==initial!=after, "not a write")
                observed = prior["frame"][-1][vertical][column] == after
                twin = alternate["frame"][-1][vertical][column] == after
                outcome = ("both" if twin else "selected_only") if observed else ("other_only" if twin else "neither")
                buckets[kind][outcome] += 1
                outcomes.append((kind,outcome))
            totals["comparable"] += 1
            has_contrast = any(kind=="distinct" for kind,_ in outcomes)
            cases["contains_distinct" if has_contrast else "no_distinct"][result["status"]] += 1
        require(next(paired,None) is None, "unread pair")
    require(not forecast and totals["comparable"]==manifest["counts"]["comparable"]
            and sum(sum(row.values()) for row in buckets.values())==manifest["counts"]["target_cells"],
            "incomplete pairs")
    answer=dict(cells=buckets, steps=cases, counts=totals,
                files={name:digest(destination/name) for name in ("predictions.tsv","kinds.txt")})
    (destination/"contrast.json").write_text(json.dumps(answer,indent=2)+"\n")
    print(json.dumps(answer,indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ("julia", "gap", "gap-root", "capture", "trials", "output"):
        parser.add_argument("--"+field,type=Path,required=True)
    options=parser.parse_args()
    classify(options)
    audit(options.capture,options.trials,options.output)
