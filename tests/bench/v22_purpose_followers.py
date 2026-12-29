"""Locate the first signed readers of every original experiment.

The unmodified caller is independently rebuilt even if it would not have
used the new label. An intervention on one label is not an intervention on
the historical command. One receiving event can have several parents.
"""
from collections import Counter, defaultdict

from scripts.v22_forks import file_digest, read
from scripts.v22_generated_routes import use_key
from scripts.v22_operational import digest, require
from tests.bench.v22_generated_prefix import raw_samples
from tests.bench.v22_purpose_readers import group_of, reading, scan


VIEWS = ("first", "same_command", "same_members", "same_role")


def admission(offer, row, *, candidate):
    effect = offer["effect"]
    trial = offer["trial"]
    key = use_key(offer["command"], effect)
    require(offer["kind"] == "experiment" and effect["phase"] == 0 and trial["key"] == key
            and trial["command"] == offer["command"] and trial["id"] == effect["id"], "different opening role")
    issued = row["command"] == offer["command"]
    status = "same_command_only" if issued else "not_issued"
    if row["served"] and not candidate:
        require(issued, "served a different command")
        status = "served" if key in row["keys"] and row["boundary"] == "continuous" else "unobserved"
    return dict(event=row["event"], command=offer["command"], step=row["step"], prefix=row["prefix"],
                issue=row["issue"], segment=row["segment"], effect=effect, key=key,
                extra=trial.get("events", []), group=row["group"], service=status, candidate=candidate, anchor=row.get("anchor"))


def separation(groups, events, reader):
    scope = {group_of(groups.get(e), groups.get(reader)) for e in events}
    if "shared" in scope:
        return "shared"
    return "distinct" if scope == {"distinct"} else "unknown"


def progression(groups, roots, opening, active, recipient):
    """Both payments must be independent of their own admitted support."""
    early = separation(groups, roots, opening)
    later = separation(groups, [*roots, opening, *active], recipient) if active else "unknown"
    pair = {early, later}
    joint = "shared" if "shared" in pair else ("unknown" if "unknown" in pair else "distinct")
    return dict(early=early, later=later, joint=joint)


def settlement(source, row, claim):
    key = source["key"]
    current = row["checks"].get(key)
    require(row["command"] == source["command"] and key in row["keys"]
            and current and current["members"] == source["effect"]["members"]
            and len(current["observed"]) == len(current["members"]), "different or incomplete payment")
    old, value = source["effect"]["value"], current["value"]
    prior = sum(x != old for x in current["observed"])
    actual = sum(x != value for x in current["observed"])
    result = dict(event=row["event"], opened=source["event"], key=key, old=old, current=value,
                  prior=prior, actual=actual, avoided=prior-actual)
    require(result == claim, "missing or inaccurate repeated use")
    return result


def tally(links):
    """Aggregate a simultaneous cut once on each actually paid output."""
    by_event, total = {}, Counter()
    for link in links:
        r = link["record"]
        cut = r["together"]
        proof = [cut["retired"], cut["output"], r["output"], r["actual"], cut["loss"]["all"]]
        if link["event"] in by_event:
            require(by_event[link["event"]] == proof, "different comparison of one reader")
            continue
        by_event[link["event"]] = proof
        total.update(cut["loss"]["all"])
    return dict(readers=len(by_event), links=len(links), **total)


def issued(public, h, report, stream, n):
    path = h["command"]+".json"
    before = stream[n-1]["event"]
    decision = public/"decisions"/path
    route = read(decision).get("generated_route")
    # The standalone dispatch verifier pins both serialized files. The
    # Julia replay also pins the canonical hash of the original route.
    if "original" in report:
        require(report["original"] == digest(route), "different route from native replay")
    else:
        require(report["native"]["decision"] == report["decision"]
                and file_digest(public/"checks"/path) == report["receipt"], "different verified payment")
    paid = read(public/"checks"/path).get("generated_route")
    cmd = list(h["action"])
    require(file_digest(decision) == h["decision"] == report["decision"] and cmd == report.get("selected", report.get("action"))
            and report["event"] == h["event"] and report["prefix"] == h["prefix"]
            and report["step"] == h["step"]
            and before == report["before"] and bool(route) == bool(paid), "different archived dispatch")
    entry = dict(event=h["event"], step=h["step"], segment=report["segment"], group=report["confirmation"],
                 issue=h["decision"], command=cmd, prefix=h["prefix"], boundary=report["boundary"],
                 available=h["response"]["available_actions"], index=n, keys=[], reads=[], served=False,
                 checks={}, expected={}, offer=None, reused=[])
    if route:
        require(route["before"] == before == paid["before"] and route["served"] == paid["served"]
                and route["selected"] == cmd == paid["selected"] and paid["event"] == h["event"]
                and paid["boundary"] == report["boundary"], "detached payment")
        scope = stream[n-len(route["reads"]):n]
        require(scope and sorted(r["event"] for r in scope) == route["reads"], "not one continuous prefix")
        checks = {p["key"]: p for p in paid["checks"] if p["matched"] is not None}
        tables = [p for p in route["predictions"] if p["command"] == cmd]
        require(len(tables) <= 1, "duplicate signed reader")
        entry.update(served=route["served"], anchor=scope[0]["event"], error=paid["error"],
                     reads=[s["event"] for s in scope[1:]], offer=route["offer"],
                     expected={e["id"]: e for t in tables for e in t["effects"]},
                     keys=list(checks), checks=checks, reused=paid["reused"])
    return entry


