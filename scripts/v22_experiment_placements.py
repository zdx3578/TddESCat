"""Independently reconstruct relative inputs before reading the outcome."""
from collections import defaultdict
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
from scripts.v22_generated_reads import Prefix
from scripts.v22_operational import digest, require
from scripts import v22_experiment_scope as scoped, v22_placement_images as images
from scripts.v22_step_readings import endpoint


def permission(history, pool, prefix, problem, fit, sources, solution, program, left=None):
    old = None if pool.mode == "no_retention" else history.get(problem)
    path, ancestor, execution = "trial", None, None
    proof = program.get("condition")
    ctx = fit.get("context")
    revision = None
    if proof and ctx["state"] == "repaired" and pool.mode != "no_retention":
        base = digest([sources[0], pool.command, fit["prior"], fit["value"], fit["offset"]])
        older = history.get(base)
        if older and not older["authorized"] and sources.index(older["event"]) in ctx["misses"]:
            revision = {k: older[k] for k in ("problem", "binding", "event", "retired")}
    if old:
        i = sources.index(old["event"])
        require(i-1 in solution["exact"] and old["support"] == digest(sources[:i]) and old["problem"] == problem,
                "detached relative use")
        path = "reproof"
        if old["authorized"]:
            require(pool.groups[old["event"]] == old["group"] and old["offset"] == fit["offset"]
                    and old["value"] == fit["value"], "changed relative action")
            domain = old["body"]
            label = domain["values"][domain["domain"].index([1])]
            successor = ctx and ctx["state"] == "successor"
            contact = ctx and ctx["state"] == "contact"
            if contact:
                inputs = images.contact.invoke(prefix, solution, fit, old, program,
                                               left if left is not None else [images.LIMIT], images.shift)
                if inputs is None:
                    return None
            elif ctx and ctx["state"] == "reciprocal":
                inputs = images.reciprocal.invoke(prefix, solution, fit, old,
                                                  left if left is not None else [images.LIMIT], images.shift)
                if inputs is None:
                    return None
            elif successor:
                inputs = images.successor.invoke(prefix, fit, old, program, images.shift)
            else:
                inputs = [j for j in sorted(solution["active"]) if prefix.current[j-1] == old["value"] and
                          (k := images.shift(j, *old["offset"], prefix.width, len(prefix.current))) and
                          prefix.current[k-1] == fit["prior"]]
            require(inputs == program["sources"] and label == program["proof"]["value"] == old["value"]+1,
                    "unchanged placement obligation failed")
            key = [old["offset"], domain]
            if ctx:
                test = old["test"]
                key.append(test)
                require(bool(test) == bool(proof), "unearned condition")
                if test and not successor and not contact:
                    require(test["required"] == ctx["required"], "different placement condition")
                    query = [int(v in ctx["available"]) for v in test["required"]]
                    lookup = test["body"]
                    require(lookup["values"][lookup["domain"].index(query)] == proof["value"] == 1,
                            "unguarded placement")
            execution = dict(value=label-1, program=digest(key), reads=len(inputs))
            path, ancestor = "reuse", old["binding"]
    data = dict(path=path, previous=digest(old) if old else None, ancestor=ancestor, execution=execution)
    if ctx:
        data.update(use=path == "reuse" and not ctx["missing"] and "timing" not in ctx
                    and ctx.get("guard", True), revision=revision)
    return data


def placement_obligation(fit, final, unavailable, covered, answers):
    """Enumerate the signed domain before projecting onto the free roles."""
    a, b, targets = fit["prior"], fit["value"], fit["targets"]
    held = [k for k in targets if final.get(k, a) == b]
    if not held or len(held) == len(targets):
        return None
    return dict(targets=targets[:], protected=held,
                foreign=[k for k in targets if final.get(k, a) not in (a, b)],
                contested=[k for k in targets if k not in answers],
                omitted=[k for k in targets if k in unavailable or k in covered or k not in answers])


def endpoint_contrast(fit, parts, known, final, baseline, signed, changes, left, width):
    """Determine whether a new answer strictly extends the original positive image."""
    a, b = fit["prior"], fit["value"]
    rivals = set()
    if signed:
        left[0] -= sum(map(len, parts.values()))
        if left[0] < 0:
            return None
        rivals = {final.get(k, a) for sites in parts.values() for k in sites} - {b}
    unresolved = rivals.difference(known)
    state = "unsigned" if not signed else "same" if not rivals else "proved"
    reference, foreign = [], []
    if unresolved:
        if not baseline:
            left[0] -= len(final)
            if left[0] < 0:
                return None
            images = defaultdict(set)
            for x, y, old, value in changes:
                images[old, value].add(1+x+width*y)
            baseline.append(images)
        targets = fit["targets"]
        original = baseline[0].get((a, b), set())
        left[0] -= len(targets)+len(original)
        if left[0] < 0:
            return None
        reference = sorted(original)
        foreign = [k for k in targets if final.get(k, a) not in (a, b)]
        state = "extension" if original and original < set(targets) and not foreign else "challenge"
    return dict(state=state, inputs=sorted(rivals), known=list(known), unseen=sorted(unresolved),
                reference=reference, foreign=foreign)


