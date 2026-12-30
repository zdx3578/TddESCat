"""Independent handoff outcome and preparation ranking from paid public data."""
from collections import defaultdict

from scripts.v22_generated_reads import points
from scripts.v22_operational import action, digest, legal, require


def fulfilled_scope(effect, plan):
    return digest([plan["caller"], effect["id"], effect["members"], effect["phase"],
                   effect["prior"], effect["value"], plan["holds"]])


def assess_handoff(live, caller, event, values, progress):
    effect = live["effect"]
    n = len(effect["members"])
    require(live["plan"]["caller"] == caller and live["event"] != event and len(values) == n
            and all(c == effect["value"] for c in values) and live["ready"] == 0 and 0 <= live["prior"] <= n,
            "unpaid or incomplete continuation")
    return dict(before=live["before"], opened=live["event"], event=event,
                producer=live["command"], caller=caller, program=effect["id"], holds=live["plan"]["holds"],
                prior=live["prior"], ready=live["ready"], hits=n, net=n-live["prior"], progress=progress)


def reconsider(book, frame, ordered, reads):
    """Assess local gain only on the same goal and an equal service opportunity."""
    def previous(p):
        e, plan = p["effect"], p["plan"]
        prior = book.fulfilled.get(fulfilled_scope(e, plan))
        if not prior or prior["progress"] or prior["net"] or prior["ready"]:
            return None
        if (prior["hits"] == prior["prior"] == len(e["members"])
                and all(frame[y, x] == e["value"] for x, y in e["members"])
                and {prior["before"], prior["opened"], prior["event"]} <= reads
                and book.anchor not in (prior["opened"], prior["event"])
                and prior["event"] in e["sources"]):
            return prior

    first = ordered[0]
    outcome = previous(first)
    if outcome is None:
        return first, None
    n = book.attempts[first["scope"]]
    alternatives = [p for p in ordered if p["safety"] == first["safety"]
                    and book.attempts[p["scope"]] == n
                    and p["plan"]["holds"] == outcome["holds"]
                    and len(p["effect"]["members"]) == outcome["hits"]
                    and not previous(p)]

    def unmet(p):
        return any(frame[y, x] != p["effect"]["value"] for x, y in p["effect"]["members"])

    choice = max(alternatives, key=unmet, default=first)
    return choice, dict(command=first["command"], outcome=outcome, scope=first["scope"], attempts=n,
                        safety=first["safety"], alternatives=len(alternatives),
                        redirect=choice["scope"] if alternatives else None)


def _support(projections, commands, frame, samples, prefix):
    """Index only actual alternatives and one representative per untried command class."""
    from scripts.v22_generated_routes import frozen_effects
    seen = {tuple(row.command) for row in samples}
    representatives = {}
    for cmd in commands:
        representatives.setdefault(cmd if cmd in seen else None, cmd)
    locations, possible = {}, defaultdict(list)
    for cmd in representatives.values():
        if cmd not in projections:
            projections[cmd] = frozen_effects(samples, frame, list(cmd), prefix=prefix)
        evidence = defaultdict(list)
        for e in projections[cmd].values():
            for x, y in e["members"]:
                for support in e["evidence"]:
                    if not e["phase"]:
                        possible[x, y, support["value"]].append(cmd)
                    evidence[x, y].append((e["phase"], support["value"], support["sources"]))
        locations[cmd] = evidence
    return locations, possible


