"""Rebuild each fixed use after revoking historical support.

A transition may be removed from training while its ending image remains
the next request's anchor. The stricter comparison also withholds this
image. Both prohibit joins across a hole in the timeline.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from scripts.v21_collect import save
from scripts.v22_forks import file_digest, read
from scripts.v22_generated_outcomes import _predecessor
from scripts.v22_generated_reads import Prefix
from scripts.v22_generated_routes import frozen_effects, rebuild_guards
from scripts.v22_operational import digest, require
from scripts.v22_receipts import save_read_evidence
from tests.bench.v22_dispatch_comparisons import bind
from tests.bench.v22_dispatch_probes import run
from tests.bench.v22_dispatch_sources import preview_cases
from tests.bench.v22_generated_prefix import raw_samples


def contiguous(reads, removed, *, images):
    """One prefix cut, never concatenate unrelated histories."""
    require(reads and len(reads) == len(set(reads)) and removed <= set(reads), "unknown or repeated read")
    return max((i+int(images) for i, ref in enumerate(reads) if ref in removed), default=0)


def restrictions(reads, groups, payment, cut):
    """No caller is allowed to invent a new group for an unconfirmed payment."""
    for ref in sorted(cut["origins"]):
        yield "one", ref, {ref}
    for group in sorted(cut["confirmation"]):
        yield "confirmation", group, {ref for ref in reads if groups.get(ref) == group}
    for name, role in sorted(cut["roles"].items()):
        yield "equivalent", name, set(role["roots"])
    yield "all", "all", set(cut["origins"])
    rejected = {ref for ref in reads if payment is None or groups.get(ref) in (payment, None)}
    yield "independence", "transitions", rejected-{reads[0]}
    yield "independence", "readings", rejected


def preparation(offer, frame, samples, prefix, sites):
    """Check the same whole consumer and the same command, without reviving old certificates."""
    effect, plan, producer = offer["effect"], offer["plan"], offer["command"]
    caller = plan["caller"]
    a, b = effect["prior"], effect["value"]
    token = 256*a+b
    if not any(r.command == caller and all(r.edits.get(k) == token for k in sites) for r in samples):
        return dict(status="missing_consumer")
    witness = rebuild_guards(frame, samples, caller, sites, a, b, allow_absent=True)
    if not witness:
        return dict(status="missing_guard")
    guards, deletion, sources = witness
    wanted = {(x, y): v for x, y, v in plan["wanted"]}
    hold = {(x, y): v for x, y, v in plan["holds"]}
    actual = [[x, y, a] for x, y in effect["members"] if frame[y, x] != a]+guards
    if actual != effect["guards"]:
        return dict(status="changed_guard")
    focus = {x+1+y*prefix.width for x, y in wanted.keys() | hold.keys()}
    table = frozen_effects(samples, frame, producer, prefix=prefix, focus=focus)
    positions = defaultdict(list)
    for row in table.values():
        for x, y in row["members"]:
            if (x, y) not in wanted and (x, y) not in hold:
                continue
            for v in row["evidence"]:
                positions[x, y].append((row["phase"], v["value"], v["sources"]))
    command = tuple(producer)
    candidate = _predecessor(command, {command: positions}, wanted, hold)
    if candidate is None:
        return dict(status="unreachable")
    safety, events = candidate
    previous = [producer in plan[k] for k in ("universal", "possible", "unknown")]
    status = "available" if previous == safety else "changed_safety"
    return dict(status=status, safety=safety, before=previous, support=digest([sources, deletion, sorted(events)]))


def recover(offer, frame, samples, *, moved):
    """A matched request does not by itself preserve priority, state or learned weights."""
    kind, command, effect = offer["kind"], offer["command"], offer["effect"]
    if moved and kind == "continue":
        return dict(status="expired")
    if not samples:
        return dict(status="empty")
    prefix = Prefix(samples, frame, command)
    sites = [x+1+y*prefix.width for x, y in effect["members"]]
    if not any(group == sites for group, _ in prefix.groups(focus=sites)):
        return dict(status="changed_members")
    if kind == "prepare":
        return preparation(offer, frame, samples, prefix, sites)
    table = frozen_effects(samples, frame, command, prefix=prefix, focus=set(sites))
    row = table.get(effect["id"])
    if not row:
        return dict(status="changed_answer")
    if row["guards"] != effect["guards"]:
        return dict(status="changed_guard")
    if row["rivals"] != effect["rivals"]:
        return dict(status="changed_rivals")
    if kind == "experiment" and moved and offer["trial"]["events"]:
        return dict(status="lost_reuse")
    return dict(status="available", support=digest(row["evidence"]))


def inspect_branch(offer, frame, trials, reads, removed, images, cache):
    start = contiguous(reads, removed, images=images)
    if start not in cache:
        if start == len(reads):
            cache[start] = dict(status="no_image", anchor=None, samples=0)
        else:
            result = recover(offer, frame, trials[start:], moved=bool(start))
            cache[start] = dict(**result, anchor=reads[start], samples=len(trials)-start)
    return cache[start]


def invoice(request, row, offer, frame, samples, reads, groups):
    """The no-op and restoration are separate reconstructions from unchanged data."""
    payment = row["confirmation"]
    require(reads == [s.before for s in samples]+[row["before"]] and all(
            s.event == reads[i+1] for i, s in enumerate(samples)), "unidentified original timeline")
    principal = request["cut"]
    cache = {}
    base = inspect_branch(offer, frame, samples, reads, set(), False, cache)
    require(base["status"] == "available", "original request could not be reconstructed")
    changes = []
    for kind, key, revoked in restrictions(reads, groups, payment, principal):
        static = None
        if kind != "independence":
            frozen = principal[kind] if kind == "all" else principal[kind][key]
            static = not frozen["lost"]
        models = {}
        for label, strict in (("transition", False), ("image", True)):
            current = inspect_branch(offer, frame, samples, reads, revoked, strict, cache)
            if strict:
                require(not current["anchor"] or current["anchor"] not in revoked, "revoked image used as anchor")
            models[label] = dict(status=current["status"], anchor=current["anchor"], samples=current["samples"],
                                 support_changed=current["status"] == "available" and current["support"] != base["support"])
        changes.append(dict(kind=kind, key=key, count=len(revoked), removed=digest(sorted(revoked)),
                            frozen=static, **models))
    restored = inspect_branch(offer, frame, samples, reads, set(), True, {})
    require(base == restored, "restoration leaked a revoked sample")
    return dict(event=row["event"], step=row["step"], prefix=row["prefix"], decision=row["decision"],
                kind=offer["kind"], scope=offer["scope"], proof=offer["proof"], selected=row["action"],
                changed=request["changed"], without=request["without"], direct=request["direct"],
                source=request["qualification"], original=base, cuts=changes, suffixes=len(cache),
                score={k: request["pair"][k] for k in ("target", "safe", "progress", "outside")}
                if request["pair"] and request["direct"] else None)


def summarize(records):
    totals = Counter(requests=len(records))
    perturbations, effects = defaultdict(Counter), defaultdict(Counter)
    for row in records:
        totals.update(suffixes=row["suffixes"], changes=len(row["cuts"]), direct=int(row["direct"]),
                      changed=int(row["changed"]))
        touched = set()
        for cut in row["cuts"]:
            for model in ("transition", "image"):
                branch = cut[model]
                status = branch["status"]
                available = status == "available"
                group = cut["kind"] if cut["kind"] != "independence" else cut["key"]
                label = group+"/"+model
                stats = perturbations[label]
                stats.update(tests=1, kept=int(available), changed_support=int(branch["support_changed"]))
                stats["status_"+status] += 1
                if cut["frozen"] is not None:
                    stats.update(rebuilt_despite_frozen_loss=int(available and not cut["frozen"]),
                                 lost_despite_frozen_support=int(not available and cut["frozen"]))
                if row["direct"]:
                    stats.update(direct=1, direct_kept=int(available))
                if not available and row["changed"]:
                    touched.add(label)
        for label in sorted(touched):
            impact = effects[label]
            impact.update(changed_prefixes=1, direct=int(row["direct"]))
            if row["score"] and all(v is not None for v in row["score"].values()):
                impact["comparable"] += 1
                impact.update(row["score"])
    return dict(totals=totals, perturbations=perturbations, withdrawn=effects)


def study(root, build, probes, reuse, output):
    stamp, jobs, scopes = preview_cases(root, build)
    first, source = run(stamp, jobs, probes, reuse, collect=False)
    output.mkdir()
    used, files, records = set(), {}, []
    for game, job in jobs.items():
        used.update(bind(job, scopes[game], first))
        result, history, plans = job
        groups, invoices = {}, []
        steps = {h["command"]: n for n, h in enumerate(history)}
        for row in result["rows"]:
            if q := row.get("request"):
                n = steps[row["command"]]
                path = root/"captures"/game/game/"public"/"decisions"/(row["command"]+".json")
                require(file_digest(path) == row["decision"], "changed question")
                decision = read(path)
                offer = decision["generated_route"]["offer"]
                reads = decision["generated_reads"]["reads"]
                current = history[n-len(reads):n]
                require([r["event"] for r in current] == reads and q["proof"] == offer["proof"],
                        "reordered original samples")
                samples = raw_samples(current)
                frame = np.asarray(current[-1]["response"]["frame"][-1], dtype=np.uint8)
                invoices.append(invoice(q, row, offer, frame, samples, reads, groups))
            groups[row["event"]] = row["confirmation"]
        target = output/(game+".json")
        save_read_evidence(target, invoices)
        files[game] = dict(receipt=file_digest(target), **summarize(invoices))
        records.extend(invoices)
    require(used == first.keys(), "missing paired response")
    report = dict(stamp=stamp, branches=source, files=files, **summarize(records))
    save(output/"summary.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("probes", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--build", required=True)
    p.add_argument("--reuse", type=Path, action="append", default=[])
    args = p.parse_args()
    print(study(args.source, args.build, args.probes, args.reuse, args.output)["totals"])
