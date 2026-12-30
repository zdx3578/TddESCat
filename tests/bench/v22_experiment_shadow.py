"""Replay one archived command per prefix and audit discovery before reading its result.

Run with the repository's native Python and a new output directory. Archive
selection and dispatch are fixed, including comparability. The comparison
measures conditional agreement on complete groups, never online control.
"""
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]/p) for p in ("", "python/src", "scripts")]

import numpy as np
from scripts.v22_generated_reads import original
from scripts.v22_generated_routes import frozen_effects, scope_of
from scripts.v22_operational import digest, require
from scripts.v22_search_experiments import CATALOG, discover
from tddesc_tools.run import runtime_paths, julia_command, julia_environment
from tests.bench.v22_observed_use import emit, frame, material

ROOT = Path(__file__).resolve().parents[2]
MODES = ("no_discovery", "no_failure", "no_opportunity")
BUDGET = 50


def quotas(index, *, limit=BUDGET):
    """The public dispatch ordinal counts all actions, including excluded ones."""
    require(type(limit) is int and limit in (BUDGET, 300), "unregistered history")
    previous = defaultdict(int)
    for i, row in enumerate(index, 1):
        n, archive = row["number"], row["archive"]
        require(row["i"] == i and type(n) is int and previous[archive] < n <= limit,
                "changed dispatch ordinal")
        previous[archive] = n
        yield dict(i=i, remaining=limit+1-n)


def route_for(effects, command, remaining):
    """Recompute the ordinary competitor without using the Julia route as evidence.

    In this experiment a single command, no outstanding plans and no service
    history leave only the original gain, group count and stable table order.
    """
    if remaining <= 1:
        return None

    def rank(e):
        weights = [len(a["sources"]) for a in e["evidence"]]
        n = sum(weights)
        gain = (n-max(weights))*len(e["members"])/n if n == len(e["sources"]) else 0
        return gain, len(weights)

    effect = max((e for e in effects.values() if e["rivals"]), key=rank, default=None)
    if effect is None:
        return None
    scope = scope_of(dict(kind="experiment", command=command, effect=effect, plan=None))
    return dict(kind="experiment", command=command, scope=scope,
                proof=digest([scope, effect["sources"], None]), effect=effect,
                trial=dict(answers=[a["value"] for a in effect["evidence"]]))


def prospective(i, before, samples, prior, menu, command, remaining, build, *, waiting_protocol=True, reachability=False,
                extensions=False, discrimination=False):
    require(command[0] in menu and command[0] in range(1, 7), "illegal archived command")
    effects = frozen_effects(samples, prior, command)
    projections = {tuple(command): effects}
    route = route_for(effects, command, remaining)

    def solve(mode):
        from scripts.v22_search_reach import Scope
        return discover(samples, prior, [command], {}, mode, remaining, route, projections=projections,
                        pending={} if waiting_protocol else None, discrimination=discrimination,
                        scope=Scope((), {}, {} if extensions else None) if reachability else None)

    found = solve("shadow")
    choice = found["choice"]
    anchor = samples[0].before if samples else before
    protected = digest([list(prior.shape), sha256(prior.tobytes(order="F")).hexdigest()])
    plan = dict(version=1, before=before, anchor=anchor, build=build, catalog=CATALOG,
                mode="shadow", menu=sorted(set(menu)), protection=dict(remaining=remaining, image=protected),
                reads=[anchor]+[s.event for s in samples], origins=[None]*len(choice["sources"]) if choice else [],
                proposal_inventory=[list(command)], offers=[], **found)
    controls = {m: solve(m) for m in MODES}
    for mode, row in controls.items():
        alt = row["choice"]
        require(not alt or mode not in ("no_discovery", "no_"+alt["trigger"]), "ineffective removal")
    return dict(i=i, command=command, route=route, plan=plan, controls=controls)


def compare(choice, windows):
    require(choice["phase"] == 0 and choice["sites"] and choice["values"], "invalid terminal claim")
    if len(choice["values"]) != 1:
        return "multiple"
    actual = {int(windows[-1][i-1]) for i in choice["sites"]}
    require(choice["values"] != [choice["reference"]], "missing contrast")
    if actual == set(choice["values"]):
        return "candidate_only"
    return "reference_only" if actual == {choice["reference"]} else "neither"