def _demands(commands, frame, samples, prefix):
    from scripts.v22_generated_routes import rebuild_guards
    # The public command order for a consumer differs from the producer's
    # original menu order. Preserve both tie breaks and every real member.
    grouped = defaultdict(list)
    for sites, values in prefix.groups():
        pairs = sorted({(tuple(row.command), v) for row, v in zip(samples, values, strict=True)
                        if v and tuple(row.command) in commands})
        for c, v in pairs:
            prior, value = divmod(v, 256)
            members = points(prefix.width, sites)
            need = [[x, y, prior] for x, y in members if frame[y, x] != prior]
            if not need:
                continue
            caller = list(c)
            witness = rebuild_guards(frame, samples, caller, sites, prior, value, allow_absent=True)
            if witness is None:
                continue
            more, _, supports = witness
            effect = dict(id=digest([sites, 0, prior, value]), members=members, prior=prior,
                          guards=need+more, phase=0, value=value, sources=supports)
            hold = sorted(more+[[x, y, prior] for x, y in members if frame[y, x] == prior])
            grouped[c].append((caller, effect, sorted(need), hold))
    for c in sorted(grouped):
        yield from grouped[c]


def _predecessor(cmd, locations, needed, guards, *, samples=None, frame=None):
    observations = defaultdict(dict)
    for x, y in needed.keys() | guards.keys():
        for phase, v, refs in locations[cmd].get((x, y), ()):
            if (x, y) in guards and v != guards[x, y]:
                return None
            if not phase:
                for ref in refs:
                    observations[ref][x, y] = v
    if not any(needed.items() <= row.items() for row in observations.values()):
        return None
    goal = (needed | guards).items()
    covered = True
    if samples is not None:
        from scripts.v22_generated_routes import source_coverage
        covered, damage = source_coverage(cmd, samples, frame, needed, guards, observations)
        if damage:
            return None
    complete = [goal <= row.items() for row in observations.values()]
    unknown = any(row.items() < goal for row in observations.values())
    return [covered and all(complete), any(complete), not covered or unknown], observations.keys()


def preparations(book, decision, frame, menu, samples, projections, prefix, *, audit=False):
    """Rebuild *all* live predecessors once a completed consumer can affect priority."""
    offered = []
    commands = {action(p["action"]): None for p in decision["candidates"]
                if legal(action(p["action"]), frame, menu) and p["action"]["id"] in range(1, 7)}
    removed = {r["scope"] for r in decision["generated_route"]["answered"]}
    locations, possible = _support(projections, commands, frame, samples, prefix)
    for caller, e, missing, hold in _demands(commands, frame, samples, prefix):
        rare = min(missing, key=lambda k: len(possible[tuple(k)]))
        if not possible[tuple(rare)]:
            continue
        needed = {(x, y): v for x, y, v in missing}
        guards = {(x, y): v for x, y, v in hold}
        candidates = {}
        sources = set(e["sources"])
        for cmd in possible[tuple(rare)]:
            proof = _predecessor(cmd, locations, needed, guards, frame=frame,
                                 samples=samples if "search_experiment_version" in decision else None)
            if proof is not None:
                safety, events = proof
                candidates[cmd] = safety
                sources.update(events)
        for cmd, safety in candidates.items():
            scope = digest(["prepare", cmd, e["members"], e["guards"], 0, e["prior"], e["value"], caller])
            support = sorted(sources)
            lost = digest([scope, e["sources"], support]) in book.failed
            if scope in removed or (lost and not audit):
                continue
            audit_fields = dict(withdrawn=lost, sources=support) if audit else {}
            offered.append(dict(command=list(cmd), scope=scope, effect=e,
                                plan=dict(caller=caller, holds=hold), safety=safety, **audit_fields))
    return sorted(offered, key=lambda p: (book.attempts[p["scope"]], not p["safety"][0]))


def verify_priority(book, decision, frame, menu, samples, projections, prefix, reads):
    issue = decision["generated_route"]
    claim, offer = issue["reconsidered"], issue["offer"]
    if not offer or offer["kind"] != "prepare" or not book.fulfilled:
        require(claim is None, "priced a different use or an unpaid handoff")
        return
    ordered = preparations(book, decision, frame, menu, samples, projections, prefix)
    require(ordered, "missing predecessor after handoff")
    chosen, expected = reconsider(book, frame, ordered, reads)
    require(chosen["scope"] == offer["scope"] and digest(claim) == digest(expected),
            "incorrect subgoal priority, protected scope or settled outcome")
