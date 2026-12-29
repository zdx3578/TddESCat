"""Verify missed producer alternatives and later value of real preparation samples.

The original public chronology stays intact, including all command, guard and
phase context. Only training rows are removed in these offline comparisons.
Removing a labelled training occurrence is not authority to bridge a reset.
"""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_forks import file_digest  # noqa: E402
from scripts.v22_generated_reads import Prefix  # noqa: E402
from scripts.v22_generated_routes import frozen_effects, inverse_image, render, use_key  # noqa: E402
from scripts.v22_operational import action, digest, legal, require  # noqa: E402
from tests.bench.v22_generated_prefix import raw_samples  # noqa: E402
from tests.bench.v22_handoff_arms import continuous  # noqa: E402
from tests.bench.v22_reversible_arms import learning  # noqa: E402
from tests.bench.v22_reversible_opportunities import audit, item as goal  # noqa: E402


class Restrict(Prefix):
    """Select the training examples, preserving the addresses of every lagged read."""

    def __init__(self, full, dropped):
        allowed = tuple(i for i, r in enumerate(full.samples) if r.event not in dropped)
        require(len(allowed)+len(dropped) == len(full.samples), "training event outside applicable domain")
        self.full = full
        self.indices = (*allowed, len(full.samples))
        super().__init__([full.samples[i] for i in allowed],
                         full.current.reshape(-1, full.width), full.command)

    def value(self, i, port):
        return self.full.value(self.indices[i], port)

    def ports(self, a, b):
        return self.full.ports(self.indices[a], self.indices[b])


def forecast(prefix):
    current = prefix.current.reshape(-1, prefix.width)
    effects = frozen_effects(prefix.samples, current, prefix.command, prefix=prefix)
    return render(current, effects.values()), effects


def variants(full, events):
    refs = [r.event for r in full.samples]
    require(len(events) == 2 and events[0] in refs and events[1] in refs
            and refs.index(events[1]) == refs.index(events[0])+1, "expected adjacent sample pair")
    arms = {}
    for name, drops in (("producer", events[:1]), ("consumer", events[1:]), ("both", events)):
        reduced = Restrict(full, set(drops))
        predicted, table = forecast(reduced)
        require(all(set(drops).isdisjoint(v["sources"]) for v in table.values()), "withdrawn label voted")
        arms[name] = predicted, table
    return arms


def catalogue(game, history, rows, repeats):
    records, totals = [], Counter()
    for n, row in rows.items():
        issue = row["route"]
        offer = issue and issue["offer"]
        if not offer or offer["kind"] != "prepare":
            continue
        totals["proposed"] += 1
        if not issue["served"]:
            totals["not_issued"] += 1
            continue
        totals["issued"] += 1
        totals["changed"] += int(issue["changed"])
        if row["status"] != "ready":
            totals[row["status"] or "not_ready"] += 1
            continue
        follow = rows.get(n+1)
        if not follow:
            totals["no_later_step"] += 1
            continue
        if follow["status"] != "executed":
            totals["not_executed"] += 1
            continue
        caller, use = follow["route"], goal(offer)
        closed = caller and caller.get("offer")
        a, b = history[n:n+2]
        require(closed and closed["kind"] == "continue" and caller["served"] and follow["opened"] == a["event"]
                and closed["opened"] == a["event"] and closed["effect"]["id"] == use["program"]
                and list(a["action"]) == issue["selected"] == use["command"]
                and list(b["action"]) == caller["selected"] == use["consumer"],
                "separate, expired or unissued consumer")
        first, last = a["response"], b["response"]
        initial = history[n-1]["response"]
        require(continuous(initial, first) and continuous(first, last), "different payment level")
        start = initial["frame"][-1]
        prior = sum(start[y][x] == v for x, y, v in use["output"])
        require(all(first["frame"][-1][y][x] == v for x, y, v in use["goals"])
                and all(f[y][x] == v for f in first["frame"] for x, y, v in use["holds"])
                and all(last["frame"][-1][y][x] == v for x, y, v in use["output"]), "incomplete old payment")
        totals["executed"] += 1
        totals["returned"] += int(prior == len(use["output"]))
        key = digest([game, a["prefix"], use["command"], use["consumer"]])
        induced = [h["event"] for h, vote in ((a, issue), (b, caller)) if vote["changed"]]
        identity = use_key(use["consumer"], closed["effect"])
        records.append(dict(step=n, events=[a["event"], b["event"]], changed=issue["changed"],
                            induced=induced, identity=identity,
                            paired=n in repeats, use=use, key=key, prior=prior, net=len(use["output"])-prior))
    return dict(counts=totals, confirmed=records)


