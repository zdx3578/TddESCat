"""Recheck a committed comparison and study a new reader on real public support rows."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v19_retrospective import run_discovery_julia
from scripts.v14_public_validation import minimal_distinction_cover
from scripts.v20_target_audit import require
from scripts.v21_cover_revisions import checked_deletion, interface, replay_trials, truth_losses
from scripts.v21_revision_transfer import menu_problems, reopen, training_rows, validate
from scripts.v21_support_preservation import support_problems
from tests.bench.v14_computation_process import canonical, digest


def recheck(data, revision, knowledge, targets):
    """Only use original launches. No edits, task menu, success or timing is an oracle."""
    identities, tasks, supports, gaps, missing = [], [], [], {}, {}
    require(data["scope"] == "committed_comparison", "Historical input is not a publication")
    for name, path in (("edits", revision), ("knowledge", knowledge)):
        capture = reopen(path)
        identities.append(capture["identity"])
        training = training_rows(capture, edits=name == "edits")
        training.pop("inputs")
        require(canonical(training) == canonical(data[name]), "Different source, ledger or published child")
    for path in targets:
        capture = reopen(path)
        identities.append(capture["identity"])
        game = capture["game"]
        menus, gaps[game] = menu_problems(capture)
        visible, _, missing[game] = support_problems(capture)
        tasks.extend(menus)
        supports.extend(visible)
    require(all(len(set(r[k] for r in identities)) == len(identities) for k in ("game", "receipts"))
            and canonical(identities) == canonical(data["launches"]), "Shared root or changed launch")
    require(canonical(tasks + supports) == canonical(data["problems"]) and canonical(gaps) == canonical(data["gaps"])
            and canonical(missing) == canonical(data["support_gaps"]), "Omitted row, changed binding or changed gap")
    stats = validate(data["edits"], data["knowledge"], tasks + supports, data["result"])
    require(canonical(data["report"]) == canonical(stats), "Report mismatch")
    return supports


def split(supports):
    # Select only by the observed incidence, never by an expected saving.
    # An empty row is a witnessed successful strategy and must not vanish.
    rows, training, seen = [], [], set()
    for p in sorted(supports, key=lambda r: (r["game"], digest(r))):
        losses = [[j for j, absent in enumerate(b["missing"], 1) if absent] for b in p["bindings"]]
        problem = dict(game=p["game"], id=digest(p), rows=losses, events=[b["event"] for b in p["bindings"]])
        rows.append(problem)
        if len(training) < 4 and p["game"] not in seen and any(
                set(a) < set(b) and len(b) <= 10 for a in losses for b in losses):
            training.append(dict(problem, kind=("all", "any")[len(training) % 2]))
            seen.add(p["game"])
    targets = [r for r in rows if r["game"] not in seen]
    require(len(training) == 4 and targets, "Missing disjoint training or transfer roots")
    return dict(sources=training, targets=targets)

READERS = [dict(kind=k, threshold=t) for k, t in (("all", 1), ("any", 1), ("all", 2), ("count", 1), ("weighted", 1))]


def verify_cut(task, call, rule):
    # Enumerate only distinguishable columns on these small held-out tasks.
    # Independent of Julia's analytical two-threshold implication test.
    require(call["status"] == "generated" and canonical(call["rule"]) == canonical(rule),
            "Wrong reader projection or parent")
    reader, cut = rule["reader"], call["cut"]
    rows, sources = task["rows"], task["events"]
    retained = cut["kept"]
    n = len(rows)
    require(len(sources) == n and len(set(sources)) == n and retained and len(set(retained)) == len(retained)
            and all(type(i) is int and 1 <= i <= n for i in retained)
            and call["kept_events"] == [sources[i-1] for i in retained], "Changed source identity")
    positions = cut["recovery"]
    require(len(positions) == n and all(type(i) is int and 1 <= i <= len(retained) for i in positions)
            and cut["unsatisfied"] == [i for i, r in enumerate(rows, 1) if len(r) < reader["threshold"]],
            "Bad recovery indices or threshold")
    columns = sorted(set().union(*map(set, rows)))
    require(len(columns) <= 16, "Exhaustive checker budget exceeded")
    kind = reader["kind"]
    if kind == "weighted":
        require(retained == list(range(1, n+1)) and positions == retained, "Lost weighted source order")
    observe = {"all": all, "any": any, "count": sum, "weighted": tuple}[kind]
    for bits in range(1 << len(columns)):
        selected = {c for i, c in enumerate(columns) if bits & (1 << i)}
        raw = [len(selected.intersection(r)) >= reader["threshold"] for r in rows]
        small = [raw[i-1] for i in retained]
        require(observe(raw) == observe(small), "Changed reader answer")
        for i, restored in enumerate(positions):
            if i+1 in retained:
                require(small[restored-1] == raw[i], "Invalid retained representative")
            else:
                value = small[restored-1]
                require(observe([value, raw[i]]) == observe([value]), "Invalid deletion explanation")
    expected = minimal_distinction_cover(rows, sources) if reader == READERS[0] else None
    require(canonical(call["answer"]) == canonical(expected), "Changed first private witness")
    return n-len(retained), 1 << len(columns)


def validate_transfer(packet, result):
    roots = [dict(id=s["id"], reader=dict(kind=s["kind"], threshold=1), rows=s["rows"]) for s in packet["sources"]]
    require(len(roots) == 4 and [s["kind"] for s in packet["sources"]] == ["all", "any"]*2
            and len({s["game"] for s in packet["sources"]}) == 4
            and {s["game"] for s in packet["targets"]}.isdisjoint(s["game"] for s in packet["sources"])
            and packet["targets"], "Reused training roots")
    model = result["model"]
    trials = replay_trials(roots)
    require(canonical(model["trials"]) == canonical(trials)
            and canonical(result["regenerated"]) == canonical(model)
            and canonical(result["updated"]) == canonical(result["after"])
            and canonical(result["removed"]) == canonical(result["base"]), "Edit or removal not reproducible")
    groups = {kind: [r for r in trials["trials"] if r["reader"]["kind"] == kind] for kind in ("all", "any")}
    direct = checked_deletion(groups["all"], model["direct"])
    changed = model["changed"]
    body = dict(version=1, interface=interface(), operation="reader_difference")
    require(changed["status"] == "generated" and changed["initial"]["status"] == "missing_reader"
            and canonical(changed["body"]) == canonical(body) and changed["definition"] == digest(body),
            "Unexpected generator change")
    # At least one actual collision must defeat every old reader-blind condition.
    require(any(a["feasible"] == b["feasible"] and a["accepted"] != b["accepted"]
                for a in groups["all"] for b in groups["any"]), "No demonstrated failure")
    for kind, sub in zip(("any", "all"), changed["programs"], strict=True):
        checked_deletion(groups[kind], sub)
    metrics = Counter()
    for task, base, edited in zip(packet["targets"], result["base"], result["updated"], strict=True):
        require(task["id"] == base["id"] == edited["id"], "Transferred another problem")
        metrics["tasks"] += 1
        metrics["rows"] += len(task["rows"])
        for reader, old, new in zip(READERS, base["calls"], edited["calls"], strict=True):
            require(canonical(reader) == canonical(old["reader"]) == canonical(new["reader"]), "Changed consumer")
            tests = truth_losses(reader)
            if tests == direct["condition"]:
                verify_cut(task, old, dict(direct, reader=reader))
                require(canonical(old["cut"]) == canonical(new["cut"]), "Original reader regressed")
            else:
                require(old == dict(reader=reader, status="unavailable"), "Old generator received the edit")
                metrics["new_reader_bindings"] += 1
            rule = dict(version=1, reader=reader, condition=tests, method=changed["definition"])
            saved, count = verify_cut(task, new, rule)
            metrics["assignments"] += count
            metrics["checked"] += 1
            metrics[f'{reader["kind"]}_{reader["threshold"]}_saved'] += saved
    return dict(metrics)


def study(data, revision, knowledge, targets):
    supports = recheck(data, revision, knowledge, targets)
    packet = split(supports)
    result = run_discovery_julia("v21_observation_transfer.jl", packet)
    return dict(scope="offline_reader_reinduction", source=canonical(data), packet=packet, result=result,
                metrics=validate_transfer(packet, result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "revision", "knowledge", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--targets", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    require(not args.output.exists() and all(not args.output.resolve().is_relative_to(p.resolve())
            for p in (args.revision, args.knowledge, *args.targets)), "Use a new output outside all captures")
    report = study(json.loads(args.source.read_bytes()), args.revision, args.knowledge, args.targets)
    with args.output.open("x") as f:
        json.dump(report, f, ensure_ascii=False)
    print(json.dumps(report["metrics"], sort_keys=True))
