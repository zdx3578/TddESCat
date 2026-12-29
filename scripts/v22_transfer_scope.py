"""Independent role-scope audit on completed sibling arms.

Only public pre-action colour readings can split a role. The learner receives
no role hints, selection labels, questions or test replies. The baseline and
the revised projection use the exact same command and ordered member lists.
"""
from collections import Counter, defaultdict
from itertools import combinations

from scripts.v22_generated_reads import minimal_keys
from scripts.v22_operational import digest, require
from scripts.v22_reader_branches import charts, proposals


def ink(frame, x, y):
    return frame[y][x] if 0 <= y < len(frame) and 0 <= x < len(frame[y]) else None


def demanded_keys(demand, ports, columns, edges):
    """Test existence in each equal-input subset, keeping both counterexamples and all supports.

    A minimal transversal fits a row exactly when the larger set of agreeing
    ports already separates the historical outcomes. One deletion-minimal
    subset per supported row suffices for a fixed demand.
    """
    frame, origins = demand
    found = set()
    applications = []
    for u, v in sorted(set(origins)):
        values = [ink(frame, u+x, v+y) for x, y in ports]
        rejected = []
        for i, row in enumerate(zip(*columns, strict=True), 1):
            kept = {j for j, (x, y) in enumerate(zip(values, row, strict=True), 1) if x == y}
            failure = next((pair for edge, pair in edges.items() if edge.isdisjoint(kept)), None)
            if failure:
                rejected.append([i, *failure])
                continue
            for j in sorted(kept, reverse=True):
                kept.remove(j)
                if any(edge.isdisjoint(kept) for edge in edges):
                    kept.add(j)
            found.add(tuple(sorted(kept)))
        applications.append(dict(origin=[u, v], values=values, rejected=rejected))
    return list(map(list, sorted(found))), applications


def resolve(shape, rows, frames, *, demand=None):
    """Check all minimal keys on the first sufficient neighbourhood.

    Missing pixels never count as evidence. Search expands only after a
    measured conflict. Each retained deletion points to two unlike outcomes
    on inputs identical with that coordinate omitted.
    """
    require(rows and len({r[0] for r in rows}) == len(rows), "repeated or missing evidence")
    result = dict(events=[r[0] for r in rows], origins=[[r[2], r[3]] for r in rows],
                  outputs=[list(r[4]) for r in rows])
    n = len(rows)
    cells = {(x, y) for x, y, _ in shape}
    seen = cells.copy()
    columns, ports = [], []
    radius = 0
    while True:
        same = {}
        for i, (_, _, _, _, output) in enumerate(rows):
            read = tuple(col[i] for col in columns)
            if same.setdefault(read, output) != output:
                break
        else:
            break
        # The common interior of translated rectangular frames is convex.
        # An absent port cannot lead to a later common interior.
        frontier = {(x+u, y+v) for x, y in cells for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1))}
        cells = set()
        for x, y in sorted(frontier-seen):
            seen.add((x, y))
            col = [ink(frames[j], u+x, v+y) for _, j, u, v, _ in rows]
            if None not in col:
                cells.add((x, y))
                if len(set(col)) > 1:
                    ports.append([x, y])
                    columns.append(col)
        if not cells:
            return dict(**result, status="inseparable", radius=None, ports=ports, columns=columns,
                        keys=[], deletions=[])
        radius += 1

    # Collapse equal edges before the independent transversal calculation.
    edges = {}
    if radius:
        for i, j in combinations(range(n), 2):
            if rows[i][4] != rows[j][4]:
                edge = frozenset(k for k, col in enumerate(columns, 1) if col[i] != col[j])
                edges.setdefault(edge, (i+1, j+1))
    if radius and demand is not None:
        keys, result["applications"] = demanded_keys(demand, ports, columns, edges)
    else:
        keys = sorted(sorted(key) for key in minimal_keys(edges))
    deletions = [[[k, *next(pair for edge, pair in edges.items() if edge.intersection(key) == {k})]
                  for k in key] for key in keys]
    return dict(**result, status="narrowed" if radius else "constant", radius=radius, ports=ports,
                columns=columns, keys=keys, deletions=deletions)


