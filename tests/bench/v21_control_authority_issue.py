"""Check the predecessor chain and request admissible fixed-target contacts. No intervention results here."""

import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from tests.bench import v21_control_authority_segment as segment
from tests.bench import v21_control_extensions_compile as compile_points
from tests.bench import v21_control_extensions_issue as historical
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import canonical, digest, require, save

VIEWS = {
    "level": "29219b45e9c4efd762ada07c107ec9c68cb1fb3729cc12eb2f7c45b2ad65abf6",
    "segment": "a3ff675c51f54a80deb4f23bfe6f03139121978021ea16ba02d9b7bcc20fa3b5",
}


def views(folder, points):
    memo = []
    program = Path(segment.__file__)
    for name, code in VIEWS.items():
        seal = folder/name/"signed.json"
        require(digest(seal) == code, "changed predictor record")
        meta = read(seal)
        raw = folder/name/"models.jsonl.gz"
        require(meta["mode"] == name and meta["forecasts"] == digest(raw) and meta["source"] == digest(program)
                and meta["predictor"] == digest(program.with_suffix(".jl")) and
                meta["registration"] == digest(points/"registered.json"), "changed command effects")
        memo.append(records(raw))
    return zip(*memo, strict=True)


def sources():
    root = Path(__file__).resolve().parents[2]
    project = root/"julia/TddESCat"
    code = [project/file for file in ("Project.toml", "Manifest.toml")]
    code.extend(sorted((project/"src").glob("*.jl")))
    code.extend(sorted((root/"gap/ActionCognition").rglob("*.g*")))
    paths = [Path(__file__), Path(__file__).with_suffix(".jl")]
    return {str(p.relative_to(root)): digest(p) for p in code+paths}


def requests(args):
    series = compile_points.openings(args.public, args.frozen)
    tickets = compile_points.public_points(args.points)
    last = None
    cursor = 0
    for (q, ledger, fixed), proof, source in zip(series, tickets, views(args.views, args.points), strict=True):
        expected = historical.requests(q, proof)
        for r in source:
            require(r["prefix"] == q["prefix"] and r["ticket"] == stamp(proof) and
                    [m["command"] for m in r["models"]] == expected, "detached historical model")
        role = "absent" if not fixed else fixed["reason"]
        code = dict(step=q["step"], prefix=q["prefix"], stream=q["stream"], role=role,
                    target=stamp(q["target"]), anchor=fixed["command"] if fixed else None, baseline=q["baseline"],
                    original=stamp(q["commands"]), image=q["image"], effects=list(map(stamp, source)))
        if role != "fallback" or 6 not in q["menu"]:
            require(not expected, "unsolicited inquiry")
            yield code, None
            continue
        signature = q["stream"], q["segment"]
        reset = last != signature
        if reset:
            cursor = 0
        require(cursor <= len(ledger.examples), "lost history")
        history = [dict(step=e.step, command=e.command, menu=e.menu, before=e.before.hex())
                   for e in ledger.examples[cursor:]]
        cursor, last = len(ledger.examples), signature
        payload = {k: q[k] for k in ("step", "menu", "extent", "before", "target", "baseline", "commands")}
        payload.update(anchor=code["anchor"], history=history, reset=reset)
        payload["views"] = [dict(models=s["models"], available=s["available"] if expected else
                                 list(map(str, range(q["segment"], q["step"])))) for s in source]
        yield code, payload


def issue(args):
    program = Path(__file__).with_suffix(".jl")
    cmd = segment.runner(args.julia, program, args.order)
    folder = args.output
    folder.mkdir(parents=True)
    path = folder/"requests.jsonl.gz"
    counts = Counter()
    code = sources()
    with (writer(path) as emit, (folder/"stderr.log").open("xb") as log,
          subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True) as worker):
        for bound, payload in requests(args):
            modes = []
            if payload is not None:
                print(canonical(payload).decode(), file=worker.stdin, flush=True)
                line = worker.stdout.readline()
                require(line.endswith("\n"), "missing Julia answer")
                raw = json.loads(line)
                modes = raw["modes"]
                require(raw["step"] == bound["step"] and len(modes) == len(VIEWS) and
                        all(r["granted"] is False for r in modes), "wrong question or dispatch")
                counts.update(asked=1, observations=len(payload["history"]))
            emit(dict(bound, views=dict(zip(VIEWS, modes))), flush=True)
            counts.update(openings=1, fixed=bound["role"] != "absent")
            if counts["openings"] % 1000 == 0:
                print(counts, flush=True)
        worker.stdin.close()
        require(not worker.stdout.read() and worker.wait() == 0 and sources() == code, "unfinished series")
    save(folder/"signed.json", dict(counts=counts, sources=code, views=VIEWS, journal=digest(path),
                                    original=digest(args.public), target=digest(args.frozen/"frozen.json")))
    print(digest(folder/"signed.json"), counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("public", "frozen", "points", "views", "output", "julia"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--order", choices=("direct", "reverse"), default="direct")
    issue(parser.parse_args())