def replacement_grant(issue, law):
    ctx, contest = law["context"], law["contrast"]
    return (issue["complete"] and not ctx["missing"] and "timing" not in ctx and ctx.get("guard", True)
            and set(contest["known"]) < set(contest["inputs"]))


def promote_replacement(order, row):
    s = order["placements"]
    return (row["path"] == "reuse" and s.get("version", 0) >= 10
            and order["mode"] not in ("no_opportunity", "shadow", "no_discovery", "no_retention")
            and replacement_grant(s, s["programs"][row["slot"]-1]))


def blocked(pool, prefix, plan, predictions, recursive):
    seen = set(plan["choice"]["sites"] if plan["choice"] else ())
    if pool.offer:
        seen.update(1+x+y*prefix.width for x, y in pool.offer["effect"]["members"])
    for other in (predictions, recursive):
        if other:
            for row in other["rows"]:
                seen.update(row["sites"])
    for s in pool.samples:
        if s.command[0] == pool.command[0]:
            seen.update(k for k in s.edits if prefix.current[k-1] == s.prior[k-1])
    return seen


def placement_trigger(fit):
    """Classify the pre-observation equation, independently of its later success."""
    ctx = fit["context"]
    state = ctx["state"]
    gaps = ("missing", "conflict", "ambiguous", "conditional_ambiguity")
    if state == "contact":
        # Only an extension of a live equation must leave previously
        # claimed ports in place. Its parent can be checked on the trace.
        extended = bool(ctx["covered"])
        if "contact" in fit:
            trace = fit["contact"]
            require(trace["state"] == "defined" and
                    (trace["parent"] == "defined" if extended else trace["parent"] in gaps),
                    "unbound equivalent contact parent")
        return "opportunity" if extended else "failure"
    if state in ("successor", "reciprocal"):
        require(ctx["parent"] in gaps, "ordered extension with no failed input")
        return "failure"
    if state == "repaired":
        require(ctx["misses"], "conditional repair with no counterexample")
        return "failure"
    require(state in ("consistent", "distinguish") and not ctx["misses"], "unknown placement input")
    return "opportunity"


def placement_permitted(mode, issue):
    if mode == "no_discovery":
        return False
    if issue.get("version", 0) < 8:
        return mode != "no_opportunity"
    return all(mode != "no_"+placement_trigger(law) for law in issue["programs"])


