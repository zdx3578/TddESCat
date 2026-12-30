"""Reopen an actual historical generator after one original receipt is removed.

This diagnostic repeats prior observation streams only. A new example must
come from a separate role and archive, never from an old forward output.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
import json
from itertools import combinations
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_fibre_invention import facts, invoke, solve
from scripts.v22_fibre_runtime import FibreReview, lesson
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from tests.bench.v22_branch_audit import IDENTITY, RECORD
from tests.bench.v22_branch_extension import REPORT
from tests.bench.v22_fibre_controls import Controls
from tests.bench.v22_fibre_replay import commands, record
from tests.bench.v22_fibre_sdk import SEED, seed
from tests.bench.v22_fibre_stream import Production, worker
from tests.bench.v22_ordered_panel import encode
from tests.bench.v22_ordered_query import bind
from tests.bench.v22_unpaid_questions import ARCHIVE


def route(source, history):
    require(file_digest(RECORD) == IDENTITY, "changed chronology")
    seed()
    spec = json.loads(RECORD.read_bytes())
    for p in spec["proofs"][:2]:
        game, through = p["spec"][:2]
        yield game, record(source, game, through), ARCHIVE
    game = spec["cohort"][0]
    yield game, commands(history, game, spec), REPORT
    game, through = spec["proofs"][2]["spec"][:2]
    yield game, record(source, game, through), ARCHIVE
    game = spec["cohort"][-2]
    yield game, commands(history, game, spec), REPORT


@contextmanager
def channel(folder, review):
    path = folder/"native.jsonl.gz"
    if review:
        with gzip.open(path) as handle:
            def replay(request):
                record = json.loads(next(handle))
                require(record["question"] == digest(request), "different query or attempted response injection")
                return record["reply"]
            yield replay
            require(not next(handle, None), "additional issue")
    else:
        with gzip.open(path, "xb", compresslevel=2) as handle, worker(folder, driver="v22_fibre_reproof.jl") as submit:
            def apply(question):
                reply = submit(question)
                handle.write(encode(dict(question=digest(question), reply=reply)).encode()+b"\n")
                return reply
            yield apply


def removal(machine):
    prior = machine.live.fibre
    target = prior.teachers[-1]["test"]
    expected = sorted(prior.terms)
    remaining = [w for w in prior.pool if target not in w["roots"]]
    note = machine.submit(dict(op="remove"))
    require(note["original"] == expected and note["evidence"] == target and note["refused"] is True and
            note["retained"] == prior.teachers[0]["test"] and note["surviving"] == len(remaining) and
            note["old"] == seed()["source"]["id"] and note["calls"] == machine.paid and
            note["sequence"] == machine.sequence and 0 <= note["stale"] <= note["calls"],
            "different prior source or removal")
    # This receipt also belongs to finite shape proofs. Remove the affected
    # alternatives by their raw input and output, preserving all other paths.
    removed = 0
    for paths in machine.finite.paths.values():
        erased = {edge for edge in paths if target in edge}
        removed += len(erased)
        paths.difference_update(erased)
        require(paths, "cut also removed a unique finite shape")
    machine.finite.closed.pop(target, None)
    require(removed, "missing independent finite withdrawal")
    note["finite_removed"] = removed
    fresh = FibreReview()
    fresh.verified = {k: v for k, v in prior.verified.items() if target not in v[:2]}
    fresh.pool = remaining
    machine.live.fibre = fresh
    return note


def blocked(pool, removal_note, seq):
    independent = pairs = 0
    for a, b in combinations(pool, 2):
        if a["role"] != b["role"]:
            pairs += 1
            independent += set(a["roots"]).isdisjoint(b["roots"])
    return dict(status="blocked", previous=removal_note["old"], old=removal_note["evidence"],
                retired=removal_note["calls"], sequence=seq, pairs=pairs, independent=independent, eligible=len(pool))


def restored(previous, candidates, seq):
    retained, gone = previous
    for pos, row in enumerate(candidates, 1):
        if row["role"] != gone["role"] or gone["test"] in row["roots"] or not (
                set(retained["roots"]).isdisjoint(row["roots"])):
            continue
        rows = [retained, row]
        teachers = list(map(lesson, rows))
        samples = [x for t in teachers for x in facts(t["probe"], t["actual"])]
        root = solve(samples)
        if all(invoke(root, t["probe"])[0] == t["actual"] for t in teachers):
            source = FibreReview().install(rows, seq)
            return dict(source=source, sequence=seq, position=pos, pool=len(candidates), test=row["test"]), rows
    raise ValueError("no independent teacher of the removed role")


def replacement(machine, retained, previous):
    seq = machine.sequence
    require(not machine.live.fibre.root and not machine.paid, "taught actions in the independent prefix")
    expected, teachers = restored(previous, machine.live.fibre.pool, seq)
    receipt = machine.submit(dict(op="restore"))
    require(receipt == expected, "substitution, future proof, or skipped teacher")
    source = retained.live.fibre.install(teachers, seq)
    require(source == receipt["source"] and source["id"] != seed()["source"]["id"] and
            previous[-1]["test"] not in retained.live.fibre.dependencies, "reused stale identity")
    retained.sequence = retained.live.sequence = seq
    return receipt


def compact(source, game, seq, event, teachers):
    return dict(source, game=game, sequence=seq, event=event,
                inputs=[dict(role=x["role"], test=x["test"], roots=x["roots"], old=x["old"],
                             verified=x["verified"], actual=x["actual"]) for x in teachers])


def verify_shadow(machine, issue):
    live, event = machine.live, machine.event
    frame = machine.prior["frame"][-1]
    plan = issue["plan"]
    req, profile = clients(issue["ticket"], event, plan["command"], frame, bounded=True)
    reviewer = FibreReview()
    reviewer.verified = live.fibre.verified
    ready = (live.previous and live.previous["event"] == event and live.sequence+1 == plan["sequence"]
             and plan["command"][0] not in (0, 7))
    expected = reviewer.preview(live, plan, frame, req, profile, bool(ready))
    require(issue.get("shadow") == expected and not expected["calls"] and expected["source"] is None,
            "alternative invoked the missing generator")
    return len(expected["probes"])


def evaluate(submit, source, history, fresh):
    machine = Production(submit)
    controls = Controls([])
    removal_note = receipt = retained = None
    start = 64
    stages = {}
    publications = []
    first = {}
    for ordinal, (game, steps, identity) in enumerate(route(source, history)):
        counts = Counter()
        if ordinal == 3:
            before = controls.report()
            previous = machine.live.fibre.teachers
            removal_note = removal(machine)
            print("removed", removal_note["evidence"], removal_note["calls"], flush=True)
            controls = Controls([])
            if fresh:
                start = machine.sequence+1
                require(submit(dict(op="detach")) == dict(start=start), "incorrect recovery offset")
                retained = machine
                machine = Production(submit)
        for row in steps:
            cmd, event = row["command"], row["event"]
            if not cmd[0]:
                seq = start if machine.sequence is None else machine.sequence+1
                machine.start(game, identity, seq, event, row["response"])
                continue
            issue = machine.offer(cmd)
            if receipt:
                counts.update(shadow_commands=1, shadow_probes=verify_shadow(machine, issue))
            else:
                require("shadow" not in issue, "early control answer")
            controls.offer(machine, issue)
            p = issue["plan"]["fibre"]
            if removal_note:
                require(p["source"] not in removal_note["original"] and
                        all(x["source"] not in removal_note["original"] for x in p["calls"]),
                        "resurrected withdrawn method")
            if ordinal >= 3 and len(publications) == 1:
                require(p["source"] is None and not p["calls"], "early reapproval")
                counts["without"] += 1
            closed = machine.pay(event, row["group"], row["response"])
            votes = controls.settle(machine, closed)
            paid = closed["paid"]["fibre"]
            counts.update(commands=1, probes=len(p["probes"]), revisions=len(paid["revisions"]),
                          retained=len(p["calls"]), groups=bool(votes))
            counts.update(v["status"] for v in paid["uses"])
            if paid["publication"]:
                teachers = machine.live.fibre.teachers
                record = compact(paid["publication"], game, machine.sequence, event, teachers)
                if ordinal < 3:
                    require(paid["publication"] == seed()["source"] and teachers == seed()["teachers"],
                            "did not recover original source")
                else:
                    require(ordinal == 3 and removal_note["evidence"] not in machine.live.fibre.dependencies and
                            event == teachers[-1]["test"] and row["group"] == event and
                            paid["publication"]["id"] not in removal_note["original"],
                            "wrong alternate proof or non-independent restoration")
                publications.append(record)
            for v in votes:
                if ordinal >= 3:
                    require(len(publications) == 2 and machine.sequence > publications[1]["sequence"],
                            "premature later credit")
                    first.setdefault(v["status"], dict(v, game=game))
        stages[game] = dict(ref=identity, counts=counts)
        print(game, dict(counts), len(machine.live.fibre.pool), flush=True)
        if fresh and ordinal == 3:
            receipt = replacement(machine, retained, previous)
            machine = retained
            publications.append(compact(receipt["source"], game, machine.sequence, receipt["test"],
                                        machine.live.fibre.teachers))
            controls = Controls([])
    finish = machine.submit(dict(op="finish"))
    if fresh:
        require(finish["status"] == "renewed" and len(publications) == 2 and finish["previous"] == publications[0]["id"] and
                finish["current"] == publications[1]["id"] and finish["old"] == removal_note["evidence"] and
                finish["sequence"] == machine.sequence and finish["scopes"] == sorted(machine.live.fibre.terms) and
                finish["teachers"] == [t["test"] for t in machine.live.fibre.teachers] and
                finish["paid"] == machine.paid - finish["retired"] and finish["retired"] == removal_note["calls"],
                "unverified later uses or revocation")
    else:
        require(len(publications) == 1 and finish == blocked(machine.live.fibre.pool, removal_note, machine.sequence)
                and not first and finish["pairs"] and not finish["independent"], "ineligible pair admitted")
    return dict(authority=False, fresh=fresh, teachers=SEED, stages=stages, before=before, removal=removal_note,
                publications=publications, receipt=receipt, first=first, after=controls.report(), finish=finish)


def run(source, history, folder, review, fresh):
    if not review:
        folder.mkdir()
    with channel(folder, review) as submit:
        report = evaluate(submit, source, history, fresh)
    report["wire"] = file_digest(folder/"native.jsonl.gz")
    print("report", bind(folder/"renewal.json", report, not review), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "history", "folder"):
        p.add_argument(key, type=Path)
    p.add_argument("--fresh", action="store_true")
    p.add_argument("--review", action="store_true")
    run(**vars(p.parse_args()))
