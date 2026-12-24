"""Audit recorded public endpoints independently and rerun physically shortened prefixes."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json

from v21_pairwise_effects import run_game


def check(condition, path, number):
    if not condition:
        raise ValueError((path.name, number))


def audit(path, destination):
    original = path.read_bytes()
    result = json.loads((destination / (path.stem[7:] + ".json")).read_text())
    check(result["sha256"] == sha256(original).hexdigest(), path, "source")
    envelope, encoded = original.decode().split("]={", 1)
    data = json.loads("{" + encoded.rstrip(";\n"))
    steps = data["steps"]
    current = data["f0"]["x"].lower()
    reported = {action[0]: action for action in result["actions"]}
    compared, segment, pairs = 0, 0, 0
    for number, step in enumerate(steps, 1):
        if "p" in step:
            current = step["p"]["x"].lower()
            segment = 0
        edit = step["n"]
        if isinstance(edit, list):
            after = list(current)
            for packed in edit:
                index, color = divmod(packed, 16)
                after[index] = format(color, "x")
            after = "".join(after)
        else:
            after = edit["x"].lower()
        ordinary = (step["a"] not in ("ACTION7", "RESET") and step["l"] == step["L"]
                    and len(after) == len(current))
        check(ordinary == (number in reported), path, number)
        if ordinary:
            difference = sum(before != later for before, later in zip(current, after, strict=True))
            check(reported[number][1] == difference, path, number)
            compared += 1
            pairs += segment
            segment += 1
        else:
            segment = 0
        current = after
    check(compared == len(result["actions"]), path, "row count")
    check(pairs == result["discovery"].get("pairs", 0), path, "pair count")
    cut = len(steps) // 2
    # Drop the future and all unused narrative fields, with no invented actions or frames.
    reduced = {"f0": data["f0"], "steps": [
        {key: step[key] for key in ("p", "n", "a", "l", "L") if key in step}
        for step in steps[:cut]]}
    with TemporaryDirectory() as directory:
        shorter = Path(directory) / path.name
        shorter.write_text(envelope + "]=" + json.dumps(reduced) + ";\n")
        prefix = run_game(shorter)
    check(prefix["actions"] == [row for row in result["actions"] if row[0] <= cut],
          path, "prefix predictions")
    return dict(records=len(steps), rows=compared, pairs=pairs, prefix_rows=len(prefix["actions"]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    options = parser.parse_args()
    paths = ([options.source] if options.source.is_file()
             else sorted(options.source.glob("replay-*.js")))
    check(bool(paths), options.source, "no input")
    totals = Counter()
    for path in paths:
        verified = audit(path, options.destination)
        totals.update(verified)
        print(path.stem, verified, flush=True)
    print("verified", len(paths), dict(totals))


if __name__ == "__main__":
    main()