def discover(pool, history, frame, plan, predictions, recursive, forecast, *, version=1):
    from scripts.v22_generated_routes import frozen_effects
    if (pool is None or pool.mode == "no_discovery" or (version < 8 and pool.mode == "no_opportunity") or
            plan["status"] in ("withdrawn", "deadline") or
            not any(list(s.command) == pool.command and s.edits for s in pool.samples)):
        return None
    command = pool.command
    h = pool.samples
    prefix = Prefix(h, frame, None)
    origins = [pool.groups.get(s.event) for s in h]
    left = [images.LIMIT]

    def stop(state):
        result = dict(state=state, origins=origins, spent=images.LIMIT-max(left[0], 0),
                      obstacles=[], rows=[], programs=[], masks=[], mask_cost=0, complete=False)
        if version >= 2:
            result["consumer"] = None
        return result

    changes = endpoint(forecast, frame) if forecast else ()
    signed = bool(changes or forecast and forecast.get("expects_empty"))
    final = {1+x+prefix.width*y: a for x, y, _, a in changes}
    baseline = []
    require(version in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11), "unknown incidence version")
    flags = dict(contextual=version >= 2, repair=version >= 8 or pool.mode != "no_failure", ordered=version >= 3,
                 groups=origins, timing=version >= 5, contacts=version >= 6, indexed=version >= 7,
                 invert=version >= 9, endpoint=final if signed else None)
    solution = images.solve(prefix, command, range(len(h)), left, publish=version >= 4, **flags)
    if solution is None:
        return stop("incomplete")
    fits = solution["fits"]
    if not fits:
        return None
    diagram = scoped.basis(SimpleNamespace(samples=h, groups=pool.groups, domain=(prefix, None)))
    exact = solution["exact"]
    if (diagram and diagram["status"] != "reconstructed") or any(origins[i] is None for i in exact):
        return stop("unassigned")
    seen = blocked(pool, prefix, plan, predictions, recursive)
    role = {k: m for m, _ in prefix.groups() for k in m}
    table = {1+x+prefix.width*y: e["value"] for e in frozen_effects(h, frame, command, prefix=prefix).values()
             if e["phase"] == 0 for x, y in e["members"]}
    sources = [h[0].before]+[s.event for s in h]
    rows, programs, obstacles = [], [], []
    answers = images.alternatives(fits)
    for fit in fits:
        obstacles.append(dict(**{k: v for k, v in fit.items() if k != "targets"}, size=len(fit["targets"])))
        if fit["status"] != "defined":
            continue
        if version >= 8:
            trigger = placement_trigger(fit)
            masked = pool.mode == "no_"+trigger
            obstacles[-1].update(trigger=trigger, masked=masked)
            if masked:
                continue
        parts = defaultdict(list)
        covered = set((fit.get("context") or {}).get("covered", []))
        if version >= 11 and signed:
            obligation = placement_obligation(fit, final, seen, covered, answers)
            if obligation:
                obstacles[-1]["obligation"] = obligation
        for k in fit["targets"]:
            if k not in seen and k not in covered and k in answers:
                parts[role.get(k, [0])[0]].append(k)
        if not parts:
            continue
        prior, value, offset = fit["prior"], fit["value"], fit["offset"]
        problem = digest([sources[0], command, prior, value, offset])
        if version >= 6 and fit["context"]["state"] in ("contact", "reciprocal"):
            token = ["contact", fit["context"]["via"]] if fit["context"]["state"] == "contact" else ["reciprocal"]
            problem = digest([problem, *token])
            if not covered and signed and (pool.mode == "no_retention" or problem not in history):
                available = sorted(k for block in parts.values() for k in block)
                if all(final.get(k, prior) == value for k in available):
                    obstacles[-1]["deferred"] = dict(reason="same_endpoint", sites=available)
                    continue
        successor = version >= 3 and fit["context"]["state"] == "successor"
        left[0] -= 2*(len(h)-fit["context"]["hits"][0]) if successor else len(exact)*len(solution["active"])
        if "timing" in fit.get("context", {}):
            left[0] -= len(h)-fit["context"]["timing"]["hits"][0]
        if left[0] < 0:
            return stop("incomplete")
        program = images.program(prefix, solution, fit, left)
        if program is None:
            return stop("incomplete")
        if successor:
            problem = images.successor.identity(problem, fit["context"])
        elif program.get("condition") and fit["context"]["state"] != "contact":
            problem = digest([problem, fit["context"]["required"]])
        status = permission(history, pool, prefix, problem, fit, sources, solution, program, left)
        if status is None:
            return stop("incomplete")
        identity = dict(problem=problem, prior=prior, value=value, offset=offset)
        definition = dict(**identity, targets=fit["targets"], program=program)
        if version >= 2:
            definition["context"] = fit["context"]
        if version >= 10:
            known = history[problem]["rivals"] if status["path"] == "reuse" else []
            contest = endpoint_contrast(fit, parts, known, final, baseline, signed, changes, left, prefix.width)
            if contest is None:
                return stop("incomplete")
            definition["contrast"] = contest
            if contest["state"] == "challenge":
                status["use"] = False
        if "obligation" in obstacles[-1]:
            definition["domain"] = digest(obstacles[-1]["obligation"])
        seal = digest([sources[-1], command, origins, definition])
        programs.append(dict(**definition, digest=seal))
        if version >= 8:
            obstacles[-1]["slot"] = len(programs)
        for k, sites in sorted(parts.items()):
            j = sites[0]-1
            past = next((s for s in reversed(h) if s.command[0] == command[0] and s.prior[j] == prior), None)
            last = None if past is None else int(past.windows[-1][j])
            body = dict(**identity, sites=sites, role=role.get(k, []), slot=len(programs), **status,
                        cold=program["proof"]["value"]-1,
                        reference=[table.get(t, prior) for t in sites],
                        latest=[int(h[exact[-1]].windows[-1][t-1]) for t in sites], domain_last=last,
                        final=[final.get(t, prior) for t in sites] if signed else None)
            rows.append(dict(**body, binding=digest([seal, body])))
    result = dict(state="checked", origins=origins, spent=images.LIMIT-left[0], rows=rows,
                  programs=programs, obstacles=obstacles,
                  **images.remove_origins(prefix, command, origins, rows, focused=version >= 4,
                                          basis=solution.get("basis"), programs=programs, **flags))
    if version >= 2:
        result["consumer"] = images.conditions.forecast_edits(sources[-1], command, signed, rows)
    return result


