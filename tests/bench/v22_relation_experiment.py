"""Reproduce from the source checkout. Run as a module; no env configuration."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys

from tests.bench.v22_relation_replay import BATCHES, ROOT, digest, pack, require


def join(folder):
    def key(record):
        return (record["batch"], record["game"], record["event"], record["frame"],
                tuple(record["command"]), record["color"])
    def read(name):
        return json.loads((folder / name).read_bytes())
    first, second = read("review.json"), read("partial-results.json")
    problems = {key(row):row for row in map(json.loads, (folder/"challenges.jsonl").read_text().splitlines())}
    totals, comparisons, cases = Counter(), Counter(), []
    for batch in BATCHES:
        totals.update(first["batches"][batch]["stats"])
        for row in map(json.loads, (folder/(batch + ".partial")).read_text().splitlines()):
            if key(row) not in problems:
                continue
            record = problems.pop(key(row))
            prior = row["answer"]
            current = row["active"]["answer"]
            if current is None and prior is None and record["scores"]["law"] is None:
                continue
            cases.append(dict(batch=batch, game=row["game"], event=row["event"], fork=record["fork"],
                              command=row["command"], frame=row["frame"], color=row["color"],
                              point=row["point"], last=row["last"], actual=row["actual"], origins=row["origins"],
                              sources=row["sources"], active=current, partial=prior,
                              closed_law=record["scores"]["law"], first_role=record["first_role"]))
            if current is not None:
                comparisons["answers"] += 1
                comparisons["correct"] += current == row["actual"]
                comparisons["first_role"] += record["first_role"]
                for name, value in record["scores"].items():
                    comparisons[name] += value == row["actual"]
    require(not problems, "second pass missed a challenge")
    audits = {k: v for k,v in second.items() if k != "results"}
    audits["graphs"] = read("native.json")
    reports = {label:{k:v["all"] for k,v in first["captured"][label]["methods"].items()}
               for label in ("development/fresh", "held/fresh", "all/fresh", "held/first_role",
                             "third/masked", "final/masked")}
    subset = {name: second["results"][name] for name in
              ("varying/active","varying/revision","varying/active_paired","single/active","single/active_paired")}
    summary = dict(totals=totals, input_counts=first["distinct_attempts"], original=reports,
                   revision=subset, same_cases=comparisons, cases=cases, audits=audits,
                   primary=first["batches"], exploratory={b:read(b+".partial.json") for b in BATCHES})
    with (folder/"findings.json").open("x") as stream:
        print(pack(summary), file=stream)
    print("Complete", pack(comparisons), digest((folder/"findings.json").read_bytes()))


def run(folder, native, inputs):
    folder = folder.resolve()
    require(not folder.is_relative_to(ROOT) and not folder.exists(), "use an unused directory outside checkout")
    folder.mkdir(parents=True)
    extra = ["--inputs", str(inputs.resolve())] if inputs else []
    gap = str(native.resolve(strict=True))
    def invoke(module, *args):
        subprocess.run([sys.executable, "-B", "-m", module, *args], check=True, cwd=ROOT)
    invoke("unittest", "discover", "-s", "tests/python", "-p", "test_v22_relation_induction.py")
    # No benchmark imports are shared with the discovery processes.
    for batch in BATCHES:
        invoke("tests.bench.v22_relation_replay", batch, folder, *extra)
        invoke("tests.bench.v22_partial_relations", batch, folder, *extra)
    invoke("tests.bench.v22_relation_certificates", folder, gap)
    invoke("tests.bench.v22_relation_review", folder, *extra)
    invoke("tests.bench.v22_partial_review", folder, gap)
    join(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("--inputs", type=Path)
    args = parser.parse_args()
    run(args.folder, args.gap, args.inputs)
