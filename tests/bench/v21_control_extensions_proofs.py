"""Recheck candidate contact provenance and construct joint source and destination bindings."""

from collections import Counter
from pathlib import Path

from tests.bench import v21_control_extensions_classes as classes
from tests.bench import v21_control_extensions_compile as compile_points
from tests.bench import v21_control_extensions_issue as probe
from tests.bench import v21_control_extensions_terms as terms
from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import digest, require
from tests.bench.v21_target_control_query import Query
from tests.bench.v21_target_control_terms import linked, requested, transitions


def match(folder, points):
    seal = read(folder/"signed.json")
    require(digest(points/"registered.json") == seal["input"] and seal["reader"] == digest(Path(probe.__file__))
            and seal["model"]["model"] == probe.MODEL and seal["endpoints"] == probe.issue.ENDPOINTS
            and seal["forecasts"] == digest(folder/"models.jsonl.gz"), "wrong query manifest")
    return seal


def streams(public, frozen, points, signed):
    match(signed, points)
    series = compile_points.openings(public, frozen)
    for (q, ledger, fixed), ticket, row in zip(series, compile_points.public_points(points),
                                               records(signed/"models.jsonl.gz"), strict=True):
        require(q["prefix"] == row["prefix"] and row["ticket"] == stamp(ticket), "moved command proposal")
        commands = probe.requests(q, ticket)
        models = probe.issue.readback(q, commands, row)
        yield q, ledger, fixed, ticket, models, row


def read_effect(model, site, w, frame):
    if model.status == "hold":
        return frame[site]
    return next((b for x, y, a, b in model.edits | model.held if x+y*w == site), None)


def physical_sources(cmd, view, goal, atoms):
    history = []
    for key, examples in classes.profiles(cmd, view.ledger, view.menu, view.before):
        fact = classes.relation(examples, view.before, goal.required, atoms)
        history.append(dict(fact, condition=key, sources=[e.step for e in examples]))
    return history


def offers(q, ledger, ticket, models, atoms):
    if not ticket["points"]:
        return []
    goal = requested(q)
    facts = {e.step: e for e in ledger.examples}
    view = Query(q, ledger)
    menu = []
    for point in ticket["points"]:
        cmd = tuple(point["command"])
        closest = view.near(cmd, goal.required)
        misses = [e.step for e in closest if any(e.after[j] != b for j, (a, b) in goal.required.items())]
        require(cmd not in view.allowed and cmd[0] == 6 and all(step in facts for step in point["direct"]),
                "illegal contact role")
        variants = []
        for k, witness in enumerate(point["aligned"]):
            e = facts[witness["step"]]
            writes = terms.projected(e, view.before, goal, cmd, witness)
            if writes:
                variants.append(dict(owner=k, source=e.step, changes=sorted(writes.items()),
                                     near=view.distance(e).bit_count()))
        menu.append(dict(command=cmd, direct=sorted(models[cmd].edits), hold=models[cmd].status == "hold",
                         held=sorted(models[cmd].held), nearest=[e.step for e in closest],
                         counterexamples=misses, variants=variants,
                         profiles=physical_sources(cmd, view, goal, atoms)))
    return menu


def build(args):
    manifest = match(args.direct, args.points)
    require(args.direct.resolve() != args.reverse.resolve() and match(args.reverse, args.points) == manifest,
            "query order is unstable or absent")
    atoms, entries = {}, []
    counts = Counter()
    for q, ledger, fixed, ticket, models, row in streams(args.public, args.frozen, args.points, args.direct):
        goal = requested(q)
        ownership = offers(q, ledger, ticket, models, atoms)
        counts.update(openings=1, contacts=len(ownership), queried=bool(ownership))
        for data in ownership:
            counts["whole_variants"] += len(data["variants"])
            counts["profiles"] += len(data["profiles"])
            counts["contradicted"] += bool(data["counterexamples"])
            for p in data["profiles"]:
                counts.update(labels=len(p["labels"]), touched=bool(p["labels"]))
        rival = []
        if models:
            before = bytes.fromhex(q["before"])
            rival = [read_effect(models[tuple(q["baseline"])], j, q["extent"][1], before)
                     for j in goal.required]
        entries.append(dict(game=q["game"], step=q["step"], prefix=q["prefix"], forecasts=stamp(row),
                            menu=ownership, rival=rival, previous=fixed["command"] if fixed else None,
                            target=stamp(q["target"]), fixed_reason=fixed["reason"] if fixed else None))
    require(counts["contacts"] == manifest["counts"]["supplementary"]
            and counts["queried"] == manifest["counts"]["exposures"], "incomplete contact hypotheses")
    return entries, list(atoms), counts


def supplement(frame, w, incoming, held, protected):
    """Keep every protected site. A conflicting direct component is withheld as a unit."""
    approved = dict(protected)
    proposals = {x+y*w: (a, b) for x, y, a, b in incoming}
    against = {x+y*w for x, y, a, _ in held if x+y*w in approved and approved[x+y*w] != a}
    for x, y, a, b in held:
        require(frame[x+y*w] == a == b and x+y*w not in proposals, "invalid held member")
        approved.setdefault(x+y*w, b)
    rejected = []
    for part in linked(proposals, transitions(proposals), w, len(frame)//w):
        conflict = [j for j in part if j in approved and approved[j] != proposals[j][1]]
        if conflict:
            against.update(conflict)
            rejected.append(part)
        else:
            approved.update((j, proposals[j][1]) for j in part)
    return approved, sorted(against), rejected


def effects(q, point, evidence, codes):
    """Explicit alternative explanations. Do not attribute support to an unissued action."""
    frame = bytes.fromhex(q["before"])
    w = q["extent"][1]
    target = requested(q).required
    direct = {x+y*w: b for x, y, _, b in evidence["direct"]}
    known = dict(direct)
    known.update((x+y*w, b) for x, y, _, b in evidence["held"])
    if evidence["hold"]:
        known.update((i, frame[i]) for i in target)
    agreement = [i for i, (_, expected) in target.items() if known.get(i) == expected]
    disagreement = [i for i, (_, v) in target.items() if i in known and known[i] != v]
    observed = evidence["counterexamples"]
    result = [dict(kind="current", role=None, changes=sorted(known.items()), denied=[], withheld=[],
                   rank=[1, 0], supported=not observed, eligible=not observed)]
    for i, p in enumerate(evidence["profiles"]):
        restored = classes.restore(p, codes, frame, target)
        p.update(restored)
        if p["complete"]:
            values, conflict, declined = supplement(frame, w, evidence["direct"], evidence["held"], p["resolved"])
            result.append(dict(kind="origins", role=i, changes=sorted(values.items()),
                               denied=conflict, withheld=declined,
                               rank=[0, -len(p["sources"]), i], supported=True,
                               eligible=not disagreement))
    for i, variant in enumerate(evidence["variants"]):
        proof = point["aligned"][variant["owner"]]
        values, conflict, declined = supplement(frame, w, evidence["direct"], evidence["held"], variant["changes"])
        identity = proof["basis"] == 0
        invariant = not proof["palette"]
        rank = [2, int(not invariant), int(not identity), len(conflict), variant["near"],
                abs(proof["dx"])+abs(proof["dy"]), -proof["step"], proof["basis"]]
        result.append(dict(kind="transport", role=i, changes=sorted(values.items()), denied=conflict,
                           withheld=declined, rank=rank, supported=not observed,
                           eligible=not observed and not disagreement and not conflict))
    evidence.update(model_hits=agreement, model_rejections=disagreement)
    return result
