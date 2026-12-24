"""Audit a frozen command replay and retain every gain, injury and regression."""
from collections import Counter
from pathlib import Path
import argparse
import csv
import hashlib
import json

STAGES = ("narrow", "original", "separate", "refined", "complete")


def require(value, message):
    if not value:
        raise ValueError(message)


def read_table(path):
    with path.open(encoding="utf-8") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            yield {name: value if name == "capture" else int(value) for name, value in row.items()}


def stage(rows, name):
    result = Counter()
    for row in rows:
        for measure in ("exact", "hits", "wrong", "missed", "covered", "phase_hits", "phase_claims"):
            result[measure] += row[f"{name}_{measure}"]
        result["exact_nonempty"] += int(row["changed"] > 0 and row[name + "_exact"])
        result["predicted"] += row[name + "_hits"] + row[name + "_wrong"]
    return dict(result)


def summarize(rows):
    continuous = [row for row in rows if row["continuous"]]
    nonempty = [row for row in continuous if row["changed"]]
    gains = [row for row in nonempty if row["original_exact"] > row["narrow_exact"]]
    injuries = [row for row in nonempty if row["original_exact"] < row["narrow_exact"]]
    changed = sum(row["changed"] for row in continuous)
    report = dict(issued=len(rows), continuous=len(continuous), nonempty=len(nonempty), changed=changed,
                  stages={name: stage(continuous, name) for name in STAGES},
                  old_gains=len(gains), old_injuries=len(injuries),
                  gains_kept=sum(row["complete_exact"] for row in gains),
                  injuries_repaired=sum(row["complete_exact"] for row in injuries),
                  improved=sum(row["complete_exact"] > row["original_exact"] for row in nonempty),
                  regressed=sum(row["complete_exact"] < row["original_exact"] for row in nonempty),
                  cover_changed=sum(row["cover_edits"] > 0 for row in continuous),
                  novel_after_empty=sum(row["novel_hits"] for row in continuous if row["previous_changed"] == 0))
    for column in ("same_input", "novel_writes", "novel_hits", "added", "added_hits", "lost", "lost_hits",
                   "cover_edits", "cover_hits_removed", "cover_wrong_removed"):
        report[column] = sum(row[column] for row in continuous)
    return report


def audit(directory, capture, anchor):
    identity = json.loads((capture/"identity.json").read_bytes())
    rows = list(read_table(directory/"prefixes.tsv"))
    total = summarize(rows)
    required = set(identity["games"])
    require(len(required) == 25 and required == {row["capture"] for row in rows}, "missing capture")
    raw = json.loads((capture/"summary.json").read_bytes())
    require(raw["complete"] == 25 and len(rows) == raw["issued"], "incomplete replay")
    require(raw["totals"]["continuous"] == total["continuous"] and raw["totals"]["changed"] == total["changed"],
            "public denominator mismatch")
    for game in required:
        steps = [row["step"] for row in rows if row["capture"] == game]
        require(steps == list(range(1, len(steps) + 1)), "missing or reordered public prefix")
    cases = []
    for row in rows:
        require(1 <= row["action"] <= 7 and (row["action"] != 7 or not row["continuous"]), "action isolation")
        if not row["continuous"]:
            continue
        for name in STAGES:
            require(row[name+"_hits"] + row[name+"_missed"] == row["changed"], "miss denominator")
            require(row[name+"_phase_hits"] <= row[name+"_phase_claims"], "phase denominator")
            exact = row[name+"_covered"] and not row[name+"_wrong"] and not row[name+"_missed"]
            require(row[name+"_exact"] == int(exact), "invalid exact match")
        if row["changed"] and len({row[name+"_exact"] for name in STAGES}) > 1:
            cases.append(row)
    if anchor:
        prior = json.loads(anchor.read_bytes())["totals"]
        for name, column in (("old_gains", "gained_exact"), ("old_injuries", "lost_exact"),
                             ("nonempty", "nonempty"), ("continuous", "steps"), ("changed", "changed"),
                             ("added", "added"), ("added_hits", "added_hits"), ("lost", "lost"), ("lost_hits", "lost_hits")):
            require(total[name] == prior[column], "historical control failed: " + column)
        for name, prefix in (("original", ""), ("narrow", "narrow_")):
            for field in ("covered", "hits", "predicted", "exact"):
                require(total["stages"][name][field] == prior[prefix+field], "historical mismatch: " + field)
    native = (directory/"native.txt").read_text().splitlines()
    metrics = {name: float(value) if name in ("elapsed", "reference") else int(value)
               for name, value in (line.split() for line in native[1:])}
    problems = list(read_table(directory/"conflicts.tsv"))
    require(len(problems) == metrics["questions"] and sum(row["pairs"] for row in problems) == metrics["pairs"]
            and sum(row["unresolved"] for row in problems) == metrics["unresolved"], "incomplete CAP receipts")
    for row in problems:
        require(row["positive"] * row["negative"] == row["pairs"] and 0 <= row["mask"] < 128, "invalid diagram")
    report = dict(versions=native[0], native=metrics, total=total,
                  masks=dict(Counter(row["mask"].bit_count() for row in problems)),
                  actions={index: summarize([row for row in rows if row["action"] == index]) for index in range(1, 8)},
                  anchored=bool(anchor), input_sha256={game: hashlib.sha256((capture/(game+".jsonl.gz")).read_bytes()).hexdigest()
                                                       for game in sorted(required)},
                  tables={name: hashlib.sha256((directory/name).read_bytes()).hexdigest()
                          for name in ("prefixes.tsv", "conflicts.tsv")})
    for name, value in (("report.json", report), ("changed-cases.json", cases)):
        (directory/name).write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps(report["total"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--anchor", type=Path, help="Original third-same-prefix.json for the third round")
    args = parser.parse_args()
    audit(args.directory, args.capture, args.anchor)
