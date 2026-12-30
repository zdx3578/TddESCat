"""Read-only recheck of a completed methods stage, without native calls or a solver."""
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median
import sys

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root/"python/src"), str(root/"scripts"), str(root)]

from scripts.v21_capture_identity import file_digest
from tests.bench.v22_gain_tasks import population, tasks
from tests.bench.v22_method_audit import normal_form, revision, verify
from tests.bench.v22_revision_review import review_revisions
from tests.bench.v22_task_cut import ROUNDS
from tests.bench.v22_transfer_audit import digest, require
from tests.bench.v22_transfer_evidence import load

PURPOSE = "total_single_valued_history_gain"
PAIRS = 4
WORK = ("reads", "nodes", "visits")


def audit_cost(cost, work):
    samples = cost["samples"]
    fields = {*WORK, "sent", "received", "execution_ns", "generation_ns", "wall_ns", "elapsed_ns"}
    require(samples.keys() == work.keys(), "changed comparison group")
    means = {}
    for graph, rows in samples.items():
        require(len(rows) == 2*PAIRS and all(set(row) == fields and
                all(type(v) is int and v >= 0 for v in row.values())
                and all(row[k] == work[graph][k] for k in WORK) for row in rows),
                "changed measured generator population")
        means[graph] = {k: median(r[k] for r in rows) for k in fields}
    parent, child = means["parent"], means["candidate"]
    fewer = child["visits"] < parent["visits"]
    faster = child["generation_ns"]+child["execution_ns"] < parent["generation_ns"]+parent["execution_ns"]
    service = child["elapsed_ns"] < parent["elapsed_ns"]
    require(cost["medians"] == means and cost["fewer_visits"] is fewer and
            cost["faster_compute"] is faster and cost["faster_service"] is service,
            "changed assessment or cost gate")
    return fewer and faster and service


def review_panel(folder, pop, stage, candidate, parent=None, source=None):
    directory = folder/stage
    cases = pop["rounds"][stage]
    report = load(directory, "report.json")
    pin = load(directory, "frozen.json", report["seal"])
    graphs = dict(candidate=candidate)
    if parent is not None:
        graphs["parent"] = parent
        if parent != normal_form(set()):
            graphs["fixed"] = normal_form(set())
    require(pin == dict(purpose=PURPOSE, stage=stage, source=source, graphs=graphs,
                        games={g: pop["captures"][g] for g in cases}, pairs=PAIRS), "different method authorization")
    book = directory/"trace.jsonl.gz"
    require(file_digest(book) == report["trace"], "changed comparison trace")
    works = {k: Counter() for k in graphs}
    closed, consumption = [], []
    with gzip.open(book, "rt", encoding="utf-8") as stream:
        stored = map(json.loads, stream)
        row, offset = next(stored, None), 0

        def resolve(question):
            nonlocal offset
            require(row and offset < len(row["trace"]), "missing separating read")
            step = row["trace"][offset]
            offset += 1
            program = step["program"]
            require(step["question"] == digest(question) and set(program["proofs"]) == set(graphs),
                    "changed gain question or supplier")
            for name, graph in graphs.items():
                proof = program["proofs"][name]
                gains = verify(graph, question, proof)
                require(gains == program["gains"], "unverified separating gain")
                works[name].update({k: proof["work"][k] for k in WORK})
            closed.append(program["proofs"]["candidate"])
            return program

        def consume(expected):
            nonlocal row, offset
            require(digest(expected) == digest(row) and offset == len(row["trace"]), "different actual read")
            consumption.extend(digest([t["question"], t["consumed"]]) for t in row["trace"])
            row, offset = next(stored, None), 0

        games = dict(tasks(cases, pop["captures"], resolve, consume))
        require(row is None and closed and len(closed) == len(consumption), "surplus or unused method")
    totals = sum((Counter(g) for g in games.values()), Counter())
    require(games == report["games"] and dict(totals) == report["totals"]
            and totals["paid"] == 50*len(cases) and digest(consumption) == report["consumers"]
            and type(report["oracle_ns"]) is int and report["oracle_ns"] >= 0, "inconsistent method payments")
    if parent is None:
        require(report["cost"] is None, "parent compared before proposal")
    else:
        passed = audit_cost(report["cost"], works)
        require(report["cost"]["fewer_visits"] and (passed or stage.endswith("_use")),
                "unqualified method adoption")
    return report, closed


