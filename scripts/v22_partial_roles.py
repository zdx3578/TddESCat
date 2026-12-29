"""Recover a partial domain from connected, actually paid command pairs.

Geometry proposes domains only. A typed response still requires measured
members at different origins, the full ordered output, a deletion proof
for each new input and a pre-action application within its support.
"""
from bisect import bisect_left
from collections import Counter, defaultdict

from scripts.v22_operational import digest, require
from scripts.v22_reader_branches import observed_roles
from scripts.v22_transfer_scope import ink, resolve, folds, target_key, predict, learn, apply


def partitions(panels, request, n, hashed):
    if not hashed:
        yield from folds(panels, request, n)
        return
    order = sorted({digest(a["command"]) for p in panels for a in p["arms"]})
    require(1 < n <= len(order), "too few complete commands")
    for k in range(n):
        withheld = set(order[k::n])
        training, active = [], []
        for i, p in enumerate(panels, 1):
            kept = [a for a in p["arms"] if digest(a["command"]) not in withheld]
            if kept:
                training.append(dict(frame=p["frame"], arms=kept))
                active.append(i)
        target = [c for c in request["commands"] if bisect_left(order, digest(c)) % n == k]
        require(not ({tuple(c) for c in target} & {tuple(a["command"]) for p in training for a in p["arms"]}),
                "withheld command present in training")
        yield k+1, active, training, dict(request, commands=target)


def geometry(shape):
    return tuple((x, y) for x, y, _ in shape)


def incidence(tables):
    # The observer enumerates measured columns independently of the
    # native search frontier. Adjacent addresses are not an observation.
    support, changed, origins = defaultdict(dict), defaultdict(set), defaultdict(set)
    for j, (_, _, commands, classes) in enumerate(tables, 1):
        require(len(set(map(tuple, commands))) == len(commands), "duplicate complete command")
        for shape, instances in classes.items():
            pattern = geometry(shape)
            for (u, v), column in instances.items():
                origin = j, u, v
                origins[pattern].add(origin)
                for (code, x, y), value in zip(commands, column, strict=True):
                    key = code, x-u, y-v
                    support[pattern].setdefault(key, set()).add(origin)
                    if value != shape[0][2]:
                        changed[pattern].add((key, origin))
    parts = []
    for pattern, table in sorted(support.items()):
        roots = sorted(origins[pattern])
        positions = {r: i for i, r in enumerate(roots, 1)}
        eligible = {k for k, sources in table.items() if len({(u, v) for _, u, v in sources}) >= 2}
        adjacent = defaultdict(set)
        for key in sorted(eligible):
            a, x, y = key
            for neighbor in ((a, x+1, y), (a, x, y+1)):
                if neighbor in eligible and table[key] & table[neighbor]:
                    adjacent[key].add(neighbor)
                    adjacent[neighbor].add(key)
        while eligible:
            todo = [min(eligible)]
            block = set(todo)
            while todo:
                more = adjacent[todo.pop()]-block
                block.update(more)
                todo.extend(more)
            eligible -= block
            active = [(key, positions[origin]) for key, origin in changed[pattern] if key in block]
            if not active or set.union(*(table[key] for key in block)) != origins[pattern]:
                continue
            keys = sorted(block)
            indices = {k: i for i, k in enumerate(keys, 1)}
            supports = [sorted(map(positions.get, table[k])) for k in keys]
            edges = sorted([indices[k], indices[n], positions[min(table[k] & table[n])]]
                           for k in block for n in adjacent[k] if k < n)
            parts.append(dict(geometry=list(map(list, pattern)), origins=list(map(list, roots)),
                              keys=list(map(list, keys)), supports=supports, edges=edges,
                              active=sorted([indices[k], i] for k, i in active)))
    return parts


def sections(panels):
    return incidence([observed_roles(p) for p in panels])


def replies(tables, panels, shape, key):
    code, dx, dy = key
    result = []
    for j, (panel, table) in enumerate(zip(panels, tables, strict=True)):
        for arm, event in zip(panel["arms"], table[1], strict=True):
            kind, x, y = arm["command"]
            u, v = x-dx, y-dy
            if kind == code and all(ink(panel["frame"], u+a, v+b) == value for a, b, value in shape):
                terminal = arm["frames"][-1]
                result.append((event, j, u, v, tuple(terminal[v+b][u+a] for a, b, _ in shape)))
    return result