def check(frames, index, budgets, issues, build, *, limit=BUDGET, waiting_protocol=True, reachability=False,
          extensions=False, discrimination=False):
    samples = []
    before = previous = last = None
    frames, budgets, issues = map(iter, (frames, budgets, issues))
    index = list(index)
    for meta, planned in zip(index, quotas(index, limit=limit), strict=True):
        i = meta["i"]
        row, budget, issue = next(frames, None), next(budgets, None), next(issues, None)
        require(row and budget and issue and row["i"] == i and
                budget == planned and type(budget["remaining"]) is int and
                budget["remaining"]+meta["number"] == limit+1, "missing prefix or changed budget")
        prior = frame(row["prior"])
        if row["reset"]:
            samples, before = [], "a"+str(i)
        else:
            require(previous is not None and last == meta["archive"] and np.array_equal(prior, previous),
                    "changed frame continuity")
        expected = prospective(i, before, samples, prior.reshape(64, 64), row["menu"], row["command"],
                               budget["remaining"], build, waiting_protocol=waiting_protocol, reachability=reachability,
                               extensions=extensions, discrimination=discrimination)
        require(digest(expected) == digest(issue), f"changed prospective experiment at {i}")
        # Only after the full prospect and each removal agree can we open the response.
        receipt = next(frames, None)
        require(receipt and receipt["i"] == i and receipt["windows"], "unbound receipt")
        windows = [frame(x) for x in receipt["windows"]]
        plan = expected["plan"]
        choice = plan["choice"]
        yield dict(i=i, reset=row["reset"], status=plan["status"], counts=plan["counts"],
                   problem=choice and choice["problem"], trigger=choice and choice["trigger"],
                   sites=len(choice["sites"]) if choice else 0, result=choice and compare(choice, windows),
                   controls={k: r["status"] for k, r in expected["controls"].items()})
        event = dict(event_id="r"+str(i), before_ref=before)
        samples.append(original(event, row["command"], prior, windows))
        previous, before, last = windows[-1], event["event_id"], meta["archive"]
    require(all(next(items, None) is None for items in (frames, budgets, issues)), "extra experiment rows")


def audit(output, build, *, limit=BUDGET):
    from scripts.v22_step_contract import (
        waiting_supplied, reachability_supplied, extensions_supplied, discrimination_supplied,
    )
    registration = json.loads((output/"registration.json").read_bytes())
    require(digest(registration) == build, "changed shadow producer")
    waiting_protocol = waiting_supplied(registration["commit"])
    index = map(json.loads, (output/"index.jsonl").read_text().splitlines())
    status, counts, causes, problems = Counter(), Counter(), Counter(), set()
    controls, results = {mode: Counter() for mode in MODES}, defaultdict(Counter)
    sites = segments = 0
    with ((output/"frames.jsonl").open() as frames, (output/"quotas.jsonl").open() as budgets,
          (output/"shadow.jsonl").open() as issues, (output/"checked.jsonl").open("x") as checked):
        for row in check(map(json.loads, frames), index, map(json.loads, budgets), map(json.loads, issues),
                         build, limit=limit, waiting_protocol=waiting_protocol,
                         reachability=reachability_supplied(registration["commit"]),
                         extensions=extensions_supplied(registration["commit"]),
                         discrimination=discrimination_supplied(registration["commit"])):
            emit(checked, row)
            segments += int(row["reset"])
            status[row["status"]] += 1
            counts.update(row["counts"])
            for mode, label in row["controls"].items():
                controls[mode][label] += 1
            if cause := row["trigger"]:
                causes[cause] += 1
                problems.add(row["problem"])
                sites += row["sites"]
                results[cause][row["result"]] += 1
    require(sum(causes.values()) == status["shadow"] and not status["proposal"], "unpriced authority")
    return dict(segments=segments, status=status, counts=counts, trigger=causes, distinct_problems=len(problems),
                sites=sites, complete_group_outcomes=results, removal_status=controls)


def sealed(path):
    with path.open("rb") as src:
        return file_digest(src, "sha256").hexdigest()


def main(output, *, long=False):
    limit, archive = BUDGET, material
    if long:
        from tests.bench.v22_observed_long import material as archive
        limit = 300
    output.mkdir(parents=True, exist_ok=False)
    source = archive(output)
    with (output/"index.jsonl").open() as index, (output/"quotas.jsonl").open("x") as budgets:
        for quota in quotas(map(json.loads, index), limit=limit):
            emit(budgets, quota)
    scripts = [Path(__file__), Path(__file__).with_suffix(".jl")]
    scripts.append(Path(sys.modules[archive.__module__].__file__))
    inputs = {p.name: sealed(p) for p in sorted(output.iterdir())}
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    provenance = dict(commit=commit, scripts={p.name: sealed(p) for p in scripts},
                      budget=limit, inputs=inputs, dispatches=0, retention=False)
    with (output/"registration.json").open("x") as out:
        emit(out, provenance)
    build = digest(provenance)
    runtime = runtime_paths(ROOT)
    command = julia_command(ROOT, runtime, "-O0", "--compiled-modules=existing", str(scripts[1].resolve()),
                             str(output), build)
    start = perf_counter_ns()
    with (output/"native.log").open("xb") as log:
        subprocess.run(command, cwd=ROOT, env=julia_environment(runtime), stdout=log, stderr=log, check=True)
    native = perf_counter_ns()-start
    proof = audit(output, build, limit=limit)
    require(sum(proof["status"].values()) == source["comparable"], "incomplete shadow replay")
    files = {p.name: sealed(p) for p in sorted(output.iterdir())}
    require(all(files[k] == v for k, v in inputs.items())
            and all(sealed(p) == provenance["scripts"][p.name] for p in scripts)
            and digest(json.loads((output/"registration.json").read_bytes())) == build,
            "changed prospective input or auditor")
    with (output/"experiment-shadow.json").open("x") as report:
        emit(report, dict(kind="archived_single_command_shadow", dispatches=0, formal_acceptance=False,
                          budget=limit, source=source, provenance=provenance, build=build,
                          native_ns=native, elapsed_ns=perf_counter_ns()-start, files=files, **proof))
    print(output/"experiment-shadow.json")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--long", action="store_true", help="use the fixed 300-dispatch archives")
    args = parser.parse_args()
    main(args.output.resolve(), long=args.long)
