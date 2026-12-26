"""Replay only already-settled evidence. Segment mode is an ablation of same-level memory."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from tests.bench import v21_control_extensions_compile as compile_points
from tests.bench import v21_control_extensions_issue as historical
from tests.bench.v21_control_cap_inputs import records, stamp, writer
from tests.bench.v21_control_protocol import Forecast, canonical, digest, identity, require, save
from tests.bench.v21_cross_control_protocol import PUBLIC, opening
from tests.bench.v21_unseen_protocol import Issue, events


def runner(binary, program, *args):
    root = Path(__file__).resolve().parents[2]
    return [binary, "--history-file=no", "--startup-file=no", "--compiled-modules=existing", "-O1",
            "--threads=1", "--project="+str(root/"julia/TddESCat"), program, *args]


def forecast(row, q, commands, known):
    require(all(q[k] == row[k] for k in ("step", "segment", "image", "menu"))
            and [f["command"] for f in row["models"]] == commands, "mismatched command batch")
    frame = opening(q)
    sources = {str(i) for i in known}
    require(row["available"] == sorted(sources), "different prior evidence reach")
    return {tuple(f["command"]): Forecast.parse(f, frame, sources) for f in row["models"]}


def replay(args):
    require(digest(args.public) == PUBLIC, "changed public input")
    games = identity(args.joint)["games"]
    prescribed = compile_points.public_points(args.points)
    inputs = zip(records(args.public), prescribed, strict=True)
    folder = args.output
    folder.mkdir(parents=True)
    script = Path(__file__).with_suffix(".jl")
    cmd = runner(args.julia, script, args.order)
    costs = Counter()
    path = folder/"models.jsonl.gz"
    with (writer(path) as emit, (folder/"stderr.log").open("xb") as log,
          subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True) as worker):
        for game in games:
            pending = []
            known = set()
            prior, command = None, None
            segment = -1
            for item in events(args.joint/"live"/(game+".jsonl.gz")):
                if not isinstance(item, Issue):
                    require(command is not None, "receipt without issue")
                    if not item.aligned or not 1 <= command[0] <= 6:
                        segment = item.step
                        reusable = (args.mode == "level" and prior is not None
                                    and prior.current[1:4] == item.current[1:4])
                        if not reusable:
                            pending.clear()
                            known.clear()
                        pending.append(("resume" if reusable else "begin", segment, item.height, item.width,
                                        item.image.hex(), *item.menu))
                    else:
                        require((prior.height, prior.width) == (item.height, item.width), "different extent")
                        known.update((item.step-1, item.step))
                        pending.append(("known", item.step, *command, item.pixels.hex(), *item.menu))
                    prior = item
                    continue
                command = item.command
                if command[0] == 0:
                    continue
                q, ticket = next(inputs)
                require((game, segment, item.step, command, prior.image.hex(), prior.menu)
                        == (q["game"], q["segment"], q["step"], tuple(q["action"]), q["before"], tuple(q["menu"])),
                        "different official predecessor")
                commands = historical.requests(q, ticket)
                costs.update(openings=1, exposures=bool(commands), questions=len(commands))
                if commands:
                    for line in pending:
                        costs[line[0]] += 1
                        print(*line, file=worker.stdin)
                    pending.clear()
                    print("ask", item.step, canonical(commands).decode(), file=worker.stdin, flush=True)
                    raw = worker.stdout.readline()
                    require(raw.endswith("\n"), "unfinished isolated read")
                    row = json.loads(raw)
                    forecast(row, q, commands, known)
                else:
                    row = dict(step=q["step"], segment=q["segment"], image=q["image"], menu=q["menu"], models=[],
                               available=[])
                emit(dict(row, prefix=q["prefix"], ticket=stamp(ticket)), flush=True)
            print(game, costs, flush=True)
        worker.stdin.close()
        require(not worker.stdout.read() and worker.wait() == 0 and next(inputs, None) is None, "incomplete replay")
    save(folder/"signed.json", dict(mode=args.mode, counts=costs, source=digest(Path(__file__)), predictor=digest(script),
                                    registration=digest(args.points/"registered.json"), forecasts=digest(path)))
    print(digest(folder/"signed.json"), costs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("joint", "public", "points", "output", "julia"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--order", choices=("direct", "reverse"), default="direct")
    parser.add_argument("--mode", choices=("level", "segment"), required=True)
    replay(parser.parse_args())