def compile_roles(panels, *, report=None, application=None):
    require(panels and all(set(p) == {"frame", "arms"} and
            all(set(a) == {"command", "frames"} for a in p["arms"]) for p in panels), "unexpected training columns")
    tables = [observed_roles(p) for p in panels]
    events = [event for table in tables for event in table[1]]
    numbering = {event: i for i, event in enumerate(events, 1)}
    require(len(events) == len(numbering), "repeated training arm")
    parts = incidence(tables)
    if report is not None:
        pairs = events_with_change = 0
        for _, _, commands, classes in tables:
            for shape, instances in classes.items():
                pairs += len(instances)*len(commands)
                events_with_change += sum(value != shape[0][2] for column in instances.values() for value in column)
        report.update(pairs=pairs, seeds=events_with_change,
                      retained=sum(len(sources) for part in parts for sources in part["supports"]))
    candidates = defaultdict(list)
    for part in parts:
        candidates[tuple(map(tuple, part["geometry"]))].extend(part["keys"])
    frames = [p["frame"] for p in panels]
    rules, charts = [], []
    for shape in sorted({s for table in tables for s in table[3]}):
        origins = sorted({root for table in tables for root in table[3].get(shape, ())})
        readings = []
        for key in sorted(candidates[geometry(shape)]):
            demand = None
            if application is not None:
                kind, dx, dy = key
                frame = application["frame"]
                active = [(x-dx, y-dy) for code, x, y in application["commands"] if code == kind and
                          all(ink(frame, x-dx+u, y-dy+v) == value for u, v, value in shape)]
                if not active:
                    continue
                demand = frame, active
            examples = replies(tables, panels, shape, key)
            if len({(u, v) for _, _, u, v, _ in examples}) < 2:
                continue
            proof = resolve(shape, examples, frames, demand=demand)
            rules.append(dict(shape=list(map(list, shape)), key=key, proof=proof, id=digest([shape, key, proof])))
            readings.append(dict(key=key, answers=sorted({v for row in examples for v in row[4]}),
                                 support=[numbering[row[0]] for row in examples]))
        if readings:
            charts.append(dict(id=digest([shape, origins, readings, events]), shape=list(map(list, shape)),
                               origins=list(map(list, origins)), readings=readings))
    return [dict(before=digest([t[0] for t in tables]), events=events, charts=charts, sections=parts)], rules


def issued(claims):
    """Keep conflicting alternatives visible as unresolved, one key per command and ordered member list."""
    result = {}
    for c in claims:
        key = target_key(c)
        if result.setdefault(key, c["after"]) != c["after"]:
            result[key] = None
    return result


def combine(baseline, proposal):
    """Retain disjoint uses and abstain on conflicts, including ambiguous old programs."""
    outputs = issued(baseline+proposal)
    return [dict(command=list(cmd), members=list(map(list, members)), after=value)
            for (cmd, members), value in sorted(outputs.items())]


def measure(original, baseline, proposal, replies_by_command):
    reference, old, new = map(issued, (original, baseline, proposal))
    old_bound = {k for k in old if old[k] is not None}
    bound = {k for k in new if new[k] is not None}
    targets = set(reference)
    counts = Counter(reference=len(targets), baseline=len(old_bound), generated=len(new), bound=len(bound),
                     absent=len(targets-bound), not_generated=len(targets-new.keys()), withheld=len(new)-len(bound),
                     lost=len(old_bound-bound), additional=len(bound-targets), additional_supported=0, supported=0,
                     refuted=0, unknown=0, both=0, regressed=0, corrected=0, new_supported=0, new_refuted=0,
                     baseline_supported=0, baseline_refuted=0, baseline_unknown=0, commands=len({k[0] for k in bound}),
                     baseline_additional=len(old_bound-targets), lost_supported=0, lost_unknown=0)
    for key in old_bound | bound:
        command, members = key
        frame = replies_by_command[command]
        if frame is None:
            counts["unknown"] += key in bound
            counts["baseline_unknown"] += key in old_bound
            counts["lost_unknown"] += key not in bound
            continue
        answer = [frame[y][x] for x, y in members]
        prior, current = old.get(key) == answer, new.get(key) == answer
        counts["baseline_supported"] += prior
        counts["baseline_refuted"] += key in old_bound and not prior
        if key not in bound:
            counts["lost_supported"] += prior
            continue
        counts["supported" if current else "refuted"] += 1
        if key not in targets:
            counts["additional_supported"] += current
        elif key not in old_bound:
            counts["new_supported" if current else "new_refuted"] += 1
        if key in old_bound:
            counts["regressed"] += prior and not current
            counts["corrected"] += not prior and current
            counts["both"] += prior and current
    return dict(counts)


