"""Certify the second discovery without the earlier pair teacher or its artifacts."""
import argparse
from itertools import product
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

from scripts.v22_failure_algebra import Diagram, generalize, require
from tests.bench import v22_failure_sets as engine
from tests.bench.v22_failure_reduce import forbid, old_programs, solve
from tests.bench.v22_failure_transfer import replay


def check_trace(gate, item):
    rows = engine.freeze(item["rows"])
    goals = tuple(item["goals"])
    tasks = tuple(solve(rows, goals))
    require(len(tasks) == 1 and tasks[0][0] == tuple(range(len(rows))),
            "not a minimal failed task")
    _, deletion, made = tasks[0]
    require(deletion == tuple(item["deletion"]) and made is not None
            and made == tuple(engine.freeze(item[key]) for key in ("complete", "term", "reused")),
            "unreproducible derivation")
    base = old_programs(len(rows[0]))
    for index, program in enumerate(deletion):
        for position, row in enumerate(rows):
            if position != index:
                local = Diagram((row,))
                require(local.output(local.evaluate(base[program])[1]) == (goals[position],),
                        "deletion has no witness")
    gate.begin(Diagram(rows))
    complete, fragment, reuse = made
    require(gate.section(complete) == goals and gate.section(reuse) == goals,
            "native execution mismatch")
    gate.compute(fragment)
    return fragment


def assemble(gate, report):
    patterns, rebuilt, sources = [], [], set()
    for method in report["methods"]:
        pattern = engine.freeze(method["pattern"])
        occupied, games = set(), set()
        for kind, result in (("parents", patterns), ("rebuild", rebuilt)):
            pair = method[kind]
            if not pair:
                require(kind == "rebuild", "missing initial support")
                continue
            terms = []
            for item in pair:
                require(item["game"] in report["training"] and item["game"] not in games
                        and occupied.isdisjoint(item["frames"]), "invalid source reuse")
                occupied.update(item["frames"])
                games.add(item["game"])
                terms.append(check_trace(gate, item))
            require(len(terms) == 2 and generalize(*terms) == pattern, "invalid generalization")
            result.append(pattern)
        # Audit a full active prefix against the original AND rebuilt supporting frames.
        sources.update(occupied)
    diagram = Diagram(product(range(3), repeat=3))
    return dict(training=report["training"], report=engine.digest(report),
                old=engine.compile_family(gate, diagram, []),
                generated=engine.compile_family(gate, diagram, patterns),
                rebuilt=engine.compile_family(gate, diagram, rebuilt),
                frames=sorted(sources), restored=len(rebuilt))


def certify(gap, reports):
    checker = Path(engine.__file__).with_suffix(".g").resolve()
    with subprocess.Popen([str(gap), "-A", "-q", "-b", "--quitonbreak", str(checker)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
        try:
            gate = engine.Gate(process)
            folds = [assemble(gate, report) for report in reports]
            require(gate.call("done") == ["done"], "missing terminal response")
            process.stdin.close()
            require(process.stdout.read() == "" and process.wait() == 0, "native check failed")
            return dict(folds=folds, meter=gate.meter, versions=gate.versions[1:],
                        trace=gate.trace.hexdigest())
        finally:
            if process.poll() is None:
                process.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("lessons", nargs=2, type=Path)
    args = parser.parse_args()
    with patch("tests.bench.v22_failure_teaching.learn_one", forbid), \
         patch("scripts.v22_failure_algebra.failures", forbid), \
         patch("scripts.v22_failure_algebra.separate", forbid), \
         patch("tests.bench.v22_failure_sets.verify_support", forbid):
        seal = certify(args.gap.resolve(), [json.loads(path.read_text()) for path in args.lessons])
        result = replay(json.loads(args.index.read_text()), args.root, seal)
    print(json.dumps(dict(native=seal, report=result), sort_keys=True))
