"""Verify the public authority once; export immutable diagnostic inputs for selected jobs.

A preview carries its own identity. The final collection, including every
unserved demand and every missed witness, is audited again after publication.
"""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import resource
import time

from scripts.v21_collect import save
from scripts.v22_forks import file_digest, read
from scripts.v22_generated_routes import use_key
from scripts.v22_operational import digest, require
from tests.bench.v22_dispatch_audit import entries
from tests.bench.v22_dispatch_paths import path_at
from tests.bench.v22_dispatch_readers import reconcile, summary
from tests.bench.v22_dispatch_review import aggregate
from tests.bench.v22_dispatch_schedule import appointments
from tests.bench.v22_dispatch_sources import paid_case, screen
from tests.bench.v22_public_control_protocol import candidates, choose
from tests.bench.v22_purpose_followers import lineage, openings
from tests.bench.v22_purpose_readers import scan


def history_check(game, history, expected):
    chain = digest([game])
    events = set()
    for h in history:
        require(h["prefix"] == chain and h["event"] not in events, "changed diagnostic prefix")
        events.add(h["event"])
        chain = digest([chain, h["action"], h["response"]])
    require(chain == expected, "different terminal prefix")


def publish(path, data):
    require(not path.exists(), "cannot replace an earlier assessment")
    with path.open("xb") as dst, gzip.GzipFile(fileobj=dst, mode="wb", compresslevel=4, mtime=0) as stream:
        stream.write(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode())
    return file_digest(path)


def load(path, expected):
    require(file_digest(path) == expected, "substituted shipment")
    with gzip.open(path, "rb") as f:
        data = json.load(f)
    for h in data["history"]:
        h["action"] = tuple(h["action"])
    history_check(data["game"], data["history"], data["prefix"])
    return data


def audit_report(report):
    source = report["source"]
    require(source["formal"] is True and source["games"] and source["games"] == list(report["games"]),
            "not a complete formal source")


def endpoint(public, row):
    path = public/"decisions"/(row["command"]+".json")
    require(file_digest(path) == row["decision"], "changed pre-action declaration")
    return read(path)


def selection(public, rows, plans):
    schedule, offered = {}, []
    for p in plans:
        r = rows[p["step"]-1]
        request = r["request"]
        require(p["id"] == request["pair_id"] and p["prefix"] == r["prefix"] and p["id"] not in schedule,
                "ambiguous intervention")
        schedule[p["id"]] = p
        if not request["direct"]:
            continue
        issued = endpoint(public, r)["generated_route"]
        require(not request["companion"] and issued["selected"] == p["selected"]
                and issued["without"] == p["without"], "not a direct contrast")
        offered.append((p, issued["predictions"]))
    return schedule, candidates(offered)


def bind(public, game, source, history, rows, lookup, planned, scope):
    row = rows[planned["step"]-1]
    position = next(i for i, e in enumerate(history) if e["event"] == row["event"])
    decision = endpoint(public, row)
    issue = decision["generated_route"]
    offer = issue["offer"]
    current = lookup[row["event"]]
    require(offer["proof"] == planned["proof"] and row["request"]["contract"] == digest(scope)
            and issue["served"] and row["request"]["direct"] and offer["command"] == planned["selected"]
            and row["request"]["without"] == planned["alternative"] and current["group"] == row["confirmation"],
            "different scoped exposure")
    limit = decision["task_arbitration"]["remaining_actions"]
    member, trail = None, []
    question = dict(event=row["event"], step=row["step"], command=offer["command"], effect=offer["effect"],
                    service="served", anchor=current["anchor"], direct=True, group=current["group"],
                    segment=row["segment"], prefix=row["prefix"])
    if planned["kind"] == "prepare":
        name = "preparation"
        member = offer["plan"]["caller"]
    else:
        question["key"] = use_key(offer["command"], offer["effect"])
        question["markers"] = scan(question, [lookup[e["event"]] for e in rows[row["step"]:]], row["segment"])
        name, later = path_at(question, rows)
        trail = appointments(history, position, later)
    history_use = dict(handoff=row["request"]["handoff"], next=row["request"].get("next"),
                       qualification=row["request"]["qualification"], confirmation=row["confirmation"])
    return dict(game=game, step=row["step"], index=position, question=question, scope=scope, plan=planned,
                remaining=limit, category=name, continuation=trail, caller=member, issue=issue["question"],
                offer=offer, reads=issue["reads"], signature=row["decision"], selection=source,
                history_use=history_use)


def retained(history, jobs):
    """Cover each frozen path and the immediate original action for any preparation."""
    length = max((c["index"]+1+(1 if c["category"] == "preparation" else len(c["continuation"]))
                  for c in jobs), default=0)
    return min(length, len(history))


def prepare(public, job, scopes):
    ledger, history, plans = job
    game, rows = ledger["game"], ledger["rows"]
    history_check(game, history, ledger["prefix"])
    lookup, original, extra = openings(public, rows, history)
    require(not extra, "external proposals entered the real log")
    experiment = lineage(rows, history, lookup, original, extra)
    reconcile(rows, original)
    schedule, considered = selection(public, rows, plans)
    jobs = [bind(public, game, sample, history, rows, lookup, schedule[sample["plan"]], scopes[sample["plan"]][0])
            for sample in choose(considered)]
    stats = entries(rows)
    stats.update(readers=summary(experiment), rounds=ledger["counts"], suppliers=ledger["suppliers"],
                 eligible=dict(Counter(c["tier"] for c in considered)), selected=dict(Counter(j["category"] for j in jobs)))
    detail = dict(ledger=ledger, experiments=experiment, candidates=considered)
    upto = retained(history, jobs)
    edge = history[upto]["prefix"] if upto < len(history) else ledger["prefix"]
    packet = dict(game=game, prefix=edge, source_prefix=ledger["prefix"], history=history[:upto], cases=jobs,
                  commitment=ledger["commitment"], build=ledger["build"], counted=len(rows))
    return detail, packet, stats


def inspect(root, out, build, *, preview=False, games=None):
    source, launch, members = screen(root, build, preview=preview)
    if games is not None:
        require(preview and set(games) <= set(source["games"]) and len(games) == len(set(games)) and games,
                "partial roster not allowed")
        source = dict(source, games=list(games))
    out.mkdir()
    result = dict(source=source, games={}, control_credit=False, selected_only=False)
    for game in source["games"]:
        start = time.monotonic()
        public, job, scopes = paid_case(root, source, launch, members, game, load_history=True)
        detail, packet, stats = prepare(public, job, scopes)
        full = publish(out/(game+".json.gz"), detail)
        transit = publish(out/(game+".inputs.gz"), packet) if packet["cases"] else None
        result["games"][game] = dict(detail=full, inputs=transit, counts=stats,
                                      prefix=packet["source_prefix"], commitment=packet["commitment"])
        save(out/"progress.json", result)
        print(game, packet["counted"], stats["eligible"], stats["selected"], round(time.monotonic()-start, 3),
              resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)
        del detail, packet, stats, job, scopes
    require(file_digest(root/"manifest.json") == source["manifest"], "different public stage")
    if not preview:
        audit_report(result)
    result["totals"] = aggregate(r["counts"] for r in result["games"].values())
    save(out/"summary.json", result)
    print(file_digest(out/"summary.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--build", required=True)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--game", action="append")
    args = parser.parse_args()
    inspect(args.root.resolve(strict=True), args.destination, args.build, preview=args.preview, games=args.game)