def admissions(row, prefix, menu, offer, case):
    """Recover every currently supported producer, including a rejected vote."""
    commands = {tuple(cmd) for cmd in row["commands"]}
    current = prefix.current.reshape(-1, prefix.width)
    complete = {cmd for cmd in commands if 1 <= cmd[0] <= 6 and legal(cmd, current, menu)}
    plan = offer["plan"]
    inverse_image(plan, offer["effect"], current, prefix.samples, complete, {}, prefix)
    measured = {tuple(case[label]) for label in ("selected", "alternative")}
    allowed = set(map(tuple, plan["candidates"]))
    require(measured <= complete and tuple(offer["command"]) in allowed, "unavailable measured command")
    return dict(step=case["step"], pair=case["key"], menu=sorted(complete),
                excluded=sorted(commands-complete), caller=plan["caller"], producer=offer["command"],
                candidates=plan["candidates"], possible=plan["possible"], unknown=plan["unknown"],
                universal=plan["universal"], blocked=plan["blocked"], remaining=sorted(allowed-measured))


def matched_phases(issue, declared, uses, checks):
    """Ensure the two consumers charge the same paid observation exactly once."""
    effects = next(q["effects"] for q in issue["predictions"] if q["command"] == issue["selected"])
    keys = ("id", "members", "phase", "prior", "value", "sources")
    actual = {r["id"]: {k: r[k] for k in keys} for r in effects if r["phase"]}
    require(len(actual) == len(declared) and actual == {r["id"]: r for r in declared},
            "different source or time window")
    receipts = Counter()
    for item in checks:
        if item["phase"]:
            values = item["observed"] or [None]*len(item["members"])
            for point, result in zip(item["members"], values, strict=True):
                receipts[item["id"], item["phase"], tuple(point), item["value"], result] += 1
    actions = Counter((p["id"], p["phase"], tuple(p["members"][0]), p["expected"], p["actual"])
                      for p in uses if p["phase"])
    require(actions == receipts and sum(receipts.values()) == sum(len(r["members"]) for r in declared),
            "a signed phase lost a receipt or changed attribution")
    return sum(receipts.values())


def decisions(path):
    data = {}
    with gzip.open(path) as stream:
        for raw in stream:
            body = json.loads(raw)
            if not body["step"]:
                data[body["game"]] = {}
                continue
            d = json.loads(body["decision"])
            issue = d.get("generated_route")
            row = dict(route=issue, status=None)
            if issue:
                paid = body["check"]["generated_route"]
                if paid["boundary"] == "continuous":
                    row["matched"] = matched_phases(issue, d["generated_reads"]["phases"],
                                                    body["check"]["generated_reads"]["uses"], paid["checks"])
                row.update(before=body["event"]["before_ref"], reads=d["generated_reads"]["reads"],
                           boundary=paid["boundary"], commands=[list(action(p["action"])) for p in d["candidates"]],
                           opened=paid["handoff"]["opened"], status=paid["handoff"]["status"])
            data[body["game"]][body["step"]] = row
    return data