def gap(held, training, request, omitted):
    """Post-training diagnosis only. The reference keys never enter the learner."""
    tables = [observed_roles(p) for p in training]
    frames = [p["frame"] for p in training]
    diagnostics = Counter()
    require(omitted.isdisjoint(issued(held)), "unexpected baseline overlap")
    cache = {}
    for command, members in omitted:
        u, v = members[0]
        shape = tuple((x-u, y-v, request["frame"][y][x]) for x, y in members)
        key = command[0], command[1]-u, command[2]-v
        if (shape, key) not in cache:
            data = replies(tables, training, shape, key)
            strongest = max(len(t[3].get(shape, ())) for t in tables)
            paid = Counter(j for _, j, x, y, _ in data if (x, y) in tables[j][3].get(shape, ()))
            group = ("repeated_key" if max(paid.values(), default=0) >= 2 else
                     "repeated_shape" if strongest >= 2 else "single_shape" if strongest else "no_shape")
            origins = len({(x, y) for _, _, x, y, _ in data})
            cache[shape, key] = (resolve(shape, data, frames) if data else None, group, origins)
        proof, group, origins = cache[shape, key]
        if not proof:
            status = "unobserved"
        elif origins == 1:
            status = "single_origin"
        elif proof["status"] == "inseparable":
            status = "inseparable"
        else:
            result = apply(proof, request["frame"], (u, v))
            status = proof["status"] if result["status"] == "accepted" else result["status"]
        diagnostics[status, group] += 1
    return [dict(status=status, calibration=group, count=n) for (status, group), n in sorted(diagnostics.items())]


def verify(panels, request, partial):
    """Recompute both partitions before opening the old full-chart demand."""
    require(partial["n"] == 5 and len(partial["answers"]) == 2 and len(partial["control"]) == 5,
            "missing role comparison")
    projections = []
    for hashed, group in zip((False, True), partial["answers"], strict=True):
        require(group["hashed"] is hashed, "changed command grouping")
        issued_rows, baseline, sizes = [], [], []
        for fold, observed in zip(partitions(panels, request, 5, hashed), group["plans"], strict=True):
            k, active, training, target = fold
            work = {}
            models, rules = compile_roles(training, report=work)
            claims = predict(models, rules, target)
            by_id = {r["id"]: r["proof"] for r in rules}
            for claim in claims:
                proof = by_id[claim["rule"]]
                require(claim["members"][0] not in proof["origins"], "held role reuses a training address")
                if claim["after"] is not None:
                    require(claim["support"] and all(proof["outputs"][i-1] == claim["after"] for i in claim["support"]),
                            "unsupported held projection")
            expected = dict(k=k, active=active, training=digest(training), models=list(map(digest, models)),
                            rules=rules, sections=models[0]["sections"], commands=target["commands"], claims=claims)
            require(observed == expected, "changed partial incidence, support or role answer")
            issued_rows.extend(claims)
            # Each old chart is learned on exactly the same filtered panels.
            old_models, old_rules = learn(training)
            control = predict(old_models, old_rules, target)
            if hashed:
                source = dict(k=k, active=active, training=digest(training), models=list(map(digest, old_models)),
                              rules=old_rules, commands=target["commands"], claims=control)
                require(partial["control"][k-1] == source, "changed alternate control")
            baseline.extend(dict(c, model=active[c["model"]-1]) for c in control)
            sizes.append(dict(k=k, arms=[len(p["arms"]) for p in training], commands=len(target["commands"]),
                              sections=len(models[0]["sections"]), rules=len(rules), issued=len(claims),
                              baseline=len(control), edges=sum(len(p["edges"]) for p in models[0]["sections"]),
                              work=work, new_to_chart=sum(c["new"] for c in claims),
                              new_to_rule=len(claims), conditional=sum(r["proof"]["status"] == "narrowed" for r in rules)))
        require(len(issued(issued_rows)) == len(issued_rows), "duplicate role application")
        projections.append(dict(hashed=hashed, folds=sizes, prior=baseline, claims=issued_rows,
                                combined=combine(baseline, issued_rows)))
    return projections


def diagnose(panels, request, full, projections):
    """Compare omissions after the two partial programs have already been issued."""
    result = []
    for plan in projections:
        baseline = plan["prior"]
        missing = set(issued(full))-issued(baseline).keys()
        reasons = Counter()
        for _, _, training, target in partitions(panels, request, 5, plan["hashed"]):
            commands = set(map(tuple, target["commands"]))
            affected = {key for key in missing if key[0] in commands}
            if affected:
                for r in gap(baseline, training, request, affected):
                    reasons[r["status"], r["calibration"]] += r["count"]
        require(sum(reasons.values()) == len(missing), "incomplete missing-role diagnosis")
        result.append([dict(status=status, calibration=group, count=n) for (status, group), n in sorted(reasons.items())])
    return result


def compare(full, projections, diagnostics, images):
    return [dict(hashed=p["hashed"], folds=p["folds"], missing=missing, seal=digest(p),
                 counts=measure(full, p["prior"], p["claims"], images),
                 combined=measure(full, p["prior"], p["combined"], images))
            for p, missing in zip(projections, diagnostics, strict=True)]
