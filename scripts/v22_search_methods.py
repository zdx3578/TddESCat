"""从独立还原的原件穷举最小解，核对跨次反例、生成器签发、限制和实际收益。"""
from collections import Counter
from itertools import combinations

from scripts.v22_search_proofs import collision, project
from scripts.v22_operational import require, digest


def bases(clauses, width):
    """Enumerate inclusion-minimal transversals without using the runtime joint solver."""
    solutions = []
    for size in range(width+1):
        for subset in combinations(range(1, width+1), size):
            if (all(set(subset).intersection(c["fields"]) for c in clauses)
                    and not any(set(key).issubset(subset) for key in solutions)):
                solutions.append(list(subset))
    require(solutions, "inseparable verified witness")
    return sorted(solutions)


def compact(clauses, witnesses, raw, width, event):
    # Earliest equal witness wins. Recompute each distinction from both
    # actual words, including the case where only one word was empty.
    unique = {tuple(c["fields"]): c for c in clauses}
    for i, j in witnesses:
        fields = tuple(k for k in range(1, width+1) if project(raw[i-1], [k]) != project(raw[j-1], [k]))
        require(fields and i < j, "false generative dispute")
        unique.setdefault(fields, dict(event=event, fields=list(fields), witness=[i, j]))
    return [unique[k] for k in sorted(unique) if not any(set(h) < set(k) for h in unique)]


def reconstruct(memory, issue, root, result, plans, conflict, alternatives, blocks):
    old, raw, shared, _, _ = blocks
    width = root["role"]["arity"]
    event = root["origin"]["origin"]
    previous = issue["method"]
    tested = previous is not None
    allowed = issue["mode"] in ("full", "shadow", "no_opportunity")
    require(previous == (memory or {}).get("next") and (not tested or allowed and issue["plans"]
            and previous["source"] == issue["prefix"] and previous["source"] != event
            and (not previous["enabled"] or previous["confirmed"] in issue["reads"])),
            "unlicensed generator or missing independent receipt")
    witness = collision(old, shared, raw, previous["fields"]) if tested else []
    valid = not witness if tested else None
    gain = bool(valid and conflict and not any(p["valid"] for p in alternatives))
    applied = bool(gain and previous["enabled"] and issue["mode"] != "shadow")
    withdrawn = previous["id"] if witness else None
    revised = allowed and bool((result["trigger"] == "failure" and conflict) or withdrawn)
    prior = memory or {}
    clauses = prior.get("clauses", [])
    history = prior.get("history")
    revisions = prior.get("revisions", 0)+int(revised)
    if revised:
        history = digest([history, root["occurrence"], witness])
        fresh = [x for x in [conflict, witness] if x]
        fresh.extend(c["witness"] for c in result.get("proof", {}).get("conflicts", ()))
        clauses = compact(clauses, fresh, raw, width, event)
    computed = bases(clauses, width) if revisions >= 2 else []
    solved = bool(computed and (clauses != prior.get("clauses") or not prior.get("bases")))
    proposal = None
    if computed and plans:
        # This checker reconstructs all ties independently from the smallest
        # extensions of each verified plan, never from the producer's pool.
        pool = []
        for n in range(width+1):
            for fs in combinations(range(1, width+1), n):
                if (any(set(p["fields"]).issubset(fs) for p in plans)
                        and all(set(c["fields"]).intersection(fs) for c in clauses)):
                    pool.append(list(fs))
            if pool:
                break
        require(pool and not collision(old, shared, raw, pool[0]), "generated program lost a distinction")
        definition = digest([root["origin"]["problem"], issue["catalog"], issue["build"], computed])
        same = valid and previous["definition"] == definition
        confirmed = (previous["confirmed"] or (event if gain else None)) if same else None
        key = "search-method/"+digest([root["occurrence"], issue["seal"], definition, pool, history, confirmed])
        proposal = dict(id=key, definition=definition, source=event, fields=pool[0], pool=pool,
                        history=history, confirmed=confirmed, enabled=confirmed is not None)
    return dict(revisions=revisions, history=history, clauses=clauses, bases=computed, solved=solved,
                revised=revised, tested=tested, valid=valid, witness=witness, gain=gain, applied=applied,
                withdrawn=withdrawn, next=proposal)


def counters(prior, observed):
    upcoming = observed["next"]
    new = upcoming and upcoming["definition"] != (prior or {}).get("definition")
    return Counter(method_revisions=int(observed["revised"]), method_joint=int(observed["solved"]),
                   method_created=int(bool(new)), method_issued=int(observed["tested"]),
                   method_eligible=int(bool(prior and prior["enabled"])), method_valid=int(bool(observed["valid"])),
                   method_conditional_gain=int(observed["gain"]), method_applied=int(observed["applied"]),
                   method_authorized=int(bool(upcoming and upcoming["confirmed"] == upcoming["source"])),
                   method_restricted=int(bool(observed["withdrawn"])),
                   method_coordinates=len(prior["fields"]) if prior else 0)
