"""Reconstruct accessible preparations and experiments from earlier raw frames."""
from collections import Counter

import numpy as np

from scripts.v22_generated_outcomes import preparations
from scripts.v22_generated_reads import Prefix
from scripts.v22_generated_routes import (
    inverse_image, rebuild_guards, scope_of, use_key, verify_subgoal,
)
from scripts.v22_operational import action, digest, legal, require
from tests.bench.v22_conditional_proof import completion
from tests.bench.v22_purpose_review import assessment, assignment, protected


def joint_inputs(table, inputs):
    """A common occurrence must support all members and all satisfied guards."""
    refs = {(x, y): set() for x, y, v in inputs}
    values = {(x, y): v for x, y, v in inputs}
    require(refs and len(refs) == len(inputs), "ambiguous input")
    for effect in table.values():
        if effect["phase"]:
            continue
        for x, y in effect["members"]:
            for answer in effect["evidence"]:
                if answer["value"] == values.get((x, y)):
                    refs[x, y].update(answer["sources"])
    return sorted(set.intersection(*refs.values()))


def experiments(book, projections, removed):
    """A measured decision can improve only if a new reading can change its minimizer."""
    for command, table in projections.items():
        cmd = list(command)
        for e in table.values():
            key = use_key(cmd, e)
            if not e["rivals"] or e["phase"] or key in book.pending:
                continue
            scope = scope_of(dict(kind="experiment", command=cmd, plan=None, effect=e))
            if digest([scope, e["sources"], None]) in book.failed or scope in removed:
                continue
            evidence = e["evidence"]
            n = sum(len(a["sources"]) for a in evidence)
            max_support = max(len(a["sources"]) for a in evidence)
            if n != len(e["sources"]) or n == max_support:
                continue
            basis = next(len(a["sources"]) for a in evidence if a["value"] == e["value"])
            if all(a["value"] == e["value"] or len(a["sources"])+1 < basis for a in evidence):
                continue
            stats = book.stats.get(key, {})
            closed, used = stats.get("closed", 0), stats.get("used", 0)
            if (closed and not used) or stats.get("avoided", 0) < 0:
                continue
            gain = (n-max_support)*len(e["members"])/n
            actual = stats["avoided"]/used if used else 0
            expected = gain*(used/closed) if closed else gain
            rank = (-book.attempts[scope], actual, expected, len(evidence))
            yield dict(rank=rank, scope=scope, effect=e, command=cmd, plan=None)


def support(roles, events, reads):
    """Bind real commands only. Earlier samples of a different argument tuple do not suffice."""
    groups = {k: v["group"] for k, v in events.items() if k in reads and v["group"] in reads}
    sets = [sorted(ref for ref in refs if ref in groups and events[ref]["command"] == cmd) for cmd, refs in roles]
    refs = assignment(sets, groups)
    if not refs:
        return None
    return dict(witnesses=refs, groups=[groups[r] for r in refs], roles=sets,
                supports={ref: groups[ref] for row in sets for ref in row})


def cuts(qualification):
    """Retain all confirmed aliases, then remove an occurrence or a whole answer."""
    roles = qualification["roles"]
    groups = qualification["supports"]
    require(assignment(roles, groups) == qualification["witnesses"], "wrong confirmation classes")

    def after(excluded):
        return assignment(roles, {r: g for r, g in groups.items() if r not in excluded})

    single = {ref: after({ref}) for ref in sorted(groups)}
    shared = {group: after({ref for ref in groups if groups[ref] == group}) for group in sorted(set(groups.values()))}
    complete = [after(set(sources)) for sources in roles]
    require(not any(complete), "removed support still deciding")
    return dict(single=single, confirmation=shared, complete=complete)


def denials(binding, events):
    """Withdraw qualifications from the candidate only, preserving the original M2 data and clock."""
    by_events = {}

    def exclude(entries, role, label):
        by_events.setdefault(tuple(sorted(entries)), []).append([role, label])

    for source in sorted(binding["supports"]):
        exclude([source], "single", source)
    for group in sorted(set(binding["supports"].values())):
        exclude([r for r, prior in events.items() if prior["group"] == group], "group", group)
    for i, refs in enumerate(binding["roles"]):
        exclude(refs, "role", i)
    exclude(binding["supports"], "all", None)
    exclude([], "restore", None)
    for refs, targets in by_events.items():
        yield dict(exclude=list(refs), targets=targets)


