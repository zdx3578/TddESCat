"""Link every hole in the five frozen arms to its earlier public witnesses and new prediction.

Run after sealing only. These audit files are never available to a prediction worker.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys

ORIGINS = ("bound_site", "family_site", "bound_elsewhere", "family_elsewhere", "other_action")
STATUS = ("repaired", "missing", "wrong_colour")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_text())


@contextmanager
def ledger(path, header):
    with path.open("xb") as output, gzip.GzipFile("", "wb", fileobj=output, mtime=0) as raw, \
            io.TextIOWrapper(raw, encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(header)
        yield writer.writerow


def predictions(folder):
    raw = folder / "frozen.tsv"
    if raw.exists():
        return raw.read_bytes()
    return gzip.decompress(raw.with_suffix(".tsv.gz").read_bytes())


def verify(source, archive, files):
    manifest = read(source / "manifest.json")
    captures = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    require(captures and manifest["captures"] == captures == read(archive / "manifest.json")["captures"],
            "public captures changed")
    data = predictions(source)
    require(hashlib.sha256(data).hexdigest() == manifest["frozen"], "forecast hash")
    for i, (old, new) in enumerate(zip(predictions(archive).splitlines(), data.splitlines(), strict=True)):
        base, sep, extra = new.rpartition(b"\t")
        require(sep and base == old and extra and (i or extra == b"generated"), "changed pinned columns")
    return csv.DictReader(io.StringIO(data.decode("utf-8")), delimiter="\t")


def classify(point):
    step, command, x, y, prior, value, proposals, witnesses = point
    require(len(proposals) == 6 and value not in proposals[:-1], "not an original five-way gap")
    require(len(witnesses) == 6 and all(t is None or 0 < t < step for t in witnesses), "future witness")
    origin = next((k for k, t in zip(ORIGINS, witnesses[:5], strict=True) if t is not None), "first_pair")
    coverage = "absent" if max(proposals[:-1]) < 0 else "only_wrong_values"
    status = "repaired" if proposals[-1] == value else "missing" if proposals[-1] < 0 else "wrong_colour"
    return origin, coverage, status


def native(gaps, methods, groups, args):
    # Ask GAP for actual indices in each domain, including steps with several gaps.
    old = gaps.METHODS
    try:
        gaps.METHODS = methods
        return {name: result for name, _, result in gaps.ask(groups, args)}
    finally:
        gaps.METHODS = old


def check_totals(totals, reference, candidate, review):
    for key in (*ORIGINS, "first_pair", "absent", "only_wrong_values", "unavailable", "unavailable_steps"):
        require(totals[key] == reference.get(key, 0), ("original gap count", key))
    require(totals["missing"] + totals["wrong_colour"] == candidate.get("unavailable", 0)
            == review["pairs"]["unavailable_true_edits"], "remaining positions")
    require(totals["repaired"] + candidate.get("unavailable", 0) == totals["unavailable"], "hole partition")
    require(totals["remaining_steps"] == candidate.get("unavailable_steps", 0)
            == review["pairs"]["at_least_one_missing"], "remaining steps")
    require(totals["cleared_steps"] + totals["remaining_steps"] == totals["unavailable_steps"], "step partition")
    require(totals["new_hits"] == review["pairs"]["new_hits"] and totals["lost_hits"] == review["pairs"]["lost_hits"],
            "paired hits")
    for key in ("fixed", "broken"):
        require(totals[key] == review["pairs"][key], key)


def audit(args, batch):
    import capture
    import cycle
    import gaps
    import score

    folder = args.run / batch
    baseline = args.reference / "evidence" / batch
    out = args.output / batch
    out.mkdir()
    history = args.experiment / (cycle.CONTEXT / "joint/live" if batch == "joint" else cycle.HISTORY / batch)
    files = sorted(history.glob("*.jsonl.gz"))
    table = verify(folder, baseline, files)
    validator = capture.load_validator(args.experiment)
    methods = (*score.METHODS, "generated")
    origin_index = methods.index("context")
    previous = gaps.METHODS
    try:
        gaps.METHODS = methods
        groups = [(p.name.split(".")[0], gaps.collect(p, validator, table)) for p in files]
        require(next(table, None) is None, "extra forecasts")
    finally:
        gaps.METHODS = previous
    # gaps.ask independently verifies that the exact CAP index sets agree
    # with set operations. The reference check must not see the sixth column.
    five = [(name, [(*p[:6], p[6][:-1], p[7]) for p in points]) for name, points in groups]
    initial = native(gaps, score.METHODS, five, args)
    del five
    residual = native(gaps, methods, groups, args)
    totals = Counter()
    by_origin, by_capture = defaultdict(Counter), defaultdict(Counter)
    steps = defaultdict(Counter)
    columns = ("capture", "step", "action", "column", "row", "x", "y", "prior", "value", *methods,
               *("prev_" + key for key in (*ORIGINS, "site")), "origin", "coverage", "status")
    with ledger(out / "cells.tsv.gz", columns) as record:
        for name, points in groups:
            check = initial[name]
            holes = residual[name]
            require(holes["unavailable"] <= check["unavailable"] and holes["steps"] <= check["steps"], "new CAP holes")
            totals.update(unavailable_steps=len(check["steps"]), remaining_steps=len(holes["steps"]),
                          cleared_steps=len(check["steps"] - holes["steps"]))
            for i, point in enumerate(points, 1):
                step, command, x, y, prior, value, forecasts, witnesses = point
                counter = steps[name, step]
                before = forecasts[origin_index] == value
                after = forecasts[-1] == value
                counter["new_hits"] += int(after and not before)
                counter["lost_hits"] += int(before and not after)
                if i not in check["unavailable"]:
                    continue
                origin, coverage, status = classify(point)
                require((i in holes["unavailable"]) == (status != "repaired"), "CAP gap disagreement")
                require((i in check["unwritten"]) == (coverage == "absent"), "CAP coverage disagreement")
                record((name, step, *command, x, y, prior, value, *forecasts, *witnesses, origin, coverage, status))
                totals.update((origin, coverage, status, "unavailable"))
                counter.update((status, "unavailable"))
                by_origin[origin].update((status, coverage))
                by_capture[name].update((status, coverage))
    fields = ("unavailable", *STATUS, "new_hits", "lost_hits", "fixed", "broken")
    with gzip.open(folder / "errors.tsv.gz", "rt") as errors, ledger(
            out / "steps.tsv.gz", ("capture", "step", "action", "before", "after", "missed", "wrong", *fields)) as record:
        seen = set()
        for row in csv.DictReader(errors, delimiter="\t"):
            key = (row["capture"], int(row["step"]))
            require(key not in seen, "repeated step")
            seen.add(key)
            counts = steps.pop(key, Counter())
            counts["fixed"] = int(row["before"] != "exact" and row["after"] == "exact")
            counts["broken"] = int(row["before"] == "exact" and row["after"] != "exact")
            require(not counts["broken"] or not counts["unavailable"], "broken with original gap")
            record((*key, row["action"], row["before"], row["after"], row["missed"], row["wrong"],
                    *(counts[k] for k in fields)))
            totals["exact_from_gaps"] += int(counts["fixed"] and counts["unavailable"] > 0)
            for k in fields[-4:]:
                totals[k] += counts[k]
                by_capture[key[0]][k] += counts[k]
    review = read(folder / "review.json")
    require(not steps and len(seen) == review["methods"]["generated"]["continuous"], "missing steps")
    check_totals(totals, read(baseline / "gaps.json")["totals"], read(folder / "gaps.json")["totals"], review)
    identity = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in out.glob("*.gz")}
    result = dict(totals=totals, by_origin=by_origin, by_capture=by_capture, sha256=identity,
                  frozen=read(folder / "manifest.json")["frozen"])
    (out / "counterexamples.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(batch, totals, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "experiment", "run", "output"):
        parser.add_argument(name, type=Path)
    for name in ("gap", "root"):
        parser.add_argument(name)
    args = parser.parse_args()
    sys.path.insert(0, str(args.reference / "bench"))
    import cycle

    args.output.mkdir(parents=True)
    for batch in cycle.BATCHES:
        audit(args, batch)


if __name__ == "__main__":
    main()
