"""Retrospective finite incidence experiment. The learner did not see this extra evidence."""
from collections import defaultdict
from pathlib import Path
import argparse
import json
import subprocess
import tomllib
from tests.bench.v21_quotient_intervene import read_trial
from tests.bench.v21_quotient_live import RESET, ROOT, digest, require


def encode(observation, source, closure, summary):
    rows = observation["evidence"]
    require(digest(closure / observation["archive"]) == observation["sha256"], "modified intervention")
    game = observation["game"]
    path = source / "public" / (game + ".jsonl.gz")
    require(digest(path) == summary["captures"][game], "modified trajectory")
    events = read_trial(path, 50)
    index = next(i for i, (issue, _, _) in enumerate(events) if issue.command != RESET
                 and issue.step == observation["step"])
    before = events[index-1][2]
    endpoints = {tuple(site): group for group, members in enumerate(observation["endpoint_classes"])
                 for site in members}
    require(len(endpoints) == len(rows) == observation["aligned"], "missing public endpoint")
    yield str(len(rows))
    for row in rows:
        column, line = row["site"]
        colour = before.image[line * before.width + column]
        raw = [column, line, colour, int(row["matches"]), endpoints[column, line]]
        for horizontal, vertical, old, value in row["projected"]:
            require(before.image[vertical * before.width + horizontal] == old, "stale projected edit")
            raw.extend((horizontal, vertical, value))
        yield " ".join(map(str, raw))


def run(config, source, closure):
    settings = tomllib.loads(config.read_text())
    archive = json.loads((closure / "summary.json").read_bytes())
    summary = json.loads((source / "summary.json").read_bytes())
    require(archive["complete"] and archive["source"] == digest(source / "summary.json")
            and summary["identity"]["config"] == digest(config), "unmatched capture")
    cases = defaultdict(list)
    for row in archive["observations"]:
        cases[row["game"], tuple(row["offset"]), row["reading"]].append(row)
    pairs = [(earlier, later) for group in cases.values()
             for earlier, later in zip(group, group[1:]) if later["step"] == earlier["step"] + 1]
    lines = [str(len(pairs))]
    for earlier, later in pairs:
        lines.append(f"{earlier['game']} {earlier['step']} {later['step']}")
        for item in (earlier, later):
            lines.extend(encode(item, source, closure, summary))
    executable = (config.resolve().parent / settings["runtime"]["julia"]).resolve(strict=True)
    subprocess.run([str(executable), "--startup-file=no", str(ROOT / "tests/bench/v21_quotient_role.jl"),
                    str(config.resolve())], input="\n".join(lines) + "\n", text=True, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("config", "source", "closure"):
        parser.add_argument(field, type=Path)
    run(**vars(parser.parse_args()))
