"""Rebuild each method and consumer from original captures before pinning pure statistics."""
from collections import Counter
import gzip
import json
from statistics import median

from scripts.v21_capture_identity import file_digest
from scripts.v22_method_trials import PAIRS, PURPOSE, withdrawal
from scripts.v22_methods import ROOT_GRAPH, flat
from scripts.v22_operational import digest, require
from tests.bench.v22_gain_tasks import population, tasks
from tests.bench.v22_method_audit import revision, verify
from tests.bench.v22_task_cut import ROUNDS


def load(path):
    return json.loads(path.read_bytes())


def recheck(folder, pop, stage, graphs, ancestor):
    directory = folder/stage
    frozen, report = load(directory/"frozen.json"), load(directory/"report.json")
    seal, book = file_digest(directory/"frozen.json"), directory/"trace.jsonl.gz"
    games = pop["rounds"][stage]
    require(frozen == dict(purpose=PURPOSE, stage=stage, source=ancestor, graphs=graphs, pairs=PAIRS,
                           games={g: pop["captures"][g] for g in games}), "wrong frozen method")
    require(report["seal"] == seal and file_digest(book) == report["trace"], "altered panel")
    with gzip.open(book) as stream:
        windows = [json.loads(line) for line in stream]
    entries = iter(part for group in windows for part in group["trace"])
    sequence = iter(windows)
    closed, consumed = [], []
    costs = {k: Counter() for k in graphs}

    def recover(q):
        entry = next(entries)
        require(entry["question"] == digest(q), "wrong witness or reordered definition")
        program = entry["program"]
        for k, graph in graphs.items():
            row = program["proofs"][k]
            require(verify(graph, q, row) == program["gains"], "inconsistent generated scores")
            costs[k].update(row["work"])
        closed.append(program["proofs"]["candidate"])
        return program

    def use(window):
        require(digest(next(sequence)) == digest(window), "wrong dependent partition")
        consumed.extend(digest([e["question"], e["consumed"]]) for e in window["trace"])

    per_game = dict(tasks(games, pop["captures"], recover, use))
    totals = sum(map(Counter, per_game.values()), Counter())
    require(next(sequence, None) is None and next(entries, None) is None and closed and
            digest(consumed) == report["consumers"] and per_game == report["games"] and
            dict(totals) == report["totals"], "unbound original evidence")
    if "parent" in graphs:
        cost = report["cost"]
        for name in graphs:
            rows = cost["samples"][name]
            require(len(rows) == PAIRS*2 and all(
                all(r[x] == costs[name][x] for x in ("reads", "nodes", "visits")) and
                0 < r["generation_ns"]+r["execution_ns"] <= r["wall_ns"] <= r["elapsed_ns"]
                for r in rows), "benchmarked a different program")
            require(cost["medians"][name] == {k: median(r[k] for r in rows) for k in rows[0]},
                    "timing summary mismatch")
        old, new = (cost["medians"][k] for k in ("parent", "candidate"))
        require(old["visits"] > new["visits"], "no reduced work")
        if stage.endswith("review"):
            require(new["generation_ns"]+new["execution_ns"] < old["generation_ns"]+old["execution_ns"]
                    and new["elapsed_ns"] < old["elapsed_ns"], "no actual cost improvement")
    return report, closed


def release(folder):
    pop, status = population(), load(folder/"status.json")
    require(status["complete"] and status["stage"] == "methods" and
            file_digest(folder/"manifest.json") == status["manifest"] and load(folder/"population.json") == pop,
            "unsealed method run")
    graph = ROOT_GRAPH
    current, trace = recheck(folder, pop, ROUNDS[0], {"candidate": graph}, None)
    profiles, lineage = [], []
    end = status["started_ns"]
    for review, use in zip(ROUNDS[1::2], ROUNDS[2::2], strict=True):
        proposal = load(folder/(review+".proposal.json"))
        grant = load(folder/(review+".verdict.json"))
        require(end < proposal["proposed_ns"] < grant["verified_ns"] < status["ended_ns"]
                and proposal["closed"] == digest(current) and proposal["purpose"] == PURPOSE,
                "future evidence in parent")
        end = grant["verified_ns"]
        edit = proposal["modifier"]
        revision(graph, trace, edit)
        profiles.append([r["profile"] for r in trace])
        candidate = edit["graph"]
        graphs = dict(candidate=candidate, parent=graph)
        if graph != ROOT_GRAPH:
            graphs["fixed"] = ROOT_GRAPH
        checked, _ = recheck(folder, pop, review, graphs, digest(proposal))
        require(grant == dict(verified_ns=end, closed=digest(current), review=digest(checked),
                              generator=digest(candidate), proposal=digest(proposal),
                              accepted=True, authority="calculation_only"), "missing review")
        current, trace = recheck(folder, pop, use, graphs, digest(grant))
        lineage.append(dict(grant, consumed=current["consumers"], next_source=digest(current)))
        require(lineage == load(folder/(use+".lineage.json")), "substituted parent or use")
        graph = candidate
    summary = status["summary"]
    require(summary["lineage"] == lineage and summary["graph"] == graph and summary["control"] is False
            and summary["archive"] == pop["archive"] and withdrawal(lineage) == load(folder/"withdrawals.json"),
            "unverified authorization")
    # Only bounded integer data can cross into the native interpreter.
    # No generated source, game identifiers, answers or event labels.
    lines = [str(len(profiles))]
    for table in profiles:
        lines.append(" ".join(map(str, [len(table), *flat(table)])))
    lines.append(" ".join(map(str, [len(graph), *flat(graph)])))
    return ("\n".join(lines)+"\n").encode("ascii")
