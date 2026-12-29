"""Rescind raw interventions before learning each held role, then replay the original use."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v21_capture_identity import action_category_identity, file_digest
from scripts.v22_operational import digest, require
from scripts.v22_partial_roles import compile_roles, partitions, issued
from scripts.v22_reader_branches import observed_roles
from scripts.v22_reader_isolation import load, review
from scripts.v22_transfer_scope import predict, target_key, learn, ablate


def removed(panels, tables, events):
    """Withdraw actual occurrences, including any reused in other role proofs."""
    active = []
    matched = set()
    for panel, table in zip(panels, tables, strict=True):
        kept = []
        for arm, event in zip(panel["arms"], table[1], strict=True):
            if event in events:
                matched.add(event)
            else:
                kept.append(arm)
        if kept:
            active.append(dict(frame=panel["frame"], arms=kept))
    require(matched and matched == set(events), "unpaid or missing withdrawal")
    return active


def anchors(section, tables):
    sources = set()
    commands = [{tuple(a): e for a, e in zip(t[2], t[1], strict=True)} for t in tables]
    for i, q in section["active"]:
        action, x, y = section["keys"][i-1]
        panel, u, v = section["origins"][q-1]
        sources.add(commands[panel-1][action, u+x, v+y])
    require(sources, "unpaid activated component")
    return sources


def qualify(selected, sources, replacements, withdrawals):
    values = set()
    surviving = set()
    for claim, rules in replacements:
        require(target_key(selected) == target_key(claim), "different revised request")
        proof = rules[claim["rule"]]
        witnesses = {proof["events"][i-1] for i in claim["support"]}
        require(witnesses.isdisjoint(withdrawals) and (witnesses or claim["after"] is None), "withdrawn proof")
        surviving.update(witnesses.intersection(sources))
        values.add(None if claim["after"] is None else tuple(claim["after"]))
    status = ("lost" if not values else "unresolved" if len(values) != 1 or None in values
              else "accepted" if surviving else "missing_support")
    answer = list(next(iter(values))) if status == "accepted" else None
    return dict(status=status, covered=sorted(surviving), after=answer)


def reconstruct(training, tables, query, selected, sources, withdrawals):
    rest = removed(training, tables, withdrawals)
    structure, rules = compile_roles(rest) if rest else ([], [])
    require(not any(set(m["events"]) & withdrawals for m in structure), "revoked event survived")
    claims = predict(structure, rules, query)
    key = target_key(selected)
    remaining = {target_key(c): c for c in claims}
    require(len(remaining) == len(claims), "duplicate revised domain")
    revised = remaining.get(key)
    if revised is None:
        result = "lost"
    elif revised["after"] is None:
        result = "unbound"
    elif revised["after"] == selected["after"]:
        result = "substitute"
    else:
        result = "different"
    ordinary, old = learn(rest) if rest else ([], [])
    require(not any(set(m["events"]) & withdrawals for m in ordinary), "previous control retained a withdrawn event")
    prior = predict(ordinary, old, query)
    combined = issued(prior + claims)
    replacements = []
    for rows, active in ((claims, rules), (prior, old)):
        lookup = {r["id"]: r["proof"] for r in active}
        replacements.extend((c, lookup) for c in rows if target_key(c) == key)
    qualified = qualify(selected, sources, replacements, withdrawals)
    return dict(result=result, events=sorted(withdrawals), training=digest(rest), claims=len(claims), qualified=qualified,
                baseline=issued(prior).get(key), combined=combined.get(key),
                rule=None if revised is None else revised["rule"], after=None if revised is None else revised["after"])


def challenge(training, query, current, prior):
    require(digest(training) == current["training"] == prior["training"] and
            query["commands"] == current["commands"] == prior["commands"], "different pre-action sample")
    baseline = issued(prior["claims"])
    rules = {r["id"]: r for r in current["rules"]}
    # The lexicographically first new conditional use, independent of correctness.
    candidates = [c for c in current["claims"] if target_key(c) not in baseline and
                  c["after"] is not None and rules[c["rule"]]["proof"]["status"] == "narrowed"]
    if not candidates:
        return None
    selected = min(candidates, key=target_key)
    rule = rules[selected["rule"]]
    condition = rule["proof"]
    ordered = [condition["events"][i-1] for i in selected["support"]]
    shape = [s[:2] for s in rule["shape"]]
    section, = [s for s in current["sections"] if s["geometry"] == shape and rule["key"] in s["keys"]]
    tables = [observed_roles(p) for p in training]
    experiments = dict(single={ordered[0]}, support=set(ordered), condition=set(condition["events"]),
                       activated=anchors(section, tables))
    trials = {k: reconstruct(training, tables, query, selected, set(ordered), events) for k, events in experiments.items()}
    return dict(claim=selected, trials=trials)

def audit(panels, request, partial, ordinary, images):
    """Each intervention starts from the original observations with the whole test command held out."""
    reports = []
    total = Counter()
    for group in partial["answers"]:
        hashed = group["hashed"]
        base = partial["control"] if hashed else ordinary["answers"]
        folds = []
        for fold, planned, control in zip(partitions(panels, request, 5, hashed), group["plans"], base, strict=True):
            k, active, training, query = fold
            require(k == planned["k"] == control["k"] and active == planned["active"] == control["active"],
                    "changed fold order")
            case = challenge(training, query, planned, control)
            if case is not None:
                claim = case["claim"]
                command, members = target_key(claim)
                response = images[command]
                case["actual"] = None if response is None else [response[y][x] for x, y in members]
                total["issued"] += 1
                for cause, row in case["trials"].items():
                    total[cause+"_"+row["result"]] += 1
                    total["authorization_"+row["qualified"]["status"]] += 1
                    for field, predicted in (("after", row["after"]), ("combined", row["combined"]),
                                             ("qualified", row["qualified"]["after"])):
                        actual = case["actual"]
                        status = ("unknown" if actual is None else "withdrawn" if predicted is None
                                  else "supported" if actual == predicted else "refuted")
                        total[field+"_"+status] += 1
            else:
                total["no_new_conditional_use"] += 1
            removals = ablate(planned, query, images)
            folds.append(dict(k=k, conditional=case, ports=removals["counts"]))
        reports.append(dict(hashed=hashed, folds=folds))
    return dict(trials=reports, counts=dict(total))


def native_check(results):
    groups = []
    for group in results["trials"]:
        folds = []
        for f in group["folds"]:
            case = f["conditional"]
            sample = None
            if case is not None:
                claim = case["claim"]
                checks = {kind: dict(events=r["events"], training=r["training"], result=r["qualified"])
                          for kind, r in case["trials"].items()}
                sample = dict(command=claim["command"], members=claim["members"], checks=checks)
            folds.append(dict(k=f["k"], removed=sample))
        groups.append(dict(hashed=group["hashed"], folds=folds))
    return groups


def run(readers, derived, constructions, refine, native):
    def identity():
        return {k: file_digest(refine/(k+".json")) for k in (
            "panels", "binding", "scope-components", "scope-holdout", "plan", "manifest", "status")}

    seal = identity()
    snapshot = file_digest(native)
    replay = json.loads(native.read_bytes())
    expected = [seal[k] for k in ("panels", "binding", "scope-components", "scope-holdout")]
    require(replay["seals"] == expected and replay["backend"] == action_category_identity(), "different replay input")
    images = {}
    inspected = review(readers, derived, constructions, refine, replies=images)
    scope = inspected["refine"]["scope"]
    require(scope["commitment"]["version"] == 2, "no signed component programs")
    panels, request = load(refine, "panels"), load(refine, "binding")
    trials = audit(panels, request, load(refine, "scope-components"), load(refine, "scope-holdout"), images)
    require(native_check(trials) == replay["groups"], "different renewed role authorization")
    require(seal == identity() and file_digest(native) == snapshot, "changed receipts during withdrawal")
    return dict(mode="post_settlement", authority=False, ordinary_credit=False,
                commit=inspected["commit"], source=seal, native=snapshot, original=digest(inspected), **trials)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("readers", "derived", "constructions", "refine", "native", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    options = vars(parser.parse_args())
    output = options.pop("output")
    data = run(**options)
    with output.open("x") as stream:
        json.dump(data, stream, ensure_ascii=False, sort_keys=True, indent=2)
    print(json.dumps(data["counts"], sort_keys=True))
