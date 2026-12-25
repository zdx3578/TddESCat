"""Measure adjacent and cumulative forecasts on their own time axes, including abstentions."""

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from itertools import zip_longest
from io import StringIO
from hashlib import sha256
import argparse
import csv
import gzip
import json
import subprocess
import sys

import numpy as np

from scripts.v21_ordered import check_order, net_edits, require
from tests.bench.v21_ordered_audit import digest, parse_net, parse_order


def sealed(folder, name, expected):
    path = folder / name
    if path.exists():
        raw = path.read_bytes()
    else:
        with gzip.open(folder / (name + '.gz')) as f:
            raw = f.read()
    require(sha256(raw).hexdigest() == expected, 'changed signed ledger')
    return StringIO(raw.decode('utf-8'))


def score(actual, proposed, domain, present=True):
    """A phase beyond the observed end cannot earn credit, even for a hold."""
    predicted = proposed is not None
    proposed = proposed or set()
    held = domain - len(proposed) if predicted else 0
    retained = domain - len({r[:2] for r in actual | proposed}) if present and predicted else 0
    return len(actual), len(proposed), len(actual & proposed), held, retained


def rows(initial, frames, predictions):
    previous = prior = initial
    for k, (truth, prediction) in enumerate(zip_longest(frames, predictions), 1):
        adjacent = set() if truth is None else net_edits(previous, truth)
        cumulative = set() if truth is None else net_edits(initial, truth)
        a = None if prediction is None else net_edits(prior, prediction)
        b = None if prediction is None else net_edits(initial, prediction)
        equal = truth is not None and prediction is not None and np.array_equal(truth, prediction)
        yield (k, int(equal), int(adjacent != cumulative),
               *score(adjacent, a, initial.size, truth is not None),
               *score(cumulative, b, initial.size, truth is not None))
        previous, prior = truth, prediction


FIELDS = ("full", "different_reference", *(
    f"{mode}_{item}" for mode in ("adjacent", "cumulative")
    for item in ("actual", "predicted", "hits", "holds", "correct_holds")
))


def account(counters, initial, frames, predictions, trial, log, labels):
    n, p = len(frames), len(predictions)
    for calculated in rows(initial, frames, predictions):
        k = calculated[0]
        computed = tuple(map(int, trial.stdout.readline().split()))
        require(calculated == computed, f"inconsistent phase {labels} {k} {calculated} {computed}")
        readings = dict(zip(FIELDS, calculated[1:], strict=True))
        readings.update(present=int(k <= n), forecast=int(k <= p), extra=int(k > n),
                        unissued=int(not p), missing=int(0 < p < k), unknown_sites=initial.size * (k > p))
        for bucket in ("total", f"window-{k}", f"game-{labels[0]}", f"action-{labels[2]}"):
            counters[bucket].update(readings)
        log.writerow([*labels, k, *readings.values()])


def send(process, *parts):
    print(*parts, file=process.stdin, sep="\t", flush=True)


def replay(process, public, folder, events, validator, log):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    require({p.name: digest(p) for p in public} == manifest["captures"], "wrong public inputs")
    counters = defaultdict(Counter)
    info = counters["scope"]
    with (sealed(folder, "ordered.tsv", manifest["phases"]["ordered.tsv"]) as orders,
          sealed(folder, "frozen.tsv", manifest["frozen"]) as endpoints):
        programs = csv.DictReader(orders, delimiter="\t")
        signed = csv.DictReader(endpoints, delimiter="\t")
        for path in public:
            name = path.name.split(".")[0]
            send(process, "begin")
            initial = level = None
            history = {}
            for row in events(path, validator):
                if row[0] == "issue":
                    step, command = int(row[1]), tuple(row[2:])
                    words, predictions = "-", []
                    if command[0]:
                        item, ticket = next(programs), next(signed)
                        require(all(e["capture"] == name and int(e["step"]) == step for e in (item, ticket))
                                and tuple(int(ticket[k]) for k in ("action", "column", "row")) == command,
                                "wrong issued command")
                        raw = ticket["generated"]
                        issued = parse_order(item)
                        predictions = check_order(issued, initial, parse_net(raw), raw == "hold",
                                                  history.keys(), command, history)
                        words = item["windows"]
                    send(process, "issue", step, *command, words)
                    continue
                _, number, aligned, height, width, next_level, pixels, *_ = row
                require(number == step, "receipt ordering")
                send(process, "receipt", step, int(aligned), height, width, pixels)
                frames = list(np.frombuffer(bytes.fromhex(pixels), np.uint8).reshape(-1, height, width))
                require(process.stdout.readline().strip() == f"checked {step} {len(frames)}",
                        "Julia public round trip failed")
                info.update(verified=len(frames), receipts=1, dispatch=int(bool(command[0])),
                            isolated=int(command[0] == 7), continuous=int(aligned))
                if next_level != level:
                    history.clear()
                if aligned:
                    labels = name, step, command[0], issued["status"]
                    account(counters, initial, frames, predictions, process, log, labels)
                    net = net_edits(initial, frames[-1])
                    hold = not net and all(np.array_equal(initial, f) for f in frames)
                    info.update(endpoint=len(net), full_hold=int(hold), transient=int(not net and not hold),
                                duration_correct=int(issued["count"] == len(frames)),
                                duration_unknown=int(issued["count"] is None))
                    require(str(step) not in history, "duplicate history")
                    history[str(step)] = command, initial, frames
                initial, level = frames[-1], next_level
        require(next(programs, None) is None and next(signed, None) is None, "trailing forecast")
    require(info["continuous"] == manifest["counts"]["continuous"] and
            info["dispatch"] == manifest["counts"]["dispatch"], "different budget")
    return counters

def check(job):
    args, batch = job
    sys.path.insert(0, str((args.reference / "bench").resolve()))
    from capture import events, load_validator
    from cycle import CONTEXT, HISTORY
    source = args.experiment / (CONTEXT / "joint/live" if batch == "joint" else HISTORY / batch)
    public = sorted(source.glob("*.jsonl.gz"))
    command = [args.julia, "--startup-file=no", "--history-file=no", "-O1",
               Path(__file__).with_suffix(".jl"), args.source]
    target = args.output / f"{batch}.tsv.gz"
    with (subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process,
          gzip.open(target, "xt", compresslevel=3) as stream):
        log = csv.writer(stream, delimiter="\t", lineterminator="\n")
        log.writerow(["game", "step", "action", "status", "window", *FIELDS, "present", "forecast",
                      "extra", "unissued", "missing", "unknown_sites"])
        result = replay(process, public, args.results / batch, events, load_validator(args.experiment), log)
        process.stdin.close()
        require(not process.stdout.read() and process.wait() == 0, "unexpected Julia report")
    print(batch, dict(result["scope"]), flush=True)
    return batch, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("reference", "experiment", "source", "results", "output", "julia"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--jobs", type=int, default=1, choices=range(1, 5))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(args.jobs) as pool:
        batches = dict(pool.map(check, [(args, name) for name in ("third", "first", "second", "joint")]))
    (args.output / "views.json").write_text(json.dumps(batches, sort_keys=True, indent=2)+"\n")


if __name__ == "__main__":
    main()