def audit_withdrawal(steps, trials):
    """Delete each ancestor and every descendant but preserve the independent fixed derivation."""
    all_nodes = {"fixed", *("answer-"+str(i) for i in range(len(steps)))}
    for step in steps:
        all_nodes.update(step[k] for k in ("closed", "review", "generator", "consumed"))
    require(len(trials) == len(steps), "missing ancestor withdrawal")
    for i, (step, result) in enumerate(zip(steps, trials, strict=True)):
        absent = {step["closed"]}
        for child in steps[i:]:
            absent.update((child["generator"], child["consumed"]))
        require(result == dict(root=step["closed"], retired=sorted(absent), retained=sorted(all_nodes-absent)),
                "unverified fallback or surviving descendant")


def review_panels(folder, pop, status):
    summary = status["summary"]
    graph = normal_form(set())
    parent, examples = review_panel(folder, pop, ROUNDS[0], graph)
    steps = []
    last = summary["started"]
    require(status["started_ns"] < last and tuple(pop["rounds"]) == ROUNDS, "different start or split")
    for study, application in zip(ROUNDS[1::2], ROUNDS[2::2], strict=True):
        proposed = load(folder, study+".proposal.json")
        require(proposed["purpose"] == PURPOSE and proposed["closed"] == digest(parent)
                and last < proposed["proposed_ns"], "changed parent examples")
        proposal = proposed["modifier"]
        revision(graph, examples, proposal)
        result = proposal["graph"]
        require(proposal["site"] and result != graph, "no generator change")
        verified, _ = review_panel(folder, pop, study, result, graph, digest(proposed))
        grant = load(folder, study+".verdict.json")
        last = grant["verified_ns"]
        require(proposed["proposed_ns"] < last < status["ended_ns"] and grant == dict(verified_ns=last,
                closed=digest(parent), review=digest(verified), generator=digest(result), proposal=digest(proposed),
                accepted=True, authority="calculation_only"), "changed goal, authority, validity or chronology")
        parent, examples = review_panel(folder, pop, application, result, graph, digest(grant))
        steps.append(dict(grant, consumed=parent["consumers"], next_source=digest(parent)))
        require(load(folder, application+".lineage.json") == steps, "unauthorized gain history")
        graph = result
    audit_withdrawal(steps, load(folder, "withdrawals.json"))
    require(summary["scope"] == PURPOSE and summary["archive"] == pop["archive"] and summary["graph"] == graph
            and summary["committed_generations"] == summary["withdrawal_checks"] == len(steps)
            and summary["control"] is False and summary["lineage"] == steps, "incorrect generator summary")
    return len(steps)


def check(folder):
    status = load(folder, "status.json")
    require(status["schema"] == 22 and status["complete"] is True and status["stage"] == "methods",
            "open method trial or wrong stage")
    manifest = load(folder, "manifest.json", status["manifest"])
    verifier = manifest["verifier"]
    versions = manifest["config"]["versions"]
    pop = population()
    require(manifest["stage"] == "methods" and verifier["dirty"] is False
            and manifest["backend"]["versions"] == [versions[k] for k in ("gap", "cap", "finsets_for_cap")]
            and sorted(manifest["games"]) == sorted(pop["captures"]) and load(folder, "population.json") == pop
            and len(set(pop["captures"].values())) == 25, "changed population or unpinned backend")
    generations = review_panels(folder, pop, status)
    current = manifest["config"]["solver_protocol"] >= 57
    published = status["summary"].get("observed_revisions")
    require(current == (published is not None) == ("v22_revision_study.py" in verifier["scripts"]),
            "missing or retrospective revision evidence")
    checked = None
    if current:
        directory = folder/"revisions"
        require(published["report"] == file_digest(directory/"report.json"), "changed revision report")
        from scripts.v22_phase_contract import availability_at, contract_at, projection_at
        pin = verifier["commit"], manifest.get("source_sha256")
        from scripts.v22_fibre_contract import contract_at as method_protocol_at
        protocol = method_protocol_at(verifier["commit"], manifest.get("source_sha256"))
        original = load(directory, "report.json")
        require((protocol == 8) == (original.get("method_protocol") == 8), "unverified method study version")
        checked = review_revisions(directory, pop, Path(manifest["build_root"]),
                                   strict_regions=contract_at(*pin), strict_availability=availability_at(*pin),
                                   strict_projection=projection_at(*pin))
        require(digest(checked) == digest(published), "wrong observed revision results")
    require(load(folder, "status.json") == status and file_digest(folder/"manifest.json") == status["manifest"],
            "trial changed during review")
    return dict(commit=verifier["commit"], archive=pop["archive"], gain_generations=generations,
                observed_revisions=checked, clocks="checked_reported_samples_only", control=False)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.directory.resolve(strict=True)), ensure_ascii=False))