def apply(proof, frame, origin, *, exclude=()):
    u, v = origin
    if "applications" in proof:
        values = [ink(frame, u+x, v+y) for x, y in proof["ports"]]
        require(not exclude and any(c["origin"] == [u, v] and c["values"] == values
                                    for c in proof["applications"]), "recompile changed demand")
    answers = defaultdict(set)
    used = []
    for index, key in enumerate(proof["keys"], 1):
        if any(k in exclude for k in key):
            continue
        raw = [proof["ports"][k-1] for k in key]
        target = [ink(frame, u+x, v+y) for x, y in raw]
        if None in target:
            continue
        matches = [i for i in range(len(proof["events"]))
                   if [proof["columns"][k-1][i] for k in key] == target]
        if not matches:
            continue
        used.append(index)
        for i in matches:
            answers[tuple(proof["outputs"][i])].add(i+1)
    value = list(next(iter(answers))) if len(answers) == 1 else None
    return dict(value=value, status="accepted" if value is not None else "disagreement" if answers else "unbound",
                used=used, support=sorted(set().union(*answers.values())))


def shape_key(chart, claim):
    return tuple(map(tuple, chart["shape"])), tuple(claim["key"])


def learn(panels):
    """Rebind each chart on every observed panel, including inactive objects."""
    require(panels and all(set(p) == {"frame", "arms"} and
            all(set(a) == {"command", "frames"} for a in p["arms"]) for p in panels), "unexpected training columns")
    models = [charts(p) for p in panels]
    events = [event for model in models for event in model["events"]]
    require(len(events) == len(set(events)), "repeated historical event")
    table = {}
    frames = [p["frame"] for p in panels]
    for j, (panel, own) in enumerate(zip(panels, models, strict=True)):
        commands = [a["command"] for a in panel["arms"]]
        req = dict(frame=panel["frame"], commands=commands, menu=sorted({a for a, _, _ in commands}))
        for model in models:
            by_id = {c["id"]: c for c in model["charts"]}
            for i, row in enumerate(proposals(model, req)):
                event = own["events"][i]
                terminal = panel["arms"][i]["frames"][-1]
                for c in row["claims"]:
                    key = shape_key(by_id[c["chart"]], c)
                    x, y = c["members"][0]
                    result = tuple(terminal[v][u] for u, v in c["members"])
                    atom = (event, j, x, y, result)
                    require(table.setdefault(key, {}).setdefault(event, atom) == atom, "conflicting member order")
    rules = []
    for (shape, key), atoms in sorted(table.items()):
        # Event ordering follows the evidence, independent of chart reuse.
        rows = [atoms[e] for e in events if e in atoms]
        proof = resolve(shape, rows, frames)
        rules.append(dict(shape=list(map(list, shape)), key=list(key), proof=proof, id=digest([shape, key, proof])))
    return models, rules


def predict(models, rules, request):
    require(set(request) == {"frame", "commands", "menu"}, "unexpected application columns")
    index = {shape_key(r, r): r for r in rules}
    claims = []
    for k, model in enumerate(models, 1):
        by_id = {c["id"]: c for c in model["charts"]}
        for row in proposals(model, request):
            for c in row["claims"]:
                key = shape_key(by_id[c["chart"]], c)
                r = index[key]
                projected = apply(r["proof"], request["frame"], c["members"][0])
                before = None if c["value"] is None else [c["value"]]*len(c["members"])
                claims.append(dict(model=k, chart=c["chart"], command=row["command"], members=c["members"],
                                   new=c["new_binding"], before=before, rule=r["id"], after=projected.pop("value"),
                                   **projected))
    return claims


def audit(panels, issued, request):
    require(set(request) == {"frame", "commands", "menu"}, "unexpected application columns")
    models, rules = learn(panels)
    require(issued["rules"] == rules and issued["models"] == [digest(m) for m in models], "changed rule or proof")
    claims = predict(models, rules, request)
    require(claims == issued["claims"], "different role application")
    return claims


def measure(claims, replies):
    counts = Counter(total=0, held=0, unknown=0, compared=0, before=0, after=0, recovered=0, regressed=0,
                     unresolved=0, changed=0, newly_bound=0, newly_supported=0, unsupported=0)
    for c in claims:
        counts["total"] += 1
        frame = replies[tuple(c["command"])]
        if frame is None:
            counts["unknown"] += 1
            continue
        actual = [frame[y][x] for x, y in c["members"]]
        old = actual == c["before"]
        new = actual == c["after"]
        counts["before"] += old
        counts["after"] += new
        if c["after"] is None:
            counts["held"] += 1
            counts["unresolved"] += old
        elif c["before"] is None:
            counts["newly_bound"] += 1
            counts["newly_supported"] += new
        else:
            counts["compared"] += 1
            counts["recovered"] += new and not old
            counts["regressed"] += old and not new
            counts["changed"] += c["after"] != c["before"]
            counts["unsupported"] += not new and not old
    return dict(counts)


