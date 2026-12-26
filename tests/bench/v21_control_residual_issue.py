"""Ask the public Julia predictor for extra, fixed commands. Never read experimental branches here."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from tests.bench.v21_control_cap_inputs import records, stamp, writer
from tests.bench.v21_control_protocol import Forecast, canonical, digest, identity, legal, require, save
from tests.bench.v21_cross_control_protocol import PUBLIC, opening
from tests.bench.v21_target_control_check import match_sources
from tests.bench.v21_unseen_protocol import Issue, events


AGENDA = "e3d3fb285fee3f2baf6645eafe5ca7ed5198a268ad8845d2e53f0e6e78216040"
ENDPOINTS = "3816a0e92b902edd191f9bee3f3e51465d4e70c09b2e07ca1d5f7caa8998369a"


def planned(public, queries, frozen):
    require(digest(public) == PUBLIC and digest(frozen/"frozen.json") == AGENDA, "different commitments")
    match_sources(frozen, queries)
    terms = records(queries/"questions.jsonl.gz")
    proof = records(frozen/"predicates.jsonl.gz")
    agenda = records(frozen/"agenda.jsonl.gz")
    for q, compiled, predicates, enrolled in zip(records(public), terms, proof, agenda, strict=True):
        require(all((r["step"], r["stream"]) == (q["step"], q["stream"])
                    for r in (compiled, predicates, enrolled)) and enrolled["prefix"] == q["prefix"]
                and predicates["proof"] == stamp(compiled) and enrolled["predicates"] == stamp(predicates),
                "moved nomination")
        plans = []
        for n, (term, form, choice) in enumerate(zip(compiled["queries"], predicates["queries"],
                                                   enrolled["answers"], strict=True)):
            if choice["command"] is None:
                continue
            selected = form["candidates"][choice["selected"]]
            if selected["origin"] != "history":
                continue
            binding = term["extra"][selected["extra"]]
            require(selected["command"] == binding["command"] == choice["command"]
                    and choice["target"] == stamp(term["target"]) and "rejected" not in binding,
                    "changed selected historical preimage")
            plans.append((n, term, binding))
        yield q, plans, enrolled


def demands(q, plans):
    if not plans:
        return []
    commands = list(dict.fromkeys(tuple(c) for c in q["commands"] if 1 <= c[0] <= 6))
    for _, _, claim in plans:
        cmd = tuple(claim["command"])
        if cmd not in commands:
            commands.append(cmd)
    before = opening(q)
    require(all(legal(list(c), before) == c and c[0] != 7 for c in commands), "unavailable query")
    return list(map(list, commands))


def readback(q, commands, result):
    require(all(q[k] == result[k] for k in ("game", "step", "action", "image"))
            and [m["command"] for m in result["models"]] == commands, "incorrect model binding")
    sources = {str(i) for i in range(q["step"])}
    before = opening(q)
    values = {}
    for raw in result["models"]:
        c = legal(raw["command"], before)
        require(c not in values and c[0] != 7, "duplicate or isolated forecast")
        values[c] = Forecast.parse(raw, before, sources)
    if commands:
        for previous in q["local"]["forecasts"]:
            c = tuple(previous["command"])
            old = Forecast(previous["status"], frozenset(tuple(e[1:]) for e in previous["edits"]),
                           frozenset(tuple(e[1:]) for e in previous["held"]))
            require(values[c] == old, "old public commitment changed")
    return values


def sources(root, source):
    project = source/"julia/TddESCat"
    code = {str(p.relative_to(source)): digest(p) for p in sorted((project/"src").rglob("*.jl"))}
    for path in (project/"Project.toml", project/"Manifest.toml"):
        code[str(path.relative_to(source))] = digest(path)
    scripts = (Path(__file__), Path(__file__).with_suffix(".jl"), Path(__file__).with_name("v21_generated_freeze.jl"),
               root/"scripts/v21_native_solver.jl", root/"tests/bench/v21_cap_fibers.g",
               root/"julia/TddESCat/src/ControlComparisons.jl")
    return dict(model=stamp(code), reader={p.name: digest(p) for p in scripts})


def stream(args):
    games = identity(args.joint)["games"]
    sequence = planned(args.public, args.queries, args.frozen)
    root = Path(__file__).resolve().parents[2]
    code = sources(root, args.source)
    out = args.output
    out.mkdir(parents=True)
    app = [args.julia, "--startup-file=no", "--history-file=no", "--threads=1", "--compiled-modules=existing",
           "-O1", "--project="+str(args.source/"julia/TddESCat"), Path(__file__).with_suffix(".jl"),
           args.source, root, args.gap, args.roots, out, args.order]
    counts = Counter()
    journal = out/"answers.jsonl.gz"
    with (writer(journal) as send, (out/"stderr.log").open("xb") as log,
          subprocess.Popen(app, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True) as worker):
        handle = None
        try:
            for game in games:
                print("begin", game, file=worker.stdin)
                prior = None
                for event in events(args.joint/"live"/(game+".jsonl.gz")):
                    if not isinstance(event, Issue):
                        prior = event
                        print(event.wire(), file=worker.stdin, flush=True)
                        continue
                    if not event.command[0]:
                        print(event.wire(), file=worker.stdin, flush=True)
                        require(worker.stdout.readline().strip() == f"ready {event.step}", "unclosed reset")
                        continue
                    q, plans, binding = next(sequence)
                    require((game, event.step, event.command, prior.image.hex(), prior.menu) ==
                            (q["game"], q["step"], tuple(q["action"]), q["before"], tuple(q["menu"])),
                            "wrong recorded prefix")
                    commands = demands(q, plans)
                    print(event.wire(), canonical(commands).decode(), file=worker.stdin, flush=True)
                    require(worker.stdout.readline().strip() == f"ready {event.step}", "unclosed forecast")
                    if handle is None:
                        handle = (out/"extra.jsonl").open("rb")
                    raw = handle.readline()
                    require(raw.endswith(b"\n"), "truncated model result")
                    result = json.loads(raw)
                    readback(q, commands, result)
                    send(dict(result, prefix=q["prefix"], issue=stamp(binding)), flush=True)
                    counts.update(openings=1, selected=len(plans), contacts=len(commands), queried=bool(commands),
                                  rechecked=len(q["local"]["forecasts"]) if commands else 0)
                print(game, counts, flush=True)
            worker.stdin.close()
            require(not worker.stdout.read() and worker.wait() == 0 and not handle.readline(),
                    "incomplete supplemental forecasts")
        except BaseException:
            worker.stdin.close()
            raise
        finally:
            if handle is not None:
                handle.close()
    require(next(sequence, None) is None and digest(out/"frozen.tsv") == ENDPOINTS and
            code == sources(root, args.source), "changed original series or predictor")
    save(out/"issued.json", dict(schema="residual.issue.v1", history=PUBLIC, agenda=AGENDA, endpoints=ENDPOINTS,
                                 source=code, artifact=digest(journal), counts=counts))
    print(digest(out/"issued.json"), counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("joint", "public", "queries", "frozen", "source", "output", "julia", "gap"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("roots")
    parser.add_argument("--order", choices=("direct", "reverse"), default="direct")
    stream(parser.parse_args())
