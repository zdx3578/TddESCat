"""Recompute command evidence, scope, origin sufficiency and selection before any branch is opened."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v21_control_authority_diagrams as verification
from tests.bench import v21_control_authority_issue as issue
from tests.bench import v21_control_extensions_classes as classes
from tests.bench import v21_control_extensions_scope as context
from tests.bench import v21_control_extensions_terms as terms
from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import Forecast, canonical, digest, require, save
from tests.bench.v21_cross_control_protocol import opening
from tests.bench.v21_target_control_query import Query
from tests.bench.v21_target_control_terms import requested


def material(raw):
    text = raw["generated"]
    edits = [] if text in ("hold", "unknown") else [list(map(int, part.split(","))) for part in text.split()]
    return dict(command=raw["command"], edits=edits, held=[x[1:] for x in raw["held"]],
                hold=text == "hold", reads=raw["reads"])


def signature(q, prior, sources, option):
    frame = bytes.fromhex(q["before"])
    width = q["extent"][1]
    pixels = [x for j in range(width) for x in frame[j::width]]
    return stamp(dict(before=str(q["step"]-1), extent=q["extent"], pixels=pixels, menu=sorted(q["menu"]),
                      target=sorted(q["target"]), original=sorted(q["commands"]), anchor=prior["command"],
                      opponent=q["baseline"], sources=sources, mode=option["mode"],
                      representative=option["representative"], kind=option["kind"], strict=option["strict"],
                      writes=option["reading"], proof=option["proof"], model=option["model"]))


def authorization(q, point, record, scope):
    expected = [dict(source=str(w["step"]), basis=w["basis"], offset=[w["dx"], w["dy"]], palette=w["palette"])
                for w in point["aligned"]]
    require(record["command"] == point["command"] and record["direct"] == list(map(str, point["direct"]))
            and sorted(record["aligned"], key=canonical) == sorted(expected, key=canonical),
            "trigger, transform or source evidence changed")
    require(tuple(record["representative"]) == scope["representative"] and record["area"] == scope["area"]
            and record["mode"] == ("representative" if scope["at_probe"] else "unregistered")
            and record["status"] == ("queried" if scope["at_probe"] else "unbound_point"),
            "wrong visible representative or invented coordinate proof")
    require(record["command"] not in q["commands"], "old proposal counted twice")
    if not scope["at_probe"]:
        require(not record["offers"] and "model" not in record, "queried an unbound point")


def candidate(command, view, diagrams, target, rival, active, raw, near, frame, goal, stats):
    supplied = material(raw)
    options, profiles = [], []
    strict = "refuted" if any(rival) else "supported" if all(v is False for v in rival) else "unknown"

    def propose(model, code, proof):
        if not all(diagrams.votes(model, target)):
            return
        reading = supplied
        if proof:
            prior = {str(int(i)-1) for i in proof["sources"]}
            sources = sorted(set(raw["reads"]) | set(proof["sources"]) | prior)
            reading = dict(command=list(command), hold=False, reads=sources,
                           edits=list(map(list, sorted(model.edits))), held=list(map(list, sorted(model.held))))
        options.append(dict(kind=code, strict=strict, proof=proof, reading=reading))

    if not near:
        propose(active, "current", None)
    for condition, examples in classes.profiles(command, view.ledger, view.menu, frame):
        status, proof, expected = verification.origin(examples, frame, view.w, goal, active, diagrams)
        profiles.append(dict(condition=condition, status=status, sources=[str(e.step) for e in examples]))
        stats["origins_"+status] += 1
        if proof:
            propose(expected, "origins", dict(proof, condition=condition))
    return profiles, options


def choose(rows, origins):
    choices = []
    for row in rows:
        for option in row["offers"]:
            prior = option["proof"]
            if prior and not origins:
                continue
            score = (int(not prior), -len(prior["sources"]) if prior else 0, -len(row["direct"]),
                     -len(row["aligned"]), row["command"])
            bound = {k: row[k] for k in ("command", "mode", "representative", "model")}
            choices.append((score, dict(bound, **option)))
    return min(choices, key=lambda pair: pair[0])[1] if choices else None


def incumbent(entry, target, anchor, opponent, models, forecasts):
    diagrams = verification.Diagrams()
    votes = {c: diagrams.votes(forecasts[c], target) for c in sorted(models)}
    rival = votes[opponent]
    available = [c for c, readings in votes.items() if c != opponent and all(readings)]
    require(bool(available), "incumbent arm with no full answer")
    scores = []
    for c, readings in votes.items():
        opposition = readings.count(False)
        code = ("comparison" if c == opponent else "covered" if c in available
                else "opposed" if opposition else "unknown")
        scores.append(dict(hit=readings.count(True), contradicted=opposition,
                           distinct=sum(a is True and b is False for a, b in zip(readings, rival, strict=True)),
                           shared=sum(a is b is True for a, b in zip(readings, rival, strict=True)),
                           unknown=readings.count(None), status=code))

    def rank(c):
        distance = [abs(x-y) for x, y in zip(c, anchor, strict=True)]
        return sum(map(bool, distance)), sum(distance), c

    selected = min(available, key=rank)
    expected = dict(selected=list(selected), scores=scores,
                    reason="covered" if selected == anchor else "complete_substitute",
                    strict="refuted" if any(rival) else "supported" if all(v is False for v in rival) else "unknown")
    require(entry["vote"] == expected and entry["reading"] == material(models[selected]),
            "changed selection on the original menu")
    result = diagrams.compare(entry["certificate"])
    return Counter({"original_"+k: v for k, v in result.items()}, original_reselected=int(selected != anchor))


def examine(q, ledger, fixed, ticket, source, result, stats, version):
    plan = result["plan"]
    require(result["granted"] is False and plan["anchor"] == fixed["command"] and
            plan["opponent"] == q["baseline"] and plan["before"] == str(q["step"]-1),
            "claim to authority or wrong retained role")
    diagrams = verification.Diagrams()
    sources = list(map(str, range(q["segment"], q["step"]))) if ledger.examples else []
    requested_points = ticket["points"]
    require(plan["anchors"] == ticket["costs"].get("anchors", 0), "lost anchors")
    stats.update(questions=1, anchors=plan["anchors"])
    status = "no_contact" if ledger.examples else "empty_history"
    count = 0
    if requested_points:
        view = Query(q, ledger)
        goal = requested(q)
        models = {tuple(f["command"]): f for f in source["models"]}
        available = set(source["available"])
        require(set(sources) <= available and all(int(i) < q["step"] for i in available)
                and (version != "segment" or available == set(sources)), "crossed or future evidence")
        frame = opening(q)
        forecasts = {c: Forecast.parse(row, frame, available) for c, row in models.items()}
        status = "unsupported"
        for old in sorted(map(tuple, q["commands"])):
            inspected = diagrams.votes(forecasts[old], q["target"])
            count += 1
            if old == view.rival:
                rival = inspected
            elif all(inspected):
                status = "already_covered"
                break
        if status != "already_covered":
            points = context.contexts(q, ledger, dict(menu=requested_points))
            for point, record, scope in zip(requested_points, plan["rows"], points, strict=True):
                authorization(q, point, record, scope)
                stats.update(contacts=1, literal=bool(point["direct"]), alignment=len(point["aligned"]))
                if not scope["at_probe"]:
                    stats.update(unregistered=1, earlier_nonrepresentative=bool(scope["earlier"]))
                    continue
                count += 1
                command = tuple(point["command"])
                closest = view.near(command, goal.required)
                witnesses = [str(e.step) for e in closest]
                misses = [str(e.step) for e in closest if any(e.after[i] != b for i, (_, b) in goal.required.items())]
                require(witnesses == record["nearest"] and misses == record["counterexamples"],
                        "changed frontier or unreported contradiction")
                stats.update(queried=1, counters=bool(misses))
                raw = models[command]
                profiles, options = candidate(command, view, diagrams, q["target"], rival, forecasts[command],
                                               raw, misses, view.before, goal, stats)
                require(record["model"] == stamp(material(raw)) and profiles == record["profiles"]
                        and record["offers"] == options, "changed prediction, evidence or supplementary proposal")
                stats.update(proposals=len(options), addresses=bool(options))
                stats.update("strict_"+o["strict"] for o in options)
            if plan["origins"]:
                status = "proposed"
                sources += sorted(available-set(sources))
    if status == "already_covered":
        base = tuple(fixed["command"])
        sub = {tuple(c): models[tuple(c)] for c in q["commands"]}
        stats.update(incumbent(result["incumbent"], q["target"], base, view.rival, sub, forecasts))
    else:
        require(result["incumbent"] is None, "changed legacy scope")
    if status not in ("unsupported", "proposed"):
        require(plan["rows"] == [], "issued after an early stop")
    require(plan["status"] == status and plan["queries"] == count and plan["sources"] == sources
            and plan["product"] == sum(len(p["move"])**2 for p in diagrams.bindings), "changed plan or budget")
    for name in ("current", "origins"):
        require(plan[name] == choose(plan["rows"], name == "origins"), "ranking differs")
        stats[name] += bool(plan[name])
    expected = signature(q, fixed, sources, plan["origins"]) if plan["origins"] else None
    require(expected == plan["signature"], "different proposal signature")
    stats.update(diagrams.compare(result["certificate"]))
    stats.update(queries=count, product=plan["product"])
    stats["status_"+status] += 1

def check_rows(args):
    streams = issue.compile_points.openings(args.public, args.frozen)
    tickets = issue.compile_points.public_points(args.points)
    models = issue.views(args.views, args.points)
    original = records(args.previous/"models.jsonl.gz")
    require(digest(args.previous/"models.jsonl.gz") ==
            "aa0f572148019944a35e070334b63f270e88b30c8ffcf99483109eda38245696", "different preceding experiment")
    plans = records(args.direct/"requests.jsonl.gz")
    stats, counts = defaultdict(Counter), Counter()
    for (q, ledger, fixed), ticket, effects, old, plan in zip(streams, tickets, models, original, plans, strict=True):
        role = fixed["reason"] if fixed else "absent"
        require(all(q[k] == plan[k] for k in ("step", "stream", "prefix", "baseline", "image"))
                and plan["target"] == stamp(q["target"]) and plan["original"] == stamp(q["commands"])
                and plan["anchor"] == (fixed["command"] if fixed else None) and plan["role"] == role
                and plan["effects"] == list(map(stamp, effects)), "different authority opportunity")
        expected = issue.historical.requests(q, ticket)
        require(old["prefix"] == plan["prefix"] and old["models"] == effects[0]["models"],
                "level replay differs from historical action models")
        for record in effects:
            require(record["prefix"] == plan["prefix"] and stamp(ticket) == record["ticket"] and
                    [f["command"] for f in record["models"]] == expected, "wrong prior action order")
        for a, b in zip(effects[0]["models"], effects[1]["models"], strict=True):
            counts.update(models=1, past_episode=any(int(n) < q["segment"] for n in a["reads"]),
                          changed_net=a["generated"] != b["generated"], changed_held=a["held"] != b["held"],
                          changed_reads=a["reads"] != b["reads"])
        points, cost = terms.generate(q, fixed, ledger)
        require(canonical(points) == canonical(ticket["points"]) and cost == ticket["costs"],
                "different command witnesses")
        asked = role == "fallback" and 6 in q["menu"]
        counts.update(openings=1, targets=bool(fixed), eligible=asked, known_question=bool(points))
        require(set(plan["views"]) == (set(issue.VIEWS) if asked else set()), "different eligibility")
        if asked:
            for version, source in zip(issue.VIEWS, effects, strict=True):
                examine(q, ledger, fixed, ticket, source, plan["views"][version], stats[version], version)
    return counts, stats


def check(args):
    require(args.direct.resolve() != args.reverse.resolve(), "only one ordering")
    one = digest(args.direct/"signed.json")
    seal = read(args.direct/"signed.json")
    require(one == digest(args.reverse/"signed.json") and
            seal["journal"] == digest(args.direct/"requests.jsonl.gz") == digest(args.reverse/"requests.jsonl.gz")
            and seal["sources"] == issue.sources() and seal["original"] == digest(args.public)
            and seal["target"] == digest(args.frozen/"frozen.json") and seal["views"] == issue.VIEWS,
            "different source, terminal result or order")
    counts, stats = check_rows(args)
    save(args.output, dict(checker=digest(Path(__file__)), diagrams=digest(Path(verification.__file__)),
                           registration=one, counts=counts, stats=stats))
    print(counts, dict(stats), digest(args.output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("public", "frozen", "points", "views", "previous", "direct", "reverse", "output"):
        parser.add_argument(key, type=Path)
    check(parser.parse_args())