def review(decision, prior, book, samples, events, alternate, *, conditional=False):
    issue = decision["generated_route"]
    candidate, claim = alternate["offer"], alternate["purpose"]
    current = issue["offer"]
    frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
    menu = prior["available_actions"]
    commands = [action(p["action"]) for p in decision["candidates"] if p["action"]["id"] in range(1, 7)]
    available = [c for c in commands if legal(c, frame, menu)]
    prefix = Prefix(samples, frame, list(available[0]))
    holds = current["plan"]["holds"]
    have, missing = assessment(current["effect"], frame)
    projections = {}
    original = dict(decision, generated_route=dict(issue, answered=issue.get("answered", [])))
    ordered = preparations(book, original, frame, menu, samples, projections, prefix)
    options, labs, reasons = [], [], Counter()
    pending = {}
    reads = set(issue["reads"])
    observed = {s.event: events[s.event] for s in samples}

    def consider(p):
        e, plan = p["effect"], p["plan"]
        if not assessment(e, frame)[1]:
            return "restore"
        table = projections[tuple(p["command"])]
        if (any([x, y] in e["members"] and v != e["value"] for x, y, v in holds)
                or not protected(table, holds)):
            return "preserve"
        provisional = not p["safety"][0]
        if provisional and (not conditional or p["safety"][1] or not p["safety"][2]):
            return "conditional"
        caller = plan["caller"]
        sites = [x+1+y*frame.shape[1] for x, y in e["members"]]
        _, witnesses, _ = rebuild_guards(frame, samples, caller, sites, e["prior"], e["value"])
        wanted = [[x, y, e["prior"]] for x, y in e["members"] if frame[y, x] != e["prior"]]
        if provisional:
            evidence = completion(p, frame, table, wanted, holds, samples, witnesses)
            if evidence is None:
                return "conditional"
            first = evidence["supports"]
        else:
            first = joint_inputs(table, wanted+plan["holds"])
        roles = [(p["command"], first), (caller, e["sources"])]
        roles.extend((caller, [w["counterexample"]]) for w in witnesses)
        match = support(roles, observed, reads)
        if provisional:
            if match:
                pending[p["scope"]] = match, evidence
            return "conditional"
        if not match:
            return "unconfirmed"
        options.append((p, match))
        return "advance"

    original_offer, = [p for p in ordered if p["scope"] == current["scope"]]
    reason = consider(original_offer)
    reasons[reason] += 1
    if reason != "advance":
        for p in ordered:
            if p is not original_offer:
                reasons[consider(p)] += 1
        if not options:
            for p in experiments(book, projections, {t["scope"] for t in issue.get("rested", [])}):
                cmd = p["command"]
                if not protected(projections[tuple(cmd)], holds):
                    continue
                match = support([(cmd, e["sources"]) for e in p["effect"]["evidence"]], observed, reads)
                if match:
                    labs.append((p, match))
    kind = "advance" if options else "experiment" if labs else "abstain"
    q, basis = options[0] if options else max(labs, key=lambda t: t[0]["rank"], default=(None, None))
    conditional_rows = [p for p in ordered if p["scope"] in pending] if not options else []
    change = {}
    if conditional_rows:
        change = dict(previous=q["scope"] if q else None, previous_kind=kind)
        kind = "conditional"
        q = conditional_rows[0]
        basis, change["completion"] = pending[q["scope"]]
        change["missing_terminal"] = assessment(q["effect"], frame)[1]
    key = q["scope"] if q else None
    wanted = assessment(q["effect"], frame)[1] if options else 0
    expected = dict(reason=reason, selection=kind, present=have, missing=missing, prior=current["scope"],
                    removed=current["scope"] if key != current["scope"] else None,
                    options=len(options or conditional_rows or labs),
                    independent=basis["witnesses"] if basis else [], groups=basis["groups"] if basis else [],
                    admitted=wanted, replacement=key, control=False, protected=holds, **change)
    require(digest(expected) == digest(claim) and bool(candidate) == bool(q)
            and bool(alternate["row"]) == bool(candidate), "incorrect priority, witness, or restoration")
    if candidate:
        cmd = tuple(candidate["command"])
        require(candidate["scope"] == key and candidate["fresh"] == (key not in book.paid)
                and candidate["opened"] is None and candidate["proof"] not in book.failed,
                "ineligible consumer or altered priority")
        if options or conditional_rows:
            require(candidate["kind"] == "prepare" and candidate["trial"] is None, "wrong use of preparation")
            verify_subgoal(candidate["plan"], candidate["effect"], list(cmd), frame, samples, projections[cmd])
            inverse_image(candidate["plan"], candidate["effect"], frame, samples, set(available), projections, prefix)
        else:
            require(candidate["kind"] == "experiment" and candidate["plan"] is None
                    and candidate["effect"] == q["effect"], "not the selected reader")
            book.experiment(candidate)
    result = dict(reasons=dict(reasons), better=len(options), experiments=len(labs),
                  binding=basis, cuts=cuts(basis) if basis else None)
    if conditional:
        result["conditional"] = [dict(scope=p["scope"], command=p["command"], caller=p["plan"]["caller"],
                                      completion=pending[p["scope"]][1]) for p in conditional_rows]
    return result