def grouped(claims, replies):
    """Model calls, distinct command/member pairs and incompatible baselines."""
    profiles = sorted({c["model"] for c in claims})
    calls = []
    for model in profiles:
        current = [c for c in claims if c["model"] == model]
        calls.append(dict(model=model, all=measure(current, replies),
                          new=measure([c for c in current if c["new"]], replies)))
    children = defaultdict(list)
    for c in claims:
        children[target_key(c)].append(c)
    agreed = []
    for group in children.values():
        if all(c["after"] == group[0]["after"] and c["before"] == group[0]["before"] for c in group):
            agreed.append(dict(group[0], new=all(c["new"] for c in group)))
    return dict(calls=calls, combined=measure(claims, replies), distinct=len(children), agreed=measure(agreed, replies),
                novel=measure([c for c in agreed if c["new"]], replies), mixed=len(children)-len(agreed))


def ablate(issued, request, replies):
    """Remove individual ports, then the entire new reading, on actual support."""
    index = {r["id"]: r["proof"] for r in issued["rules"]}
    counts = Counter(eligible=0, removed=0, substituted=0, lost=0, different=0, all_lost=0,
                     reverted_to_error=0, witnesses=0, proofs=0)
    examples = {}
    for proof in index.values():
        if proof["status"] == "narrowed":
            counts["proofs"] += len(proof["keys"])
            counts["witnesses"] += sum(map(len, proof["deletions"]))
    for c in issued["claims"]:
        rule = index[c["rule"]]
        if rule["status"] != "narrowed" or c["after"] is None:
            continue
        base = c["members"][0]
        all_ports = {port for key in rule["keys"] for port in key}
        removed, surviving = 0, 0
        for port in sorted(all_ports):
            dropped = apply(rule, request["frame"], base, exclude={port})
            removed += 1
            if dropped["value"] == c["after"]:
                surviving += 1
            else:
                counts["lost" if dropped["value"] is None else "different"] += 1
        counts["removed"] += removed
        counts["substituted"] += surviving
        counts["eligible"] += 1
        reduced = apply(rule, request["frame"], base, exclude=all_ports)
        require(reduced["value"] is None, "retained an answer after deleting its distinguishing inputs")
        counts["all_lost"] += 1
        reply = replies[tuple(c["command"])]
        if reply is None or c["before"] is None or c["before"] == c["after"]:
            continue
        actual = [reply[y][x] for x, y in c["members"]]
        status = "recovered" if c["after"] == actual else "regressed" if c["before"] == actual else "both_wrong"
        counts["reverted_to_error"] += status == "recovered"
        if status not in examples:
            i, j = rule["deletions"][0][0][1:]
            examples[status] = dict(command=c["command"], model=c["model"], members=c["members"], rule=c["rule"],
                                    before=c["before"], after=c["after"], actual=actual,
                                    witnesses=[dict(event=rule["events"][r-1], origin=rule["origins"][r-1],
                                                    value=rule["outputs"][r-1]) for r in (i, j)],
                                    alternatives=surviving, deleted=removed, without=reduced["status"])
    return dict(counts=dict(counts), examples=examples)


def target_key(c):
    return tuple(c["command"]), tuple(map(tuple, c["members"]))


def evidence_overlap(training, request, issued):
    history = {tuple(a["command"]) for p in training for a in p["arms"]}
    roles = {r["id"]: r["proof"] for r in issued["rules"]}
    observed = defaultdict(list)
    for c in issued["claims"]:
        proof = roles[c["rule"]]
        observed[target_key(c)].append(any(c["members"][0] == proof["origins"][i-1] for i in c["support"]))
    return dict(same_frame=sum(p["frame"] == request["frame"] for p in training),
                seen_commands=sum(tuple(c) in history for c in request["commands"]),
                bound_on_same_members=sum(any(group) for group in observed.values()))


