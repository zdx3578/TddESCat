"""Fixed-target deletion tests and links between actual uses of a bound object."""
from collections import Counter, defaultdict

from scripts.v22_operational import check_program, digest, members, projection, require


def compare(inputs, answers, atoms, key):
    # Work at a fixed target. A mixed class cannot prove that an additional
    # condition is necessary. Keep unknowns separate from every observed hold.
    seen = {}
    unknown = 0
    first = None
    for row, out, atom in zip(inputs, answers, atoms, strict=True):
        if out is None:
            unknown += 1
            continue
        value = key(row)
        old, witness = seen.setdefault(value, (out, atom))
        if out != old and first is None:
            first = dict(left=witness, right=atom, left_answer=old, right_answer=out)
    return dict(comparable=len(inputs)-unknown, unknown=unknown, classes=len(seen),
                status="separated" if first else ("unresolved" if unknown else "equivalent_here"), witness=first)


def deletion_evidence(p, history):
    """Keep all output addresses fixed, including sites with a dropped pre-value test."""
    by_event = {r["event"]: r for r in history}
    shape, locations, rows, inputs, answers, _, _, _ = check_program(
        p, history, members(history, 2 if "membership" in p else 1), by_event)
    atoms, axes = p["atoms"], p["axes"]
    def cuts(key):
        return {name: compare(inputs, answers, atoms,
                              lambda f: projection(f, [k for k in key if k != name])) for name in key}

    readings = cuts(axes)
    families = {}
    if None in answers:
        from scripts.v22_operational import role_scope_cuts
        family = p["alternatives"] if "axis_agreement" in p else [axes]
        families["scope_deletions"] = (p["scope_deletions"] if "scope_deletions" in p else
                                       role_scope_cuts(shape, rows, inputs, answers, family))
    if "axis_agreement" in p:
        families["axis_deletions"] = [dict(axes=key, readings=cuts(key)) for key in p["alternatives"]]
    if any(f["command"] == 6 for f in inputs):
        for f, (r, (u, v)) in zip(inputs, rows, strict=True):
            a, x, y = r["command"]
            f["x"], f["y"] = (x-u, y-v) if a == 6 else (None, None)
        # Restrict clicks using raw relative coordinates. Neither radius nor
        # directions can survive the removal of an input coordinate unchanged.
        base = [k for k in axes if k not in ("radius", "offsets", "generated")]
        for name, kept in (("x", "y"), ("y", "x")):
            readings["click_"+name] = compare(inputs, answers, atoms, lambda f: projection(f, [*base, kept]))
    witnesses = {}
    invalid = 0
    for r in history:
        prior = r["prior"]
        for u, v in locations:
            mismatch = None
            for j, (dx, dy, expected) in enumerate(shape):
                x, y = dx+u, dy+v
                if not (0 <= x < prior.shape[1] and 0 <= y < prior.shape[0]):
                    invalid += 1
                    break
                actual = int(prior[y, x])
                if actual != expected:
                    if mismatch is not None:
                        break
                    mismatch = j, x, y, expected, actual
            else:
                if mismatch is not None:
                    j, x, y, expected, actual = mismatch
                    if j not in witnesses:
                        witnesses[j] = dict(atom=[r["event"], [u, v]], site=[x,y], expected=expected,
                                            actual=actual, after=int(r["after"][y, x]))
    return dict(readings=readings, goal_size=len(shape), goal_offsets=digest(p["pattern"]),
                binding_witnesses=[dict(member=k+1, **v) for k, v in sorted(witnesses.items())],
                indistinguishable_bindings=len(shape)-len(witnesses), invalid_positions=invalid,
                # Even a distinguishing preimage does not license causal credit.
                causal_authority=False, **families)


def scope_guards(use, proof):
    """A necessary domain restriction alone does not prove functional separation."""
    if "scope_deletions" not in proof:
        return []
    cuts = proof["scope_deletions"]
    family = sufficient_readings(use)
    bound = len(use["source_atoms"])
    require(len(cuts) == len(family), "Missing scope family")
    guards = []
    for j, (axes, tests) in enumerate(zip(family, cuts, strict=True)):
        readings = proof["readings"] if j == 0 else proof["axis_deletions"][j]["readings"]
        for name, (a, b, x, y, z) in zip(axes, tests, strict=True):
            item = readings[name]
            require(all(type(q) is int and 0 <= q <= bound for q in (a, b, x, y, z))
                    and ((not a and not b) or 0 < a < b)
                    and ((not x and not y and not z) or (min(x, y, z) > 0 and len({x, y, z}) == 3))
                    and (a or x) and bool(a) == (item["status"] == "separated") == bool(item["witness"]),
                    "Invalid deletion evidence")
            if not a:
                require(item["status"] == "unresolved" and item["unknown"] >= 2, "Unproved scope guard")
                guards.append(dict(axes=axes, name=name, rows=[x, y, z]))
    return guards


def sites(pattern, origin):
    return {(origin[0]+dx, origin[1]+dy, c) for dx, dy, c in pattern}


