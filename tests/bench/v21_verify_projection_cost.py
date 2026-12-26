"""Recompute the real command witnesses and work counts without Julia or GAP."""
from collections import defaultdict
import gzip
import json
from pathlib import Path
import sys

from scripts.v14_public_prefix import continuous_history
from scripts.v21_action_category import require
from scripts.v21_process_audit import ProcessAudit, pixels
from scripts.v21_projection import command, partition
from tests.bench.check_real_public import checked_opportunities, frozen_history_priority, frozen_offer_ranking


def revisit(row, outcome):
    audit = ProcessAudit()
    prior = None
    for event, response in row["prefix"]:
        if prior:
            plan = audit.prepare(event, prior, None)
            aligned = continuous_history(event, prior, response)
            frames = tuple(map(pixels, response["frame"])) if aligned else ()
            if aligned:
                audit.projections.observe(plan[0], prior, response, plan[4], frames, event["event_id"])
            audit.observe(plan, event["event_id"], aligned, frames)
        prior = response
    proof = outcome["proof"]
    event = row["dispatch"]
    plan = audit.prepare(event, prior, None)
    witness = dict(revisits=proof, endpoint_projections=[], candidates=[])
    audit.projections.verify(witness, dict(reads=proof["sources"]), event, prior, plan[0], plan[4])

    def choose(arb):
        selected, _, _ = frozen_offer_ranking([p for p in arb["candidates"] if p.get("ready", True)],
                                              set(arb["ranking_ready"]), arb["service_index"],
                                              priority=frozen_history_priority(arb), compatible=True,
                                              arbitration=arb, check_report=False)
        return selected

    arb = row["arbitration"]
    old, new = choose(arb), choose(dict(arb, revisits=proof))
    require(old["action"] == arb["choice"]["action"], "Original rank could not be recovered")
    resolved = set(map(tuple, proof["resolved"]))
    require(command(old) in resolved and command(new) not in resolved, "Counterfactual did not reopen exploration")
    return dict(old=command(old), alternative=command(new), resolved=len(resolved), sources=len(proof["sources"]),
                classes=proof["classes"], conflicts=proof["conflicts"])


def service(row, outcome):
    groups, ready = defaultdict(list), set(row["ready"])
    for p in row["offers"]:
        groups[command(p)].append(p)
    arb = dict(comparison_before=row["before_ref"], remaining_actions=row["remaining"],
               planning_proofs=row.get("proofs", {}),
               history_continuations=row["history"], branch_continuations=row["branches"],
               revision_service_version=4 if row["joint"] else 2)
    expected = checked_opportunities(row["offers"], groups, ready, arb)
    require(expected == row["expected"], "Independent serviceability or conflict differs")
    leaders = [p for p in row["offers"] if p["question"] in ready]
    exclusive = set(row["history"]) | {p["question"] for p in leaders if "receipt_goal" in p}
    relevant = {command(p) for p in leaders if p["question"] in exclusive or "goal_continuation" in p
                or p["question"] in row["branches"] or p["control"] and "root_consequence" in p
                and p["root_consequence"]["guaranteed"] is not None
                and p["root_consequence"]["guaranteed"] < row["remaining"]}
    active = [p for p in leaders if command(p) in relevant]
    keys = set()
    for p in active:
        own = p.get("planning_service") if p["source"] in ("program", "public_goal") else None
        selector = None if own is None else (p["source"], p["question"], own.get("linked", False))
        specific = p["question"] if p["question"] in exclusive else None
        keys.add((command(p), "receipt_goal" in p, selector, specific))
    require(len(active) == outcome["active"], "Different service domain")
    require((len(leaders), len(keys), len(expected["eligible"]), len(groups))
            == (outcome["leaders"], outcome["classes"], outcome["eligible"], outcome["groups"]),
            "Wrong projected service work")
    return dict(outcome, full_scans=sum(len(groups[command(p)]) for p in leaders))


def carriers(row, outcome):
    domains = {tuple(k): set(v) for k, v in row["domains"]}
    questions = row["questions"]
    rows = [((tuple(k), read, len(ids)), tuple(ids), tuple(versions))
            for k, read, ids, versions in questions if read is not None]
    totals, _, _ = partition(rows)
    require(all(outcome[k] == v for k, v in totals.items()), "Different native endpoint quotient")
    require(outcome["references"] == sum(len(domains[tuple(k)]) for k, *_ in questions)
            and outcome["shared_references"] == sum(map(len, domains.values())), "Changed carrier domain")
    require(outcome["visits"] == sum(len(domains[k] & set(ids)) for (k, read, _), ids, _ in set(rows) if not read)
            and outcome["projected"] == sum(len(domains[k]) for (k, read, _), _, _ in rows if not read),
            "Incorrect projected reads")
    return outcome


def report(selection, lines, output):
    expected = [(kind, game, number) for kind, samples in selection["samples"].items() for game, number in samples]
    checks = {"service": service, "carriers": carriers, "revisits": revisit}
    results = []
    for (kind, game, number), raw in zip(expected, lines, strict=True):
        data = json.loads(raw)
        cost = json.loads((output / f"{game}-{number}.json").read_bytes())
        require(cost["decision"] == data["digest"] and data["game"] == cost["game"] == game
                and data["number"] == number, "Changed decision")
        result = checks[kind](data, cost)
        results.append(dict(result, kind=kind, game=game, number=number, decision=cost["decision"]))
    return dict(build=selection["build"], samples=results)


if __name__ == "__main__":
    with gzip.open(sys.argv[2]) as source:
        scores = report(json.loads(Path(sys.argv[1]).read_bytes()), source, Path(sys.argv[3]))
    print(json.dumps(scores, indent=2, sort_keys=True))
