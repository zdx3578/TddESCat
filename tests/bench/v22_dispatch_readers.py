"""Audit first actual readers of all experiments in a closed public collection.

This companion never restarts the solver or the SDK. The frozen source and
every original payment are independently verified before any label ablation.
Preview collections do not acquire official status.
"""
import argparse
from collections import Counter
from pathlib import Path

from scripts.v21_collect import save
from scripts.v22_forks import file_digest
from scripts.v22_operational import require
from tests.bench.v22_dispatch_review import aggregate
from tests.bench.v22_dispatch_sources import paid_case, screen
from tests.bench.v22_purpose_followers import VIEWS, series, tally


def reconcile(rows, openings):
    step = {r["event"]: r["step"] for r in rows}
    trials = [r for r in rows if r.get("request", {}).get("kind") == "experiment"]
    require(len(trials) == len(openings) and len(step) == len(rows), "missing or repeated experiment")
    for row, entry in zip(trials, openings, strict=True):
        request = row["request"]
        record = entry.get("reused")
        if record:
            paid = entry["markers"]["same_role"]
            require(entry["event"] == record["opened"] and paid == record["event"]
                    and step.get(paid, -1) > row["step"], "payment not after the experiment")
            record = dict(record, step=step[paid])
        require(row["event"] == entry["event"] and row["step"] == entry["step"]
                and request["proposed"] == entry["command"] and request["effect"] == entry["effect"]["id"]
                and request["served"] == (entry["service"] in ("served", "unobserved"))
                and request["reused"] == record, "incorrect public experiment or repeated use")
        entry.update(direct=request["direct"], companion=request["companion"])


def scope_stats(links, deletion):
    """Link scores. On a shared recipient they may not be added as independent gains."""
    cuts = [row["record"][deletion] for row in links if row["record"][deletion] is not None]
    report = dict(available=len(cuts), unknown=len(links)-len(cuts))
    if cuts:
        report.update(loss=aggregate(c["loss"] for c in cuts), coverage=aggregate(c["coverage"] for c in cuts),
                      projected=sum(c["match"] is not None for c in cuts),
                      disposition=dict(Counter(c["status"] for c in cuts)))
    return report


def summary(report):
    stats = {}
    for name in VIEWS:
        group = report["channels"][name]
        links = group["links"]
        require(group["totals"] == tally(links), "different shared-reader result")
        proof = [r["record"]["match"] for r in links if r["record"]["match"]]
        links_by_group = {k: dict(Counter(r["links"][k] for r in links)) for k in
                          ("early", "later", "joint", "opening", "opening_support",
                           "members", "answer", "paid_proof", "training")}
        stats[name] = dict(joint=group["totals"], links=links_by_group,
                           status=dict(Counter(r["record"]["status"] for r in links)),
                           same_members=len(proof), supports=sum(p["cited"] for p in proof),
                           alternative=sum(bool((r["record"]["match"] or {}).get("proof"))
                                           and r["opening"] in r["record"]["match"]["proof"]
                                           and not r["record"]["match"]["cited"] for r in links),
                           deletion={c: scope_stats(links, c) for c in ("single", "confirmation", "equivalent", "proof")})
    offered = report["experiments"]
    counts = dict(steps=report["steps"], offered=len(offered), direct=sum(e.get("direct", False) for e in offered),
                  companions=sum(e.get("companion", False) for e in offered),
                  correct=sum(e.get("matched") is True for e in offered),
                  contradicted=sum(e.get("matched") is False for e in offered))
    return dict(counts=counts, services=report["services"], closures=report["closures"], channels=stats)


def inspect(root, destination, build, preview):
    stamp, launch, members = screen(root, build, preview=preview)
    destination.mkdir()
    games, result = {}, {}
    for game in stamp["games"]:
        public, (case, history, _), scopes = paid_case(root, stamp, launch, members, game, load_history=True)
        evidence = series(public, case["rows"], history)
        reconcile(case["rows"], evidence["experiments"])
        require(not evidence["candidates"], "unpaid candidate in actual history")
        evidence.update(game=game, commitment=case["commitment"], prefix=case["prefix"], authority=case["authority"])
        path = destination/(game+".json")
        save(path, evidence)
        result[game] = summary(evidence)
        games[game] = dict(report=file_digest(path), summary=result[game])
        print(game, result[game]["counts"], result[game]["closures"], flush=True)
        del case, scopes, history, evidence
    require(file_digest(root/"manifest.json") == stamp["manifest"], "source changed during replay")
    output = dict(source=stamp, games=games, totals=aggregate(result.values()), new_runs=0, control_credit=False)
    save(destination/"summary.json", output)
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--build", required=True)
    p.add_argument("--preview", action="store_true")
    args = p.parse_args()
    result = inspect(args.root.resolve(strict=True), args.destination, args.build, args.preview)
    print(result["totals"]["counts"], file_digest(args.destination/"summary.json"))
