"""Audit an already finished native frame reconstruction. Never feeds the solver."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def changed_sites(before, after):
    return {index for index, (old, new) in enumerate(zip(before, after, strict=True)) if old != new}


def check(public_stream, native_rows, reference_rows):
    totals = Counter()
    actions = defaultdict(Counter)
    captures = set()
    name = before = shape = pending = None
    step = 0
    for line in public_stream:
        kind, *fields = line.split()
        if kind == "reset":
            require(len(fields) == 1 and pending is None and fields[0] not in captures, "bad capture")
            name, = fields
            before = shape = None
            step = 0
            captures.add(name)
        elif kind == "command":
            require(before is not None and pending is None, "missing public predecessor")
            pending = tuple(map(int, fields))
        elif kind == "observe":
            number, aligned, height, width = map(int, fields[:4])
            payload = bytes.fromhex(fields[4])
            length = height * width
            require(name and len(fields) == 5 and length > 0 and payload and len(payload) % length == 0,
                    "malformed observation")
            if pending is None:
                require(number == step and aligned == 0, "bad reset")
                totals["reset_frames"] += 1
                before = payload[-length:]
                shape = height, width
                continue
            step += 1
            require(number == step and shape == (height, width), "unaligned public input")
            action, column, row = pending
            pending = None
            native = next(native_rows, None)
            reference = next(reference_rows, None)
            require(native and reference and aligned in (0, 1) and not (action == 7 and aligned), "missing row")
            phases = len(payload) // length
            key = (step, action, column, row, aligned, phases)
            for record in (native, reference):
                require(record["capture"] == name and tuple(int(record[field]) for field in
                        ("step", "action", "column", "row", "continuous", "windows")) == key,
                        f"wrong public predecessor {name} {step}")
            endpoint = changed_sites(before, payload[-length:])
            require(len(endpoint) == int(native["endpoint"]), f"wrong endpoint {name} {step}")
            metrics = dict(issued=1, raw_edits=len(endpoint), continuous=aligned, boundary=1-aligned,
                           equalizers=1, undo=int(action == 7))
            if aligned:
                require(int(reference["changed"]) == len(endpoint), f"Julia count {name} {step}")
                touched = set()
                counts = []
                previous = before
                for offset in range(0, len(payload), length):
                    observed = payload[offset:offset + length]
                    changed = changed_sites(previous, observed)
                    touched.update(changed)
                    counts.append(len(changed))
                    previous = observed
                restored = touched - endpoint
                require(counts == list(map(int, native["phase_counts"].split(","))) and
                        sum(counts) == int(native["window_edits"]) and len(restored) == int(native["restored_sites"]),
                        f"wrong window {name} {step}")
                metrics.update(continuous_edits=len(endpoint), nonempty=int(bool(endpoint)),
                               stationary=int(not touched), returned=int(bool(touched) and not endpoint),
                               partial_return=int(bool(restored) and bool(endpoint)), restored_sites=len(restored),
                               windows=phases, window_edits=sum(counts), empty_windows=counts.count(0),
                               equalizers=phases + int(phases > 1))
            else:
                require(int(reference["changed"]) == -1 and native["phase_counts"] == "-" and
                        native["window_edits"] == native["restored_sites"] == "-1", "cross-boundary leakage")
                metrics.update(boundary_edits=len(endpoint), undo_edits=len(endpoint) if action == 7 else 0)
            totals.update(metrics)
            actions[action].update(metrics)
            before = payload[-length:]
        else:
            raise ValueError("invalid public stream")
    require(pending is None and next(native_rows, None) is None and next(reference_rows, None) is None,
            "unmatched input or receipt")
    require(totals["issued"] > 0 and totals["continuous"] == totals["nonempty"] + totals["stationary"]
            + totals["returned"], "incomplete reconstruction")
    return dict(captures=len(captures), totals=dict(totals), actions=dict(actions))


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("stream", "native", "prefixes", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    with args.stream.open() as stream, args.native.open() as native, args.prefixes.open() as reference:
        result = check(stream, csv.DictReader(native, delimiter="\t"), csv.DictReader(reference, delimiter="\t"))
    result["input_sha256"] = {field: digest(getattr(args, field)) for field in ("stream", "native", "prefixes")}
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(result["totals"])


if __name__ == "__main__":
    main()
