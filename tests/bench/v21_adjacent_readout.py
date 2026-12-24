"""Ablate only the second anti-unification on real, already issued commands."""
from collections import Counter
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np


def compare(root, julia):
    identity = json.loads((root / "identity.json").read_bytes())
    script = Path(__file__).with_suffix(".jl")
    lines = []
    with tempfile.TemporaryFile(mode="w+") as source:
        for game in identity["games"]:
            command = None
            with gzip.open(root / f"{game}.jsonl.gz") as records:
                for line in records:
                    event = json.loads(line)
                    kind, number, value = event["kind"], event["number"], event["value"]
                    if kind == "dispatch":
                        command = value["action"]
                        print("command", *command, file=source)
                    elif kind == "receipt":
                        frames = np.asarray(value["frame"], dtype=np.uint8)
                    elif kind == "settlement":
                        aligned = int(value.get("continuous", False))
                        print("observe", number, aligned, *frames.shape[1:], frames.tobytes().hex(), file=source)
                        if aligned:
                            lines.append((game, number, command, value))
        source.seek(0)
        result = subprocess.run([str(julia), "--startup-file=no", str(script)], stdin=source,
                                stdout=subprocess.PIPE, text=True, check=True)
    fields = ("changed", "narrow_covered", "narrow_exact", "narrow_predicted", "narrow_hits",
              "covered", "exact", "predicted", "hits", "added", "added_hits", "lost", "lost_hits", "promotions")
    totals = Counter()
    actions = {}
    samples = {}
    for (game, number, command, actual), row in zip(lines, result.stdout.splitlines(), strict=True):
        stats = dict(zip(fields, map(int, row.split()), strict=True))
        if any(stats[name] != actual[name] for name in ("changed", "covered", "exact", "predicted", "hits")):
            raise ValueError(f"Forecast changed at {game} {number}")
        changed = int(stats["changed"] > 0)
        stats.update(steps=1, nonempty=changed, gained_exact=changed * int(stats["exact"] > stats["narrow_exact"]),
                     lost_exact=changed * int(stats["exact"] < stats["narrow_exact"]),
                     narrow_changed_exact=changed * stats["narrow_exact"], changed_exact=changed * stats["exact"],
                     differing=int(stats["added"] + stats["lost"] > 0))
        totals.update(stats)
        actions.setdefault(str(command[0]), Counter()).update(stats)
        for label in ("gained_exact", "lost_exact"):
            if stats[label]:
                samples.setdefault((label, command[0]), dict(game=game, step=number, action=command, **stats))
    return dict(totals=totals, by_action=actions, examples=list(samples.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("julia", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = compare(args.capture, args.julia)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(report["totals"])
