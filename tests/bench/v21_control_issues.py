"""Freeze complete original goal menus against the prior public prefix and nothing from its next reply."""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def opportunities(path):
    with gzip.open(path, "rb") as stream:
        for raw in stream:
            row = json.loads(raw)
            if row["kind"] != "dispatch":
                continue
            record = row["value"]
            public = {k: record["route"][k] for k in ("baseline", "commands", "target")}
            yield row["number"], record["action"], public


def stream_game(path, validation, events, engine, destination, ledger):
    name = path.name.removesuffix(".jsonl.gz")
    print("begin", name, file=engine.stdin)
    planned = opportunities(path)
    counts = Counter()
    for row in events(path, validation):
        if row[0] != "issue":
            print(*row, file=engine.stdin, flush=True)
            continue
        n, action = row[1], list(row[2:])
        if not action[0]:
            print(*row, file=engine.stdin, flush=True)
            counts["anchors"] += 1
        else:
            number, original, goals = next(planned)
            require((number, original) == (n, action), "moved public action")
            print(*row, json.dumps(goals, separators=(",", ":")), file=engine.stdin, flush=True)
        # No current observation can be released before the entire row has
        # been closed and read back from the independent Julia process.
        require(engine.stdout.readline().strip() == f"ready {n}", f"missing issue {name}/{n}")
        if not action[0]:
            continue
        signed = destination.readline()
        require(signed.endswith(b"\n"), "missing terminated menu row")
        item = json.loads(signed)
        require(item["step"] == n and item["capture"] == name and item["action"] == action
                and all(item[key] == goals[key] for key in goals), "opportunity changed")
        models = item["forecasts"]
        expected = item["commands"] if goals["target"] else []
        require([p["command"] for p in models] == expected, "incomplete menu")
        ledger.write(signed)
        ledger.flush()
        counts.update(dispatch=1, isolated=action[0] == 7, opportunities=bool(goals["target"]),
                      candidates=len(models), switched=bool(models and item["selected"] != action),
                      projected=item.get("compared", 0), matches=item.get("matches", 0))
    require(next(planned, None) is None, "trailing opportunity")
    return counts


def identity(args, files):
    from v21_generated_cycle import julia_sources
    source = args.source
    product = source / "julia/TddESCat"
    domain = args.experiment
    code = [*julia_sources(source), product / "Project.toml", product / "Manifest.toml",
            domain / "scripts/v21_native_solver.jl", domain / "tests/bench/v21_cap_fibers.g",
            domain / "tests/bench/v21_generated_cycle.py", args.reference / "bench/capture.py",
            Path(__file__), Path(__file__).with_suffix(".jl"),
            Path(__file__).with_name("v21_generated_freeze.jl"),
            args.controller / "ControlComparisons.jl"]
    return dict(history={p.name: digest(p) for p in files}, source={str(p): digest(p) for p in code})


def run(args):
    sys.path[:0] = [str(args.reference / "bench"), str(args.experiment / "tests/bench")]
    from capture import events, load_validator
    validator = load_validator(args.experiment)
    dataset = args.joint / "live"
    index = dataset / "identity.json"
    games = json.loads(index.read_bytes())["games"]
    require(len(set(games)) == len(games) == 25, "unexpected game list")
    archive = [dataset / (name + ".jsonl.gz") for name in games]
    before = identity(args, [index, *archive])
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    application = [args.julia, "--startup-file=no", "--history-file=no", "-O1",
                   "--project="+str(args.source / "julia/TddESCat"), Path(__file__).with_suffix(".jl"),
                   args.source, args.experiment, args.gap, args.roots, out, args.order, args.controller]
    counts, totals = {}, Counter()
    with ((out / "stderr.log").open("xb") as log, gzip.open(out / "signed.jsonl.gz", "xb", compresslevel=2) as ledger,
          subprocess.Popen(application, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, text=True) as worker):
        try:
            class Journal:
                # Open the read handle only after Julia has flushed a dispatch.
                handle = None

                def readline(self):
                    if self.handle is None:
                        self.handle = (out / "signed.jsonl").open("rb")
                    return self.handle.readline()
            journal = Journal()
            started = time.monotonic()
            for path in archive:
                name = path.name.split(".")[0]
                counts[name] = stream_game(path, validator, events, worker, journal, ledger)
                totals.update(counts[name])
                print(name, counts[name], round(time.monotonic()-started, 2), flush=True)
            worker.stdin.close()
            require(worker.stdout.read() == "" and worker.wait() == 0, "incomplete computation")
            require(journal.readline() == b"", "trailing commitment")
        except BaseException:
            if worker.poll() is None:
                worker.terminate()
            raise
        finally:
            if journal.handle is not None:
                journal.handle.close()
    require(before == identity(args, [index, *archive]), "input changed during issue")
    require(totals["dispatch"] == 7500 and totals["opportunities"] == 4279 and
            totals["candidates"] == 23100 and totals["isolated"] == 142, "changed opportunity count")
    seal = digest(out / "signed.jsonl")
    with gzip.open(out / "signed.jsonl.gz", "rb") as stream:
        require(sha256(stream.read()).hexdigest() == seal, "archived predictions changed")
    with gzip.open(out / "signed.jsonl.gz", "rb") as signs, (out / "frozen.tsv").open() as frozen:
        for raw, record in zip(signs, csv.DictReader(frozen, delimiter="\t"), strict=True):
            row = json.loads(raw)
            if row["target"]:
                entry = next(x for x in row["forecasts"] if x["command"] == row["action"])
                require(entry["generated"] == record["generated"], "signed forecast drift")
    keys = ("frozen.tsv", "programs.tsv", "conflicts.tsv", "native.txt", "signed.jsonl.gz")
    report = dict(**before, games=counts, totals=totals, order=args.order, seal=seal,
                  results={f: digest(out / f) for f in keys})
    (out / "issued.json").write_text(json.dumps(report, sort_keys=True, indent=2)+"\n")
    print("complete", seal, totals)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("reference", "experiment", "joint", "source", "controller", "output", "julia", "gap"):
        parser.add_argument(field, type=Path)
    parser.add_argument("roots")
    parser.add_argument("--order", choices=("direct", "reverse"), default="direct")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
