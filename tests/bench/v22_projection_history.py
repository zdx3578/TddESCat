"""Read the independent chapter 31 archive, keeping the oracle out of generation.

The producer only receives the packed public endpoints. The evaluator uses
the ordinary FinSet chapter 31 results afterwards for the unswapped roles.
"""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import struct

import numpy as np

from scripts.v22_operational import digest, require

HISTORIES = {
    300: "1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05",
    50: "00683c094a403185d7379a40b0cc9f95cb03e1fd17d05d668e729ee8c7df653f",
}


def pack(path, out):
    series = int((path / "series.txt").read_text())
    files = sorted((path / "hist").glob("*.jsonl.gz"))
    require(len(files) == 25, "archive incomplete")
    root = sha256()
    eligible = 0
    observations = set()
    for index, name in enumerate(files, 1):
        with gzip.open(name, "rt") as f:
            sequence = map(json.loads, f)
            previous, number = None, 0
            for dispatch in sequence:
                if dispatch["kind"] == "window":
                    continue
                receipt, settlement = next(sequence), next(sequence)
                require((receipt["kind"], settlement["kind"]) == ("receipt", "settlement"), "receipt")
                current = receipt["value"]
                if dispatch["kind"] == "dispatch":
                    number += 1
                    require(dispatch["number"] == receipt["number"] == settlement["number"] == number, "order")
                    button, x, y = dispatch["value"]["action"]
                    require(current["action_input"] == dict(id=button, data=dict(x=x, y=y) if button == 6 else {}),
                            "command echo")
                    level = previous["levels_completed"]
                    if (button != 7 and not current["full_reset"] and current["levels_completed"] == level
                            and current["state"] == previous["state"] == "NOT_FINISHED"):
                        frames = np.asarray([previous["frame"][-1]] + current["frame"], dtype=np.uint8)
                        require(frames.shape[1:] == (64, 64) and len(frames) > 1, "unexpected image")
                        root.update(struct.pack("<7i", index, number, button, x, y, level, len(frames)))
                        root.update(frames.tobytes())
                        out.write(struct.pack("<i4si", series, name.name[:4].encode(), number))
                        out.write(frames[0].tobytes() + frames[-1].tobytes())
                        observations.add((name.name[:4], button, x, y, sha256(frames[0].tobytes()).digest()))
                        eligible += 1
                else:
                    require(dispatch["kind"] == "reset", "unknown transition")
                previous = current
            require(number == series, "missing actions")
    require(root.hexdigest() == HISTORIES[series], "archive identity")
    print(series, eligible, root.hexdigest(), 'unique public inputs', len(observations))
    return observations


def oracle(folder):
    series = int((folder / "series.txt").read_text())
    rows = json.loads((folder / "events.json").read_text())
    solved = [json.loads(s)[0] for s in (folder / "solved.jsonl").read_text().splitlines()]
    for game, serial, _, _, choices in rows:
        yield f"{series}/{game}/{serial}", sorted(
            [sorted(g), delta] for delta, code in choices for g in solved[code])


def evaluate(folders, issued):
    expected = dict(item for folder in folders for item in oracle(folder))
    counts = {k: Counter() for k in HISTORIES}
    proofs = {}
    with issued.open() as f:
        for line in f:
            row = json.loads(line)
            name = row["origin"]
            proofs[name] = row["proof"]
            found = sorted([c["colors"], c["step"]] for c in row["candidates"] if c["ports"] == [1, 2])
            require(name in expected and expected.pop(name) == found, "projection drift on " + name)
            totals = counts[int(name.split("/")[0])]
            totals.update(row["counts"] or {})
            totals.update(actions=1, distinct=row["distinct"], ordinary=len(found),
                          alternate=len(row["candidates"]) - len(found),
                          shared=sum(c["shared"] for c in row["candidates"]),
                          multiple=sum(len(g) > 1 for g, _ in found),
                          changed=bool(row["changed"]), elapsed_ns=row["elapsed_ns"])
    require(not expected, "omitted trial")
    return dict(series=counts, identity=digest(proofs))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("folders", type=Path, nargs="+")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pack", type=Path)
    mode.add_argument("--issued", type=Path)
    args = parser.parse_args()
    if args.pack:
        with args.pack.open("xb") as sink:
            sets = [pack(folder, sink) for folder in args.folders]
            print('combined unique inputs', len(set.union(*sets)))
    else:
        print(json.dumps(evaluate(args.folders, args.issued), sort_keys=True))