def commitment(pool, history, frame, plan, predictions, recursive, forecast, signed, *, version=1):
    data = discover(pool, history, frame, plan, predictions, recursive, forecast, version=version)
    if data is None:
        require(signed is None, "unsolicited relative program")
        return None
    cost = (signed or {}).get("cost")
    require(isinstance(cost, dict) and set(cost) == {"allocated", "compile_ns", "elapsed_ns"}
            and all(type(n) is int and n >= 0 for n in cost.values()), "missing placement cost")
    issue = dict(version=version, control=False, cost=cost, **data)
    require(digest(issue) == digest(signed), "changed relative input or authority")
    return issue


def measure(order, event, boundary, prior, actual, groups):
    issue = order["placements"]
    require(placement_permitted(order["mode"], issue), "unauthorized placement in comparison arm")
    group = groups.get(event)
    origins = [groups.get(e) for e in order["reads"][1:]]
    require(origins == issue["origins"] and event not in order["reads"], "changed placement origins")
    comparable = boundary == "continuous"
    related = group is not None and any(groups.get(e) == group for e in order["reads"])
    separation = ("overlap" if related else "unknown" if group is None or not any(origins)
                  else "separate") if comparable else None
    payments = []
    equals, alternatives = [], []
    for p in issue["programs"]:
        if comparable:
            require(prior is not None and actual.shape == prior.shape, "different placement extent")
            targets = (np.flatnonzero((prior == p["prior"]) & (actual == p["value"])) + 1).tolist()
            ctx = p.get("context", {})
            same = targets == p["targets"]
            if ctx.get("state") == "reciprocal":
                forward = (np.flatnonzero((prior == p["value"]) & (actual == p["prior"])) + 1).tolist()
                same = same and forward == ctx["forward"]
            equals.append(same)
            alternatives.append(not targets if ctx.get("state") == "distinguish" or "timing" in ctx else None)
        else:
            equals.append(None)
            alternatives.append(None)
    for p in issue["rows"]:
        match = equals[p["slot"]-1]
        ys, errors = [], None
        if comparable:
            result = actual[np.array(p["sites"])-1]
            ys = result.tolist()
            methods = dict(predicted=p["value"], original=p["reference"], unchanged=p["prior"],
                           latest=p["latest"], domain_last=p["domain_last"], final=p["final"], cold=p["cold"])
            errors = {k: None if v is None else int(np.count_nonzero(v != result)) for k, v in methods.items()}
        status = ("withdrawn" if p["path"] == "withdrawn" else
                  "unknown" if separation != "separate" or order["mode"] == "shadow" else
                  "supported" if match else "refuted")
        payments.append(dict(binding=p["binding"], group=group, actual=ys, separation=separation, equal=match,
                             status=status, errors=errors))
        if issue["version"] >= 2:
            payments[-1]["alternative"] = alternatives[p["slot"]-1]
    return payments


def retain(history, order, paid, event):
    if order["mode"] in ("shadow", "no_retention", "no_discovery"):
        return
    seen = set()
    for p, r in zip(order["placements"]["rows"], paid, strict=True):
        if p["slot"] in seen or r["status"] == "withdrawn":
            continue
        seen.add(p["slot"])
        old = history.get(p["problem"])
        require((digest(old) if old else None) == p["previous"], "expired placement")
        invalid = r["equal"] is False
        if r["status"] == "supported":
            if p["path"] == "reuse" and not promote_replacement(order, p):
                continue
        elif r["status"] != "refuted" and not (invalid and old and old["authorized"]):
            continue
        body = order["placements"]["programs"][p["slot"]-1]["program"]["proof"]["body"]
        history[p["problem"]] = dict(event=event, problem=p["problem"], binding=p["binding"], offset=list(p["offset"]),
                                     value=p["value"], group=r["group"], body=deepcopy(body), authorized=not invalid,
                                     retired=(old or p)["binding"] if invalid else None, support=digest(order["reads"]))
        if order["placements"]["version"] >= 2:
            law = order["placements"]["programs"][p["slot"]-1]
            condition = law["program"]["condition"]
            ctx = law["context"]
            if ctx["state"] == "contact":
                test = dict(via=ctx["via"], body=condition["body"])
            elif ctx["state"] == "successor":
                test = dict(period=ctx["period"], shape=ctx["shape"], body=condition["body"])
            else:
                test = dict(body=condition["body"], required=ctx["required"]) if condition else None
            history[p["problem"]]["test"] = deepcopy(test)
            if order["placements"]["version"] >= 10:
                proved = not invalid and replacement_grant(order["placements"], law)
                history[p["problem"]]["rivals"] = law["contrast"]["inputs"][:] if proved else []
