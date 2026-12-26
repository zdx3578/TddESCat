"""Score an already opened cohort again, keeping its original arm and public order."""

import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from scripts.v21_transfer_audit import audit_matrix
from tests.bench import v21_phase_ledger as phases
from tests.bench.v21_generated_cycle import digest, require


def compare_columns(baseline, candidate):
    """The only column free to change is the terminal forecast under test."""
    changed, index = Counter(), 0
    with baseline.open("rb") as left, candidate.open("rb") as right:
        for index, (a, b) in enumerate(zip(left, right, strict=True)):
            x, earlier = a.rstrip(b"\n").rsplit(b"\t", 1)
            y, current = b.rstrip(b"\n").rsplit(b"\t", 1)
            require(x == y and current and earlier, f"other arm or evidence changed on row {index}")
            if index == 0:
                require(earlier == current == b"generated", "missing generated arm")
            elif current != earlier:
                changed[y.split(b"\t", 1)[0].decode()] += 1
    require(index > 0, "empty development comparison")
    return dict(changed)


def match_issue(data, ticket, order, frame, command):
    """The official entry must sign the same forecast at this actual dispatch."""
    current = data["ticket"]
    require(tuple(data["shape"]) == frame.shape
            and bytes.fromhex(data["screen"]) == frame.tobytes(order="F"), "different public frame")
    proposed = current["forecast"]
    require(data["command"] == proposed["command"] == list(command), "wrong command binding")
    net = [tuple(row[1:]) for row in proposed["edits"] if row[0] == 0]
    require(len(set(net)) == len(net) and set(net) == phases.parse_net(ticket["generated"])
            and proposed["expects_empty"] == (ticket["generated"] == "hold"), "different terminal forecast")
    details = current["generation"]
    require(details["ordered"] == phases.parse_order(order), "different ordered forecast")
    exterior = details["programs"].get("exterior")
    return exterior["mode"] if exterior and "family" in exterior else "other"


def check_matrix(folder, public, matrix, events, validator):
    """Match all signed commands of every selected capture, including reset boundaries."""
    scope = audit_matrix(matrix, public=public)
    with gzip.open(matrix, "rt") as records:
        chosen = {json.loads(line)["game"] for line in records}
    manifest = json.loads((folder / "manifest.json").read_bytes())
    paths = {p.name.split(".")[0]: p for p in public}
    require(chosen and chosen <= paths.keys(), "unknown matrix capture")
    modes = Counter()
    with (phases.sealed(folder, "ordered.tsv", manifest["phases"]["ordered.tsv"]) as orders,
          phases.sealed(folder, "frozen.tsv", manifest["frozen"]) as signed,
          gzip.open(matrix, "rt") as rows):
        def selected(stream):
            return (v for v in csv.DictReader(stream, delimiter="\t") if v["capture"] in chosen)

        tickets, programs = selected(signed), selected(orders)
        for name in sorted(chosen):
            path = paths[name]
            require(digest(path) == manifest["captures"][path.name], "changed public capture")
            frame = None
            for row in events(path, validator):
                if row[0] == "issue":
                    if row[2]:
                        data, item, order = json.loads(next(rows)), next(tickets), next(programs)
                        require(name == data["game"] == item["capture"] == order["capture"]
                                and row[1] == data["number"] == int(item["step"]) == int(order["step"])
                                and tuple(row[2:]) == tuple(int(item[k]) for k in ("action", "column", "row")),
                                "issue ordering")
                        modes[match_issue(data, item, order, frame, row[2:])] += 1
                    continue
                _, _, _, h, w, _, pixels, *_ = row
                frame = np.frombuffer(bytes.fromhex(pixels), np.uint8).reshape(-1, h, w)[-1]
        require(all(next(it, None) is None for it in (rows, tickets, programs)), "matrix overrun")
    require(sum(modes.values()) == scope["checked"], "wrong matrix count")
    return dict(scope=scope, modes=modes, captures=sorted(chosen), source=digest(matrix))


def process(args, public):
    from capture import events, load_validator

    command = [args.julia, "--startup-file=no", "--history-file=no", "-O1",
               Path(phases.__file__).with_suffix(".jl"), args.source]
    with (subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as worker,
          gzip.open(args.output / "phases.tsv.gz", "xt", compresslevel=3) as stream):
        log = csv.writer(stream, delimiter="\t", lineterminator="\n")
        log.writerow(["game", "step", "action", "status", "window", *phases.FIELDS,
                      "present", "forecast", "extra", "unissued", "missing", "unknown_sites"])
        result = phases.replay(worker, public, args.candidate, events, load_validator(args.experiment), log)
        worker.stdin.close()
        require(not worker.stdout.read() and worker.wait() == 0, "unexpected phase scoring report")
    return result


def compare(args):
    sys.path.insert(0, str((args.reference / "bench").resolve()))
    import score

    baseline, candidate = args.baseline, args.candidate
    args.output.mkdir(exist_ok=False)
    public = sorted(args.public.glob("*.jsonl.gz"))
    changes = compare_columns(baseline / "frozen.tsv", candidate / "frozen.tsv")
    for name in ("rebuild.tsv", "conflicts.tsv"):
        require(digest(baseline / name) == digest(candidate / name), f"drift in {name}")
    original, methods = sys.argv, score.METHODS
    try:
        score.METHODS = (*methods, "generated")
        sys.argv = ["score.py", str(args.experiment), str(args.public), str(baseline),
                    "--candidate", str(candidate), "--method", "generated", "--baseline-method", "generated"]
        score.main()
    finally:
        sys.argv, score.METHODS = original, methods
    receipt = json.loads((candidate / "review.json").read_bytes())
    result = process(args, public)
    report = dict(purpose="development", changed_rows=changes, sources=receipt["compared_frozen"],
                  baseline=receipt["methods"]["baseline"], generated=receipt["methods"]["generated"],
                  pairs=receipt["pairs"], phases=result)
    if args.matrix:
        from capture import events, load_validator
        report["matrix"] = check_matrix(candidate, public, args.matrix, events, load_validator(args.experiment))
    (args.output / "comparison.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(changes, result["scope"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("reference", "experiment", "source", "public", "baseline", "candidate", "output", "julia"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--matrix", type=Path)
    compare(parser.parse_args())


if __name__ == "__main__":
    main()
