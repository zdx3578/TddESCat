"""Compress two independent SDK ledgers only if all non-clock records match exactly."""
import argparse
from collections import Counter
import gzip
from pathlib import Path
from shutil import copyfile
from struct import Struct

from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_shared_controls as review
from tests.bench.v21_unseen_protocol import digest, require, save

DELTA = Struct("<q")
FLUSH = {"seal", "dispatch", "failure", "close"}


def omitted(d, *keys):
    return {k: v for k, v in d.items() if k not in keys}


def validate_correction(before, after):
    require(omitted(before, "code", "cost") == omitted(after, "code", "cost"), "different freeze or agenda")
    module = "v21_shared_controls.py"
    require(omitted(before["code"], module) == omitted(after["code"], module), "unrelated source change")
    a, b = before["cost"], after["cost"]
    require(omitted(a, "equalizers", "native_ns") == omitted(b, "expected_equalizers", "equalizers", "native_ns")
            and a["equalizers"] == b["equalizers"] + b["expected_equalizers"]
            and b["equalizers"] == b["expected_equalizers"] > 0, "unexpected cost correction")


def headers(root, first):
    last = root / "sdk"
    stage = root / "preflight"
    current = review.gate(root / "signed", stage, digest(stage/"verified.json"))
    former = inputs.read(first/"verified.json")
    validate_correction(former, current)
    starts, ends = [], []
    for proof, folder in ((first, first), (stage, last)):
        start, end = inputs.read(folder/"start.json"), inputs.read(folder/"finish.json")
        require(digest(proof/"verified.json") == start["verified"] and digest(folder/"start.json") == end["start"]
                and start["agenda"] == current["files"]["agenda.jsonl.gz"] and start["seal"] == current["seal"]
                and start["created_ns"] < end["completed_ns"], "broken SDK links")
        starts.append(start)
        ends.append(end)
    require(omitted(starts[0], "verified", "created_ns") == omitted(starts[1], "verified", "created_ns")
            and omitted(ends[0], "ledger", "start", "elapsed_ns", "completed_ns")
            == omitted(ends[1], "ledger", "start", "elapsed_ns", "completed_ns")
            and ends[0]["completed_ns"] < starts[1]["created_ns"]
            and digest(last/"actual.jsonl.gz") == ends[1]["ledger"], "not two ordered SDK runs")
    return starts, ends


def pack(root, first, sdk, proof):
    first.mkdir()
    for name in ("start.json", "finish.json"):
        copyfile(sdk/name, first/name)
    copyfile(proof/"verified.json", first/"verified.json")
    for name in review.ARTIFACTS:
        require(digest(proof/name) == digest(root/"preflight"/name), "different claims or questions")
    starts, ends = headers(root, first)
    require(digest(sdk/"actual.jsonl.gz") == ends[0]["ledger"], "first ledger changed")
    counts = Counter()
    t = starts[0]["created_ns"]
    with (first/"deltas.i64.gz").open("xb") as out, gzip.GzipFile(
            filename="", mode="wb", fileobj=out, mtime=0, compresslevel=6) as delays:
        for old, new in zip(inputs.records(sdk/"actual.jsonl.gz"),
                            inputs.records(root/"sdk"/"actual.jsonl.gz"), strict=True):
            u = old.pop("time_ns")
            new.pop("time_ns")
            if old["kind"] == "seal":
                require(old.pop("start") == ends[0]["start"] and new.pop("start") == ends[1]["start"], "wrong seal")
            require(old == new and t <= u <= ends[0]["completed_ns"], "incompatible SDK records")
            delays.write(DELTA.pack(u-t))
            t = u
            counts[old["kind"]] += 1
    save(first/"repeat.json", dict(records=counts, files=[end["ledger"] for end in ends],
                                  clocks=digest(first/"deltas.i64.gz")))


def restore(root, first, target):
    starts, ends = headers(root, first)
    meta = inputs.read(first/"repeat.json")
    require(meta["clocks"] == digest(first/"deltas.i64.gz") and meta["files"] == [end["ledger"] for end in ends],
            "wrong timestamp stream")
    t, v = [entry["created_ns"] for entry in starts]
    counts = Counter()
    with inputs.writer(target) as write, gzip.open(first/"deltas.i64.gz", "rb") as delays:
        for entry in inputs.records(root/"sdk"/"actual.jsonl.gz"):
            diff = delays.read(DELTA.size)
            require(len(diff) == DELTA.size and v <= entry["time_ns"] <= ends[1]["completed_ns"], "wrong clock")
            v = entry["time_ns"]
            u = t + DELTA.unpack(diff)[0]
            require(t <= u <= ends[0]["completed_ns"], "non-monotone clock")
            t = entry["time_ns"] = u
            if entry["kind"] == "seal":
                require(entry["start"] == ends[1]["start"], "unregistered seal")
                entry["start"] = ends[0]["start"]
            write(entry, flush=entry["kind"] in FLUSH)
            counts[entry["kind"]] += 1
        require(not delays.read(1) and counts == meta["records"] and counts["seal"] == 1, "extra or missing event")
    require(digest(target) == ends[0]["ledger"], "failed to restore original ledger")
    print(digest(target), dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--pack", nargs=2, type=Path, metavar=("SDK", "PROOF"))
    args = parser.parse_args()
    if args.pack:
        pack(args.root, args.original, *args.pack)
    restore(args.root, args.original, args.target)
