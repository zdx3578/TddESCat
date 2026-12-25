"""Seal the public schedule, five source variants and development-only rule bank."""

from collections import Counter
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
import argparse
import json
import platform
import subprocess
import sys
import time
import tomllib

from tests.bench import v21_cap_stream, v21_generated_cycle
from tests.bench.v21_generated_cycle import julia_sources
from tests.bench.v21_unseen_protocol import (
    ARMS, BATCHES, RESET, Issue, Lineage, canonical, development, digest, events, require, save,
)

HERE = Path(__file__).resolve().parent
POLICY = HERE / "v21_unseen_policy.json"
POLICY_DIGEST = "4fec7b80b6f1d31d61e3cf877eba9227160e6ad6d0d2de4362d4250e72b2cf55"


def policy():
    require(digest(POLICY) == POLICY_DIGEST, "unregistered trial policy")
    data = json.loads(POLICY.read_bytes())
    require(tuple(data["arms"]) == ARMS, "arm mismatch")
    return data


def checked_history(experiment, profile, games):
    identities = {}
    for batch in BATCHES:
        root = development(experiment, batch)
        records = {path.name: digest(path) for path in sorted(root.glob("*.jsonl.gz"))}
        require(set(records) == {game + ".jsonl.gz" for game in games}, "missing development source")
        require(sha256(canonical(records)).hexdigest() == profile["development"][batch],
                "development batch changed")
        identities[batch] = records
    return identities


def identities(options):
    profile = policy()
    experiment = Path(options["experiment"])
    suite = experiment / "config/acceptance/arc_public25.toml"
    require(digest(suite) == profile["suite_sha256"], "suite order changed")
    games = tomllib.loads(suite.read_text())["game_ids"]
    require(len(games) == len(set(games)) == profile["games"], "changed sample count")
    inventory = Path(options["bundle"]) / "offline_public_games_manifest.json"
    require(digest(inventory) == profile["inventory_sha256"], "public catalog mismatch")
    history = checked_history(experiment, profile, games)
    code = {}
    for arm in ("route", "marker", "main"):
        base = Path(options[arm])
        files = {p.name: digest(p) for p in julia_sources(base)}
        if arm == "main":
            require(set(profile["main_includes"]) <= set(files), "main lacks protocol 41 programs")
        require(sha256(canonical(files)).hexdigest() == profile[arm + "_sha256"],
                f"wrong {arm} snapshot")
        code[arm] = dict(files=files, project={name: digest(base / "julia/TddESCat" / name)
                                                for name in ("Project.toml", "Manifest.toml")})
    bench = Path(options["bench"])
    files = [HERE / "v21_generated_freeze.jl", Path(v21_generated_cycle.__file__), Path(v21_cap_stream.__file__),
             experiment / "tests/bench/v21_cap_stream.py", experiment / "scripts/v21_native_solver.jl",
             experiment / "tests/bench/v21_cap_fibers.g",
             Path(options["julia"]), Path(options["gap"]), Path(sys.executable),
             *(bench / name for name in ("capture.py", "score.py", "goals.toml")),
             *sorted(p for p in HERE.glob("v21_unseen_*") if p.is_file())]
    return dict(games=games, history=history, code=code, inputs={str(p): digest(p) for p in files},
                python=platform.python_version(), machine=platform.node(),
                sdk={name: version(name) for name in ("arc-agi", "arcengine", "numpy")})


def command(options, arm, *tail):
    root = Path(options[arm if arm in ("route", "main") else "marker"])
    script = "v21_unseen_extract.jl" if arm == "extract" else "v21_unseen_engine.jl"
    return [options["julia"], "--startup-file=no", "--history-file=no", "-O1",
            "--project=" + str(root / "julia/TddESCat"), str(HERE / script), str(root), *map(str, tail)]


def bank_sources(bank, allowed=None):
    labels = set()
    rules = set()
    with bank.open() as stream:
        for line in stream:
            item = json.loads(line)
            require(item["signature"] not in rules and item["receipts"], "empty or repeated development rule")
            rules.add(item["signature"])
            for receipt in item["receipts"]:
                key = receipt["event"]
                require(key.startswith("dev/") and (allowed is None or key in allowed),
                        "unregistered development evidence")
                labels.add(key)
    require(rules and labels, "no observed rules for injection")
    return labels


def feed(engine, experiment, history, index, budget):
    approved = set()
    counts = Counter()
    for batch in BATCHES:
        for name, source in sorted(history[batch].items()):
            print("begin", source, file=engine)
            lineage = Lineage()
            previous = None
            steps = 0
            for item in events(development(experiment, batch) / name):
                print(item.wire(), file=engine)
                if isinstance(item, Issue):
                    key = lineage.identify(previous, item)
                    if item.command == RESET:
                        counts["resets"] += 1
                    else:
                        index.write(b"".join(key))
                        steps += 1
                else:
                    lineage.boundary(previous, item)
                    previous = item
                    if item.aligned:
                        approved.add(f"dev/{source}/{item.step}")
                        counts["continuous"] += 1
            require(steps == budget, f"incomplete history {batch}/{name}")
            counts["commands"] += steps
            counts["captures"] += 1
        print("indexed", batch, dict(counts), flush=True)
    return approved, counts


def register(root, options):
    root.mkdir(parents=True, exist_ok=False)
    source = identities(options)
    save(root / "preflight.json", dict(start_ns=time.time_ns(), options=options, source=source))
    bank = root / "rules.jsonl"
    index = root / "known.bin"
    launch = command(options, "extract", bank)
    with (root / "extract.log").open("xb") as log, index.open("xb") as stream:
        with subprocess.Popen(launch, stdin=subprocess.PIPE, stdout=log, stderr=log, text=True) as process:
            approved, counts = feed(process.stdin, Path(options["experiment"]), source["history"],
                                    stream, policy()["commands"])
            process.stdin.close()
            require(process.wait() == 0, "rule export failed")
    prior = bank_sources(bank, approved)
    require(identities(options) == source, "input changed during registration")
    record = dict(policy=policy(), options=options, source=source, extraction=launch, counts=counts,
                  known=digest(index), rules=digest(bank), development_sources=len(prior), sealed_ns=time.time_ns())
    save(root / "registered.json", record)
    seal = digest(root / "registered.json")
    print("registered", root, seal, flush=True)
    return seal


def read_registration(root, seal):
    path = root / "registered.json"
    require(digest(path) == seal, "registration digest changed")
    record = json.loads(path.read_bytes())
    require(record["policy"] == policy(), "policy changed after registration")
    require(record["known"] == digest(root / "known.bin") and record["rules"] == digest(root / "rules.jsonl"),
            "development index or frozen rules changed")
    require(identities(record["options"]) == record["source"], "registered inputs changed")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registration", type=Path)
    for name in ("experiment", "bench", "route", "marker", "main", "julia", "gap", "bundle"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--gap-root", required=True)
    args = vars(parser.parse_args())
    root = args.pop("registration").resolve()
    options = {k: str(v.resolve(strict=True)) if isinstance(v, Path) else v for k, v in args.items()}
    register(root, options)


if __name__ == "__main__":
    main()