def link_uses(waiting, report, step, event, segment, issued):
    """An event may belong to many other programs. Require the same bound preimage."""
    if not waiting or not report.get("programs"):
        return
    offered = defaultdict(list)
    for r in report["offers"]:
        offered[r["program"]].append(r)
    consumed = set()
    for i, p in enumerate(report["programs"], 1):
        for ref, origin in p["atoms"]:
            if ref not in waiting:
                continue
            current = sites(p["pattern"], origin)
            for earlier in waiting[ref]:
                if earlier["next_consumption"]:
                    continue
                target = {tuple(t[:3]) for t in earlier["goals"]}
                if target != current:
                    overlap = len(current & target)
                    if overlap:
                        earlier.setdefault("related_revision", dict(event=event, step=step, overlap=overlap,
                                           previous_size=len(target), new_size=len(current), program=p["version"]))
                    continue
                proposals = offered[i]
                require(proposals, "uncited service in the program register")
                earlier["next_consumption"] = dict(step=step, event=event, program=p["version"],
                                                   binding=origin, changed_program=p["version"] != earlier["program"],
                                                   new_segment=segment != earlier["segment"],
                                                   proposals=len(proposals), ready=sum(r["admitted"] for r in proposals),
                                                   served=sum(r["supplier"] in issued for r in proposals),
                                                   shifted=any(r["origin"] != origin for r in proposals))
            if all(u["next_consumption"] is not None for u in waiting[ref]):
                consumed.add(ref)
    for ref in consumed:
        del waiting[ref]


def sufficient_readings(use, field="readings"):
    primary = use[field]
    if "axis_agreement" not in use:
        return [primary]
    family = use.get("alternatives")
    require(type(use["axis_agreement"]) is int and use["axis_agreement"] == 1
            and isinstance(family, list) and len(family) > 1 and family[0] == primary
            and all(isinstance(key, list) and key and all(isinstance(k, str) for k in key)
                    and len(set(key)) == len(key) for key in family)
            and len(set(map(tuple, family))) == len(family), "invalid sufficient reading family")
    return family


def classify_law(use, previous):
    from scripts.v22_operational import features
    # Output values are part of the learned claim. The actual reply is not.
    family = sufficient_readings(use)
    generated = any("generated" in key for key in family)
    codes = use.get("reader_codes")
    if "reader_codes" in use:
        require(isinstance(codes, list) and codes and "reader_code" not in use
                and len({digest(row) for row in codes}) == len(codes), "invalid reader family")
    require(generated == ("reader_code" in use or "reader_codes" in use), "missing or extraneous reader code")
    reader = {"policies": [{"code": use["reader_code"]}]} if "reader_code" in use else None
    f = features(use["members"], tuple(use["origin"]), use["action"], previous, reader)
    if codes:
        require(use["action"][0] == 6, "non-pointer reader family")
        from scripts.v22_reader_check import policy_word
        point = tuple(x-u for x, u in zip(use["action"][1:], use["origin"], strict=True))
        f["generated"] = tuple(policy_word(code, use["members"], point) for code in codes)
    key = projection(f, use["readings"])
    u, v = use["origin"]
    outcome = sorted((x-u, y-v, c, value) for x, y, c, value in use["goals"])
    require({(x, y, c) for x, y, c, _ in outcome} == set(map(tuple, use["members"])),
            "contract changed its fixed target")
    identity = [use["members"], use["readings"], key, outcome]
    if len(family) > 1:
        # The first projection addresses a table. A later dispatch can
        # only inherit the law if every other required address also matches.
        identity.append(["axis_agreement", use["axis_agreement"],
                         [[axes, projection(f, axes)] for axes in family[1:]]])
    if generated:
        identity.append(codes or use["reader_code"])
    return digest(identity)