def phases(old_table, full_table, current, frames, latest=None):
    """Compare only announced positive phases, with an explicit missing denominator."""
    def positions(table):
        values = {}
        for key, effect in table.items():
            phase = effect["phase"]
            if not phase:
                continue
            for x, y in effect["members"]:
                point = phase, x, y
                require(phase > 0 and point not in values, "overlap in signed phase")
                values[point] = (effect["value"], key)
        return values

    def available(sites):
        return [k for k in sorted(sites) if k[0] <= len(frames)]

    def wrong(values, points):
        return sum(values[t, x, y][0] != frames[t-1][y][x] for t, x, y in points)

    def unique(values, sites):
        measured = available(sites)
        claims = wrong(values, measured)
        hold = sum(int(current[y, x]) != frames[t-1][y][x] for t, x, y in measured)
        return dict(reads=len(measured), unknown=len(sites)-len(measured), hold=hold,
                    claimed=claims, avoided=hold-claims)

    previous, updated = positions(old_table), positions(full_table)
    shared = previous.keys() & updated.keys()
    common = available(shared)
    a, b = wrong(previous, common), wrong(updated, common)
    fresh = updated.keys() - previous.keys()
    evidence = None
    recent = dict(reads=0, previous=0, updated=0, unknown=0)
    for t, x, y in available(fresh):
        prediction, key = updated[t, x, y]
        actual = frames[t-1][y][x]
        k = y*current.shape[1]+x
        if latest is None or len(latest.windows) < t or current[y, x] != latest.prior[k]:
            recent["unknown"] += 1
        else:
            recent["reads"] += 1
            recent["previous"] += int(latest.windows[t-1][k]) != actual
            recent["updated"] += prediction != actual
        if evidence is None:
            evidence = dict(program=key, phase=t, site=[x, y], prior=int(current[y, x]),
                            sources=full_table[key].get("sources", []),
                            predicted=prediction, observed=actual)
    return dict(common=dict(reads=len(common), unknown=len(shared)-len(common), previous=a, updated=b, avoided=a-b),
                new=unique(updated, fresh), lost=unique(previous, previous.keys()-updated.keys()),
                recent=recent, example=evidence)


def observed_phases(prefix, old, table, frames):
    latest = next((r for r in reversed(prefix.samples) if r.command == prefix.command), None)
    return phases(old, table, prefix.current.reshape(-1, prefix.width), frames, latest)


def shape_changes(old, full):
    common = old.keys() & full.keys()

    def demand(r):
        return r["rivals"], r["guards"]

    return dict(removed=len(old.keys()-full.keys()), introduced=len(full.keys()-old.keys()),
                rebound=sum(demand(old[k]) != demand(full[k]) for k in common),
                supported=sum(old[k] != full[k] and demand(old[k]) == demand(full[k]) for k in common))


def joint_predictions(full, arms):
    # Overlapping prediction horizons share events. Each training example
    # is removed at most once in the collective control.
    dropped = [e for a in arms for e in a["events"]]
    require(len(dropped) == len(set(dropped)), "duplicate training payment")
    require(all(set(a["induced"]) <= set(a["events"]) for a in arms), "unpaid induced event")
    induced = [e for a in arms for e in a["induced"]]
    shape = (-1, full.width)
    all_ids = [r.event for r in full.samples]
    results, cache = {}, {}
    for name, events in (("joint", dropped), ("induced", induced), ("empty", all_ids)):
        key = tuple(events)
        if key not in cache:
            cache[key] = forecast(Restrict(full, set(events)))
        results[name] = (*cache[key], events)
    image = full.current.reshape(shape)
    require(np.array_equal(results["empty"][0], image) and not results["empty"][1], "invalid empty control")
    _, last = full.predictions()
    results["latest"] = (np.asarray(last).reshape(shape), None, [])
    return results


def collective(full, arms, predicted, table, truth, *, prepared=None, frames=None):
    predictions = joint_predictions(full, arms) if prepared is None else prepared
    comparison = {}
    for name, (image, old, events) in predictions.items():
        item = dict(all=learning(image, predicted, truth, [])["all"], events=events,
                    display=digest(image.tolist()))
        if old is not None:
            item["structure"] = shape_changes(old, table)
            if frames is not None:
                item["phases"] = observed_phases(full, old, table, frames)
        comparison[name] = item
    return comparison