def folds(panels, request, n):
    from bisect import bisect_left

    order = sorted({tuple(a["command"]) for p in panels for a in p["arms"]})
    require(1 < n <= len(order), "not enough distinct commands")
    for k in range(n):
        removed = set(order[k::n])
        active, training = [], []
        for index, panel in enumerate(panels, 1):
            arms = [a for a in panel["arms"] if tuple(a["command"]) not in removed]
            if arms:
                active.append(index)
                training.append(dict(frame=panel["frame"], arms=arms))
        targets = [c for c in request["commands"] if bisect_left(order, tuple(c)) % n == k]
        require(not ({tuple(c) for c in targets} & {tuple(a["command"]) for p in training for a in p["arms"]}),
                "test command in training panel")
        yield k+1, active, training, dict(request, commands=targets)


def audit_holdout(training, request, issued, held):
    require(held["n"] == 5 and all(held[k] == issued[k] for k in ("training", "application", "backend")),
            "different holdout sources")
    current, sizes = [], []
    for fold, record in zip(folds(training, request, held["n"]), held["answers"], strict=True):
        k, active, panels, target = fold
        require(record["k"] == k and record["commands"] == target["commands"] and
                record["active"] == active and record["training"] == digest(panels), "misassigned training fold")
        rows = audit(panels, record, target)
        current.extend(dict(c, model=active[c["model"]-1]) for c in rows)
        sizes.append(dict(fold=k, arms=[len(p["arms"]) for p in panels], tests=len(target["commands"]),
                          roles=len(record["rules"]), claims=len(rows)))
    return current, sizes


def held_scores(original, held, replies):
    baseline = {target_key(c) for c in original}
    present = {target_key(c) for c in held}
    common = [c for c in held if target_key(c) in baseline]
    return dict(intersect=len(present & baseline), not_issued=len(baseline-present), additional=len(present-baseline),
                shared=grouped(common, replies), total=grouped(held, replies))


def review(readers, derived, constructions, refine, frozen, holdout=None):
    """Authenticate the complete freeze and original SDK evidence separately."""
    import json
    from scripts.v21_capture_identity import action_category_identity, file_digest
    from scripts.v22_reader_isolation import load, review as original

    def identity():
        return {p: file_digest(refine/(p+".json")) for p in ("panels", "binding", "manifest", "plan")} | {
            "frozen": file_digest(frozen), "holdout": None if holdout is None else file_digest(holdout)}

    seal = identity()
    issued = json.loads(frozen.read_bytes())
    require(issued["backend"] == load(refine, "manifest")["backend"] == action_category_identity(),
            "different native category build")
    require(issued["training"] == seal["panels"] and issued["application"] == seal["binding"],
            "changed projection inputs")
    training, request = load(refine, "panels"), load(refine, "binding")
    claims = audit(training, issued, request)
    overlap = evidence_overlap(training, request, issued)
    if holdout is not None:
        held, sizes = audit_holdout(training, request, issued, json.loads(holdout.read_bytes()))
    # No revised class can be created below this point. The separate SDK
    # pass authenticates every command, binding and returned terminal image.
    replies = {}
    old = original(readers, derived, constructions, refine, replies=replies)
    require(seal == identity(), "changed artifacts during evaluation")
    summary = grouped(claims, replies)
    for model, previous in zip(summary["calls"], old["refine"]["counted"], strict=True):
        require(model["all"]["before"] == previous["supported"] and
                model["all"]["total"] == previous["compared"]+previous["ambiguous"]+previous["unknown"],
                "changed original role denominator")
    cross = None if holdout is None else dict(folds=sizes, **held_scores(claims, held, replies))
    return dict(mode="retrospective", ordinary_credit=False, authority=False, commit=old["commit"], seal=seal,
                backend=issued["backend"]["versions"], protocol=issued["backend"]["protocol"],
                events=[len(p["arms"]) for p in training], commands=len(replies),
                train=old["derived_inputs"], predecessor=old["admissions"], tests=old["refine"]["timing"],
                rules=digest(issued["rules"]), projection=digest(issued["claims"]),
                domains=dict(Counter(r["proof"]["status"] for r in issued["rules"])),
                overlap=overlap, holdout=cross, summary=summary, deletion=ablate(issued, request, replies))


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    for stage in ("readers", "derived", "constructions", "refine", "frozen", "output"):
        parser.add_argument("--"+stage, type=Path, required=True)
    parser.add_argument("--holdout", type=Path)
    options = vars(parser.parse_args())
    output = options.pop("output")
    result = review(**options)
    with output.open("x") as stream:
        json.dump(result, stream, sort_keys=True, ensure_ascii=False, indent=2)
    print(json.dumps(dict(mode=result["mode"], distinct=result["summary"]["distinct"],
                          combined=result["summary"]["combined"], deletion=result["deletion"]["counts"])))
