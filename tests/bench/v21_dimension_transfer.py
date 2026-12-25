"""Separate learning, frozen re-binding, SDK execution and assessment of holding properties."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from scripts import v21_dimension_program, v21_dimension_store, v21_holding_dimensions
from scripts.v21_dimension_program import identify, require
from scripts.v21_dimension_store import Library
from scripts.v21_holding_dimensions import choose, domain, induction, materialize, observed, readers
from tests.bench.v21_inverse_review import digest, encode, freeze, model, save
from tests.bench.v21_inverse_review_audit import Ledger, prefix_history, read, replay
from tests.bench.v21_inverse_review_run import unpack, verify_files


def starting_model(forecast):
    sealed = read(forecast)
    name = "joint_rebound"
    stage = sealed["stages"][name]
    graph = model(stage, 10000)
    require(len(graph["targets"]) == 2, "paired evidence protocol requires two disjoint domains")
    return sealed, graph, name


def fit(directory, evidence, database):
    """Filter by previously occupied target before extracting features, edges or labels."""
    prior = evidence/"inverse-review"
    verify_files(prior)
    verify_files(evidence/"inverse-control")
    forecast = unpack(evidence/"inverse-control", directory, "committed.json")
    _, graph, _ = starting_model(forecast)
    source = read(prior/"audit.json")
    identity = source["inputs"]
    require(identity["forecast"] == digest(forecast) and identity["ledger"] == digest(prior/"sdk/sdk.jsonl.gz"),
            "wrong verified evidence")
    target = min(graph["targets"])
    branches = [dict(trial=trial, state=s, choice=k, dest=d)
                for trial, s, k, d, _, _ in source["holding"]["trace"] if target in graph["states"][s]]
    token = "derive-" + identify([identity["ledger"], target])
    with Library(database) as lib:
        training = induction(lib, token, identity, graph, target, branches)
        training.update(branches=identify(branches), archive=digest(prior/"audit.json"), input=identity,
                        implementation={p.name: digest(p) for p in (Path(__file__), *(
                            Path(m.__file__) for m in (v21_dimension_program, v21_dimension_store, v21_holding_dimensions)))},
                        material=lib.catalog.export(), storage=lib.statistics())
    save(directory/"training.json", training)
    return training


def prefixes(graph, start, wanted):
    """Only the role of this traversal is to reach identical intervention origins."""
    routes = {start: []}
    todo = [start]
    missing = set(wanted)-{start}
    for state in todo:
        if not missing:
            break
        for key, after in enumerate(graph["table"][state]):
            if after not in routes and set(graph["states"][after]) != set(graph["targets"]):
                routes[after] = [*routes[state], key]
                missing.discard(after)
                todo.append(after)
    require(not missing, "unreachable intervention")
    return routes


def plans(forecast, database, training, *, mode="plan"):
    """No edge labels, future SDK samples, prior routes or prior distances are inputs."""
    frozen, graph, name = starting_model(forecast)
    stage = frozen["stages"][name]
    initial = graph["states"].index(sorted(i-1 for i in stage["question"]["start"]))
    target = max(graph["targets"])
    require(target != training["target"], "reused training target")
    with Library(database, readonly=True) as lib:
        require(all(lib.catalog.nodes.get(identify(v)) == v for v in training["material"]), "changed program")
        options, stats, differences = choose(lib, training["used"], graph, target, mode=mode)
        keys = [k for _, k in lib.proofs(training["used"])]
        require(keys == list(training["generators"].values()), "different or revoked control concept")
    routes = prefixes(graph, initial, options)
    batch = []
    for state, actions in options.items():
        for choice in range(len(graph["moves"])):
            selected = choice in actions
            path = [*routes[state], choice]
            after = graph["table"][state][choice]
            if selected:
                # Each choice of the suffix is made *only* by the restored programs.
                seen = {state}
                while set(graph["states"][after]) != set(graph["targets"]):
                    require(after not in seen and options.get(after), "no certified progress continuation")
                    seen.add(after)
                    key = options[after][0]
                    path.append(key)
                    after = graph["table"][after][key]
            batch.append(dict(stage=name, kind="held", state=state, choice=choice, cut=len(routes[state]),
                              target=target, advances=selected, remaining=None, attrs=None, path=path,
                              forecasts=freeze(graph, stage, initial, path)))
    return dict(schema=1, producer="restored_hold_properties", capture=frozen["source"], binary=frozen["binary"],
                forecast=digest(forecast), game=training["input"]["game"], programs=keys,
                target=target, training=identify(training), options=stats, differences=differences,
                plans=dict(arrivals=[], held=batch))


def run(directory, capture, bundle, database):
    training = read(directory/"training.json")
    forecast = directory/"committed.json"
    start = perf_counter_ns()
    submission = plans(forecast, database, training)
    ticket = directory/"plans.json.gz"
    with ticket.open("xb") as stream:
        stream.write(gzip.compress(encode(submission), mtime=0))
    sdk = Path(__file__).with_name("v21_inverse_review_sdk.py")
    manifest = dict(seal=digest(ticket), training=digest(directory/"training.json"),
                    cost_ns=perf_counter_ns()-start, sdk=digest(sdk))
    save(directory/"seal.json", manifest)
    subprocess.run([sys.executable, "-B", sdk, capture, forecast, bundle, ticket, directory/"sdk",
                    "--solver-commit", training["input"]["solver_commit"]], check=True)


def verify(directory, capture, database, forecast=None):
    """Recreate forecasts, then use actual branch outcomes to rebuild the held graph."""
    training = read(directory/"training.json")
    manifest = read(directory/"seal.json")
    forecast, ticket = forecast or directory/"committed.json", directory/"plans.json.gz"
    fresh = plans(forecast, database, training, mode="predict")
    require(manifest["training"] == digest(directory/"training.json") and manifest["seal"] == digest(ticket)
            and gzip.decompress(ticket.read_bytes()) == encode(fresh), "changed frozen transfer")
    original, graph, _ = starting_model(forecast)
    first, last = (read(directory/"sdk"/f"{k}.json") for k in ("start", "finish"))
    ledger = directory/"sdk/sdk.jsonl.gz"
    require(all(first[k] == last[k] for k in first)
            and first["program"] == manifest["sdk"] and first["mode"] == "offline"
            and first["capture"] == fresh["capture"] == digest(capture) and first["forecast"] == digest(forecast)
            and first["seal"] == manifest["seal"] and last["ledger"] == digest(ledger)
            and first["rust_binary"] == fresh["binary"], "rebound or unsealed inputs")
    require(all(first[k] == training["input"][k] for k in ("catalog", "sdk", "game", "solver_commit")),
            "incompatible execution environment")
    stages = original["stages"]
    prefix = prefix_history(capture, max(int(s["before"]) for s in stages.values()))
    with gzip.open(ledger) as stream:
        book = Ledger(stream)
        book.take("seal", **first)
        costs, reports, _, rows, _, _ = replay(book, stages, {"joint": {"graph": graph}}, fresh["plans"], prefix)
    require(costs == last["counts"] and len(book.samples) == last["samples"], "incorrect receipt denominators")
    branches = [dict(trial=r["trial"], state=r["source"], choice=r["key"], dest=r["after"][0]) for r in rows]
    target = fresh["target"]
    positives, classes = domain(graph, target, branches)
    stats = Counter()
    with Library(database) as lib:
        ports = readers(lib.catalog)
        _, facts = observed(lib.catalog, ports, graph, target, branches, positives)
        for index, (row, branch) in enumerate(zip(rows, branches, strict=True)):
            require(index == row["trial"] and target in graph["states"][branch["state"]], "different held target")
            truth = index in positives
            e = facts[index]
            for key in fresh["programs"]:
                require(e.get(key, "plan", "before").value is truth, "refuted transferred predicate")
                e.get(key, "predict", "before")
            baseline = e.get(ports["direct"], "filter", "before").value
            require(truth == row["advances"] and (not truth or row["completed"])
                    and all(target in graph["states"][s] for s in row["after"] if truth), "failed held execution")
            stats["positive" if truth else "negative"] += 1
            stats["false_positive_previous"] += baseline and not truth
            stats["false_negative_previous"] += truth and not baseline
            stats["advance_actions"] += len(row["after"]) if truth else 0
        token = "check-" + last["ledger"]
        _, _, bound = materialize(lib, token, last, target, branches, facts, training["signatures"])
        origins = lib.proofs(training["used"])
        for oid, key in origins:
            for ids in bound.values():
                lib.apply(oid, ids[key], "plan")
        # Withdraw an original supporting edge after transfer. The forecasts remain observed
        # quantities, but their learned control use becomes unavailable until reinstated.
        uid, = lib.db.execute("""SELECT s.id FROM source s JOIN run r ON r.id=s.run
                             WHERE r.token=? AND s.sequence=0""", (training["used"],)).fetchone()
        def supported():
            return sum(lib.supported(oid, "plan") for oid, _ in origins)

        linkage = [supported()]
        for remove in (True, False):
            change = lib.revise(uid, remove, "recheck transferred applications")
            require(set(change["recheck"]) == {oid for oid, _ in origins}, "incomplete propagation")
            lib.verify()
            linkage.append(supported())
            require(all(lib.value(ids[key])[1] is None for ids in bound.values() for _, key in origins),
                    "independent transfer observations withdrawn")
        require(linkage == [len(bound)*len(origins), 0, len(bound)*len(origins)], "stale applications")
        checked = lib.verify()
        size = lib.statistics()
    return dict(target=target, seal=manifest["seal"], ledger=last["ledger"], costs=costs,
                reports=reports["held"], tested=stats, contrasts=fresh["differences"],
                options=fresh["options"], partition_sizes=classes["partition_sizes"],
                justified_applications=linkage, checked=checked, storage=size)


def rebuild(directory, evidence, capture, database):
    """Restore a fresh materialization using archived public data only."""
    require(not database.exists(), "choose a fresh database for replay")

    def measured(row):
        return {k: v for k, v in row.items() if k not in ("elapsed_ns", "storage", "implementation")}

    with TemporaryDirectory(dir=database.parent) as tmp:
        stage = Path(tmp)
        training = fit(stage, evidence, database)
        recorded = read(directory/"training.json")
        require(measured(training) == measured(recorded), "hypotheses cannot be recovered from the first domain")
        report = verify(directory, capture, database, stage/"committed.json")
        require(encode(measured(report)) == encode(measured(read(directory/"transfer.json"))),
                "public execution or continuation conclusions differ")
        report["same_implementation"] = training["implementation"] == recorded.get("implementation")
        return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("collect", "verify"))
    parser.add_argument("evidence", type=Path)
    parser.add_argument("capture", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    output = args.directory
    if args.mode == "collect":
        require(args.bundle is not None, "the SDK requires an official bundle")
        output.mkdir(parents=True, exist_ok=False)
        fit(output, args.evidence, args.database)
        run(output, args.capture, args.bundle, args.database)
        result = verify(output, args.capture, args.database)
        save(output/"transfer.json", result)
    else:
        result = rebuild(output, args.evidence, args.capture, args.database)
    print(json.dumps({k: v for k, v in result.items() if k not in ("reports", "storage")}))


if __name__ == "__main__":
    main()