def history_report(uses):
    """Conditional descriptive rates. Neither cross-game training nor intervention credit."""
    laws = {}
    rows = []
    seen = {}
    paid = set()
    for r in uses:
        payment = r["event"], r["supplier"]
        require(payment not in paid, "duplicate supplier payment")
        paid.add(payment)
        identity = r["event"], r["law"], tuple(r["origin"])
        frozen = r["step"], r["level"], r["segment"], tuple(r["action"]), r["hit"]
        # Count the observed result once but bind every alias to its own
        # purchase, deletion proof and later consumption, regardless of order.
        require(seen.setdefault(identity, frozen) == frozen, "inconsistent law observation")
    reissued = set()
    completed = set()
    for r in uses:
        identity = r["event"], r["law"], tuple(r["origin"])
        group = laws.setdefault(r["law"], dict(initial=r["event"], segments=set(), positions=set(),
                                                levels=set(), counts=defaultdict(Counter), strata={}))
        buckets = ["all", "first" if not group["segments"] else "later"]
        for dim, name, value in (("segments", "segment", r["segment"]),
                                 ("levels", "level", r["level"]),
                                 ("positions", "position", tuple(r["origin"]))):
            if group[dim]:
                buckets.append(("seen_" if value in group[dim] else "new_")+name)
            group[dim].add(value)
        if identity not in group["strata"]:
            for bucket in buckets:
                group["counts"][bucket].update(opportunities=1, hit=int(r["hit"] is True),
                                               missed=int(r["hit"] is False), unknown=int(r["hit"] is None))
            group["strata"][identity] = buckets[1:]
        status, *strata = group["strata"][identity]
        consumed = r["next_consumption"]
        complete = bool(r["primary"] and r["changed"] and r["hit"] and consumed and consumed["ready"])
        replayed = bool(consumed and consumed["served"])
        if complete:
            completed.add(identity)
        if replayed:
            reissued.add(identity)
        rows.append(dict(event=r["event"], law=r["law"], step=r["step"], supplier=r["supplier"],
                         origin=r["origin"], action=r["action"], primary=r["primary"],
                         status=status, strata=strata, paired=r["pairs"],
                         changed=r["changed"], hit=r["hit"], consumption=consumed,
                         complete=complete, reissued=replayed))
        if r.get("scope_guards"):
            rows[-1]["scope_guards"] = r["scope_guards"]
    return dict(suppliers=len(uses), unique=len(seen), chains=rows,
                complete=len(completed), reissued=len(reissued),
                laws={key: dict(initial=g["initial"], counts=dict(g["counts"]),
                                levels=sorted(g["levels"]), positions=sorted(g["positions"]),
                                segments=sorted(g["segments"])) for key, g in laws.items()})


def refusal_rows(attempts, paid, command, decision):
    result = []
    for i, trial in enumerate(attempts):
        for failure in trial["failures"]:
            require(failure["supplier"] not in paid, "withdrawn supplier received credit")
            result.append(dict(order=i+1, attempted=trial["decision"]["action"], issued=command,
                               issued_supplier=sorted(paid), decision=decision, **failure))
    return result


def pair_chains(history, trials, schedule):
    """Match entire endpoints to the actual early ablation. Keep controls separate."""
    arms, pairs = {}, {}
    for n, (task, receipt) in enumerate(zip(schedule, trials["arms"], strict=True)):
        require(receipt["index"] == n and task["game"] == trials["game"], "crossed physical experiment")
        for plan in task["tasks"]:
            key = plan["id"]
            require(key not in arms, "arm assigned more than once")
            arms[key] = (plan, receipt)
    for case in trials["cases"]:
        key = case["plan"]["id"]
        require(key not in pairs and key in arms and case["plan"] == arms[key][0]
                and case["game"] == trials["game"] and case["step"] == case["plan"]["step"],
                "unbound experimental result")
        pairs[key] = case
    require(pairs.keys() == arms.keys(), "missing branch outcome")
    excluded = {p["id"]: p for p in trials["excluded"]}
    linked = []
    for chain in history["chains"]:
        outcomes = []
        for key in chain["paired"]:
            plan = excluded.get(key) or pairs[key]["plan"]
            require(plan["step"] == chain["step"] and chain["supplier"] in plan["suppliers"],
                    "intervention changed object or transaction")
            if "early" not in plan["reasons"]:
                continue
            if key in excluded:
                outcomes.append(dict(id=key, verdict="excluded", reproduced=False))
            else:
                outcomes.append(dict(id=key, verdict=pairs[key]["verdict"], arm=arms[key][1]["index"],
                                     reproduced=arms[key][1]["selected_reproduced"]))
        require(len(outcomes) <= 1, "multiple counterfactuals for the same early ablation")
        paired = bool(outcomes and outcomes[0]["reproduced"] and outcomes[0]["verdict"] == "selected_only")
        linked.append(dict(**chain, early=outcomes, discriminated=paired,
                           connected=chain["complete"] and paired and not chain.get("scope_guards")))
    return dict(game=trials["game"], chains=linked, verified=sum(r["connected"] for r in linked),
                different_position=sum(r["connected"] and r["consumption"]["shifted"] for r in linked),
                reissued=sum(r["connected"] and r["reissued"] for r in linked), causal_authority=False)


def law_stability(records):
    """Report repeated observations, without assuming training across games."""
    laws = defaultdict(dict)
    games = set()
    for game, report in records:
        require(game and game not in games, "repeated stability input")
        games.add(game)
        total = 0
        for key, row in report["laws"].items():
            counts = row["counts"]["all"]
            values = [counts[k] for k in ("hit", "missed", "unknown")]
            require(all(type(v) is int and v >= 0 for v in values) and
                    sum(values) == counts["opportunities"] > 0, "invalid law observation count")
            laws[key][game] = dict(counts)
            total += counts["opportunities"]
        require(total == report["unique"], "detached stability totals")
    repeated = {}
    for key, by_game in sorted(laws.items()):
        if len(by_game) < 2:
            continue
        totals = Counter()
        for counts in by_game.values():
            totals.update(counts)
        repeated[key] = dict(games=len(by_game), by_game=by_game, counts=totals)
    return dict(games=len(games), laws=len(laws), shared=len(repeated), repeated=repeated,
                opportunities=sum(row["counts"]["opportunities"] for row in repeated.values()),
                transfer_credit=False, causal_authority=False)