def details(arm, prefix, frames, proposed, old_table, predicted, full_table):
    use = arm["use"]
    focus = use["program"]
    def same_role(table):
        return prefix.command == use["consumer"] and focus in table and (
            use_key(prefix.command, table[focus]) == arm["identity"])
    return dict(errors=learning(proposed, predicted, frames[-1], use["output"]),
                phases=observed_phases(prefix, old_table, full_table, frames),
                same=same_role(full_table), same_removed=same_role(old_table), structure=shape_changes(old_table, full_table),
                role=(prefix.command == use["consumer"] and focus in full_table),
                role_removed=(prefix.command == use["consumer"] and focus in old_table),
                removed=digest(proposed.tolist()), actual=digest(predicted.tolist()))


def delayed(source):
    verified, games = audit(source)
    entries = decisions(source)
    require(file_digest(source) == verified["source"], "different issued history")
    results = {}
    for game, history in games.items():
        rows = entries[game]
        repeat = {c["step"]: c for c in verified["cases"] if c["game"] == game}
        audit_rows = catalogue(game, history, rows, set(repeat))
        admissions_paid, checks, combined = [], [], []
        active = {}
        for n, row in rows.items():
            relevant = [r for r in audit_rows["confirmed"] if r["step"]+1 < n and r["key"] not in active]
            if not relevant and n not in repeat:
                continue
            if not row["route"]:
                for r in relevant:
                    active[r["key"]] = (n, "unavailable")
                continue
            window = history[n-len(row["reads"]):n]
            require(window and [h["event"] for h in window] == row["reads"], "not a continuous signed prefix")
            before = window[-1]["response"]
            frame = np.asarray(before["frame"][-1], dtype=np.uint8)
            issue = row["route"]
            raw = raw_samples(window)
            prefix = Prefix(raw, frame, issue["selected"])
            predicted, table = forecast(prefix)
            expected = next(t["effects"] for t in issue["predictions"] if t["command"] == prefix.command)
            require(table == {r["id"]: r for r in expected}, "changed original forecast")
            if n in repeat:
                admissions_paid.append(admissions(row, prefix, before["available_actions"], issue["offer"], repeat[n]))
            queued = []
            known = {s.event for s in raw}
            for arm in relevant:
                if not set(arm["events"]) <= known:
                    active[arm["key"]] = (n, "withdrawn")
                    continue
                queued.append((arm, variants(prefix, arm["events"])))
            eligible = [arm for arm, _ in queued]
            controls = joint_predictions(prefix, eligible) if eligible else None
            # Current targets are deliberately read after all versions have predicted.
            result = history[n]["response"]
            if row["boundary"] != "continuous":
                for arm, _ in queued:
                    active[arm["key"]] = (n, "boundary")
                continue
            require(continuous(before, result), "non-comparable outcome")
            truth = result["frame"][-1]
            if controls:
                comparison = collective(prefix, eligible, predicted, table, truth, prepared=controls,
                                        frames=result["frame"])
                windows = comparison["joint"]["phases"]
                require(sum(windows[group][key] for group in ("common", "new") for key in ("reads", "unknown"))
                        == row["matched"], "unobserved or omitted phase contract")
                combined.append(dict(step=n, later=history[n]["prefix"], command=prefix.command,
                                     pairs=[arm["key"] for arm in eligible], variants=comparison))
            for arm, versions in queued:
                outcomes = {label: details(arm, prefix, result["frame"], image, effects, predicted, table)
                            for label, (image, effects) in versions.items()}
                checks.append(dict(pair=arm["key"], step=n, later=history[n]["prefix"], command=prefix.command,
                                   event=history[n]["event"], served=issue["served"],
                                   caller=(issue["offer"] or {}).get("kind"), variants=outcomes))
        results[game] = dict(**audit_rows, menus=admissions_paid, checked=checks, cut=active, collective=combined)
    return dict(source=verified["source"], claims=results, authority="review_only")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    print(json.dumps(delayed(args.source), sort_keys=True))
