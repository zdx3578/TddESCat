"""Freeze one new method beside the five pinned public forecasts and check every old column."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib


def require(value, reason):
    if not value:
        raise ValueError(reason)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def imports(root):
    return (root / "bench").resolve()


def julia_sources(source):
    base = (source / "julia/TddESCat/src").resolve()
    found = set()
    pending = [base / "AdjacentEffects.jl"]
    while pending:
        path = pending.pop()
        if path in found:
            continue
        require(path.is_relative_to(base), "Unexpected include path")
        found.add(path)
        pending.extend((path.parent / s).resolve() for s in
                       re.findall(r'\binclude\("([^"]+\.jl)"\)', path.read_text()))
    return sorted(found)


def verify_frozen(previous, current):
    with previous.open("rb") as prior, current.open("rb") as new:
        for i, (x, y) in enumerate(zip(prior, new, strict=True)):
            fields = y.rstrip(b"\n").rsplit(b"\t", 1)
            require(len(fields) == 2 and fields[0]+b"\n" == x and fields[1], f"Historical column changed at {i}")
            require(i > 0 or fields[1] == b"generated", "Unexpected trial method")


def capture(args, history, dest):
    from capture import events, load_validator

    dest.mkdir()
    validator = load_validator(args.experiment)
    driver = Path(__file__).with_name("v21_generated_freeze.jl")
    inputs = [*julia_sources(args.source), driver, Path(__file__), args.experiment / "scripts/v21_native_solver.jl",
              args.experiment / "tests/bench/v21_cap_fibers.g", args.experiment / "tests/bench/v21_cap_stream.py"]
    inputs.extend(path for path in sorted(imports(args.reference).iterdir()) if path.is_file())
    archives = sorted(history.glob("*.jsonl.gz"))
    counts = Counter()
    code = {p.name: digest(p) for p in inputs}
    receipts = {p.name: digest(p) for p in archives}
    require(len(inputs) == len(code) and len(archives) == len(receipts), "Colliding source name")
    launch = [args.julia, "--startup-file=no", "-O1", str(driver), str(args.source), str(args.experiment),
              args.gap, args.gap_root, str(dest)]
    with subprocess.Popen(launch, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as worker:
        try:
            for path in archives:
                print("begin", path.name.split(".")[0], file=worker.stdin)
                for row in events(path, validator):
                    print(*row, file=worker.stdin, flush=True)
                    if row[0] == "issue":
                        require(worker.stdout.readline().strip() == f"ready {row[1]}", "Unsealed prediction")
                        counts["dispatch" if row[2] else "reset"] += 1
                    else:
                        counts["continuous"] += row[2]
            worker.stdin.close()
            require(not worker.wait(), "Julia freeze failed")
        except BaseException:
            if worker.poll() is None:
                worker.terminate()
            raise
    require(code == {p.name: digest(p) for p in inputs}, "Source changed during freeze")
    require(receipts == {p.name: digest(p) for p in archives}, "Public records changed")
    phases = {name: digest(dest / name) for name in ("ordered.tsv", "order-scores.tsv") if (dest / name).exists()}
    require(len(phases) in (0, 2), "incomplete ordered commitment")
    (dest / "manifest.json").write_text(json.dumps(dict(code=code, captures=receipts, counts=counts, phases=phases,
                                                       frozen=digest(dest / "frozen.tsv")), indent=2)+"\n")


def evaluate(job):
    args, name = job
    import cycle
    import score

    src = args.experiment / (cycle.CONTEXT / "joint/live" if name == "joint" else cycle.HISTORY / name)
    baseline = args.output / (name + "-baseline")
    dest = args.output / name
    archived = args.reference / "evidence" / name
    cycle.prepare(archived, baseline)
    capture(args, src, dest)
    verify_frozen(baseline / "frozen.tsv", dest / "frozen.tsv")
    for filename in ("rebuild.tsv", "conflicts.tsv"):
        require((baseline / filename).read_bytes() == (dest / filename).read_bytes(), f"Drift in {filename}")
    # The scorer and the independent native gap computation take the same
    # list of method names. No archived arm is replaced or counted twice.
    old = score.METHODS
    try:
        score.METHODS = (*old, "generated")
        import gaps
        gaps.METHODS = score.METHODS
        sys.argv = ["score.py", str(args.experiment), str(src), str(baseline),
                    "--candidate", str(dest), "--method", "generated", "--baseline-method", "context"]
        score.main()
        sys.argv = ["gaps.py", str(args.experiment), str(src), str(dest), args.gap, args.gap_root]
        gaps.main()
    finally:
        score.METHODS = old
    goals = tomllib.loads((imports(args.reference) / "goals.toml").read_text())["replay"]
    result = cycle.summarize(dest, 95, goals)
    expected = cycle.read(archived / "review.json")
    measured = cycle.read(dest / "review.json")
    require(all(expected["methods"][k] == measured["methods"][k] for k in old), "Changed baseline")
    print(name, measured["methods"]["generated"], flush=True)
    return name, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("reference", "experiment", "source", "output"):
        parser.add_argument(key, type=Path)
    for key in ("julia", "gap", "gap_root"):
        parser.add_argument(key)
    parser.add_argument("--jobs", type=int, default=1, choices=range(1, 5))
    args = parser.parse_args()
    sys.path.insert(0, str(imports(args.reference)))
    import cycle
    args.output.mkdir(parents=True)
    with ProcessPoolExecutor(args.jobs) as workers:
        results = dict(workers.map(evaluate, [(args, name) for name in cycle.BATCHES]))
    passed = all(v["threshold_and_no_pooled_regression"] for v in results.values())
    report = dict(mode="trial", method="generated", baseline="context", percent=95,
                  fixed_history_pass=passed, independent_generalization="untested",
                  live_control="untested", generator_transfer="untested", batches=results)
    (args.output / "cycle.json").write_text(json.dumps(report, indent=2)+"\n")
    check = subprocess.run([sys.executable, "-B", str(imports(args.reference) / "readiness.py"), str(args.output),
                            "--target", "robust"])
    verdict = cycle.read(args.output / "readiness-robust.json")
    require(verdict["fixed_history_pass"] is passed and check.returncode == (0 if passed else 2),
            "Gate disagreement")
    return check.returncode


if __name__ == "__main__":
    raise SystemExit(main())