def openings(public, rows, stream):
    positions = {h["event"]: i for i, h in enumerate(stream)}
    require(len(positions) == len(stream), "repeated physical event")
    events, original, candidate, claims = [], [], [], {}
    for item in rows:
        n = positions[item["event"]]
        row = issued(public, stream[n], item, stream, n)
        events.append(row)
        for charge in row["reused"]:
            ident = charge["opened"], charge["key"]
            require(ident not in claims, "repeated use of an opening")
            claims[ident] = charge
        for offer, is_new in ((row["offer"], False), ((item.get("alternate") or {}).get("offer"), True)):
            if offer and offer["kind"] == "experiment":
                source = admission(offer, row, candidate=is_new)
                if source["service"] == "served":
                    opening = row["checks"][source["key"]]
                    require(opening["id"] == source["effect"]["id"]
                            and opening["value"] == source["effect"]["value"]
                            and len(opening["observed"]) == len(source["effect"]["members"]),
                            "missing experiment members")
                    source.update(observed=opening["observed"], matched=opening["matched"])
                (candidate if is_new else original).append(source)
    lookup = {r["event"]: r for r in events}
    for source in original:
        if source["service"] != "served":
            continue
        markers = scan(source, events[source["step"]:], source["segment"])
        source["markers"] = markers
        if target := markers["same_role"]:
            claim = claims.pop((source["event"], source["key"]), None)
            source["reused"] = settlement(source, lookup[target], claim)
    require(not claims, "reported a use after deletion, expiry, or failed service")
    return lookup, original, candidate


def reader(source, r, stream, groups, together):
    n = r["index"]
    history = stream[n-len(r["reads"])-1:n]
    prefix = raw_samples(history)
    require([s.event for s in prefix] == r["reads"], "changed training labels")
    record = reading(source, prefix, stream[n-1]["response"], r["command"], stream[n]["response"],
                     groups, expected=r["expected"], together=together)
    require(record["single"]["loss"]["all"]["updated"] == r["error"], "changed originally paid error count")
    current = r["checks"].get(source["key"])
    require((record["status"] == "same") == bool(current), "wrong charge for current effect")
    observed = r["event"]
    roots = sorted(set(source["effect"]["sources"] + source["extra"]))
    direct = r["expected"][current["id"]]["sources"] if current else []
    bridge = progression(groups, roots, source["event"], (record["match"] or {}).get("proof", []), observed)
    links = dict(**bridge, opening=separation(groups, [source["event"]], observed),
                 opening_support=separation(groups, [*roots, source["event"]], observed),
                 paid_proof=separation(groups, direct, observed),
                 members=separation(groups, (record["match"] or {}).get("proof", []), observed),
                 answer=separation(groups, (record["match"] or {}).get("answer", []), observed),
                 training=separation(groups, r["reads"], observed))
    return dict(event=observed, step=r["step"], prefix=r["prefix"], opening=source["event"],
                original=source["step"], issued=r["issue"], group=r["group"], links=links,
                cited_exact=source["event"] in direct, record=record)


def series(public, rows, stream):
    return lineage(rows, stream, *openings(public, rows, stream))


def lineage(rows, stream, lookup, original, candidate):
    """Share one opening audit between the reader report and prospective comparisons."""
    groups = {name: r["group"] for name, r in lookup.items()}
    channels, cache = {}, {}
    for marker in VIEWS:
        per_event = defaultdict(list)
        for source in original:
            if target := source.get("markers", {}).get(marker):
                per_event[target].append(source)
        links = []
        for observed, claims in per_event.items():
            together = tuple(c["event"] for c in claims)
            for c in claims:
                key = c["event"], observed, together
                if key not in cache:
                    cache[key] = reader(c, lookup[observed], stream, groups, together)
                links.append(cache[key])
        channels[marker] = dict(totals=tally(links), links=links)
    return dict(steps=len(rows), services=dict(Counter(c["service"] for c in original)),
                closures=dict(Counter(c["markers"]["status"] for c in original if c.get("markers"))),
                candidates=candidate, experiments=original, channels=channels)
