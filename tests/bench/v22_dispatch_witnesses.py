"""Witness alternatives for a frozen question at admission to the public round.

Withholding evidence from this request does not delete the historical action
or move a clock. A label is replaceable only by a complete, admitted witness
for the same role. Re-synthesizing an entirely different offer is out of scope.
"""
from collections import defaultdict

from scripts.v22_operational import digest, require


def leading(plan):
    """A missing, passive, indirect or retained question earns no control effect."""
    return bool(plan and plan["mode"] == "changed" and plan["served"] and not plan.get("companion")
                and plan["generated_arm"] == "selected" and plan["selected"] != plan["without"]
                and plan["without"] == plan["alternative"])


def role(command, demand, roots, *, first=None):
    refs = sorted(set(roots))
    require(refs and (first is None or first in refs), "missing or unrelated witness")
    return dict(command=command, demand=digest(demand), roots=refs, first=first if first is not None else refs[0])


def support(offer, table):
    """Pull back the endpoint evidence along *every* target at once."""
    plan = offer["plan"]
    wanted = {(x, y): v for x, y, v in plan["wanted"]}
    require(wanted and len(wanted) == len(plan["wanted"]), "empty or repeated preparation")
    suppliers = {pt: set() for pt in wanted}
    for effect in table:
        if effect["phase"]:
            continue
        for x, y in effect["members"]:
            if (x, y) in wanted:
                for witness in effect["evidence"]:
                    if witness["value"] == wanted[x, y]:
                        suppliers[x, y].update(witness["sources"])
    origins = set.intersection(*suppliers.values())
    require(origins and origins <= set(plan["sources"]), "no joint support for all wanted members")
    return role(offer["command"], [offer["scope"], plan["wanted"], plan["holds"]], origins)


def counterexamples(offer, samples, width):
    """Equivalent guard deletions must still distinguish a real contrary answer."""
    effect, caller = offer["effect"], offer["plan"]["caller"]
    sites = [x+y*width for x, y in effect["members"]]
    proofs = effect["guard_witnesses"]
    guards = {tuple(p["guard"]): p for p in proofs}
    required = set(map(tuple, effect["guards"])) - set(map(tuple, offer["plan"]["wanted"]))
    require(set(guards) == required and len(proofs) == len(guards), "omitted guard deletion")
    if not proofs:
        return
    missing = defaultdict(list)
    token = 256*effect["prior"]+effect["value"]
    for row in samples:
        if row.command != caller or any(row.prior[i] != effect["prior"] for i in sites):
            continue
        if all(row.edits.get(i+1) == token for i in sites):
            continue
        changes = [(x, y, v) for x, y, v in guards if row.prior[x+y*width] != v]
        if len(changes) == 1:
            missing[changes[0]].append(row.event)
    for (x, y, value), p in sorted(guards.items()):
        require(p["source"] in effect["sources"], "guard carried by a different consumer")
        refs = missing[x, y, value]
        yield f"guard:{x}:{y}", role(caller, [offer["scope"], x, y, value], refs, first=p["counterexample"])


def clauses(offer, table, samples, width, *, opening=None):
    """Read the fixed release only. No hidden answer or new control authority."""
    e, kind = offer["effect"], offer["kind"]
    require(kind in ("experiment", "prepare", "continue") and e["phase"] == 0, "unknown or nonfinal control")
    answers = {p["value"]: p["sources"] for p in e["evidence"]}
    require(len(answers) == len(e["evidence"]) and all(refs and refs == sorted(set(refs)) for refs in answers.values())
            and e["sources"] == sorted(set().union(*answers.values())) and e["value"] in answers
            and e["rivals"] == sorted(set(answers) - {e["value"]}), "incomplete answer witnesses")
    command = offer["plan"]["caller"] if kind == "prepare" else offer["command"]
    result = {"answer": role(command, [offer["scope"], e["value"]], answers[e["value"]])}
    if kind == "experiment":
        # Keep every competing answer named by this signed test. A weaker
        # two-way question may be viable but cannot reuse the original issue.
        require(e["rivals"] and offer["trial"]["answers"] == sorted(answers), "undeclared rival")
        for value in e["rivals"]:
            result[f"rival:{value}"] = role(command, [offer["scope"], value], answers[value])
    elif kind == "prepare":
        result["preparation"] = support(offer, table)
        result.update(counterexamples(offer, samples, width))
    else:
        require(opening and offer["opened"] == opening[0] and offer["plan"]["caller"] == command,
                "missing original delivery")
        previous = opening[1]
        require("answer" in previous and "preparation" in previous, "incomplete earlier demand")
        result["opened"] = role(previous["preparation"]["command"], [offer["scope"], opening[0]], [opening[0]])
        result.update({"earlier/"+k: v for k, v in previous.items()})
    return result


def erase(roles, removed, selected, without, *, roots=None):
    """At the frozen menu a surviving proof supplies exactly the same vote."""
    if roots is None:
        roots = {ref for r in roles.values() for ref in r["roots"]}
    require(roles and removed <= roots, "unknown withdrawn source")
    lost, rebound = [], {}
    for name, row in roles.items():
        if row["first"] not in removed:
            continue
        other = next((ref for ref in row["roots"] if ref not in removed), None)
        if other is None:
            lost.append(name)
        else:
            rebound[name] = other
    choice = without if lost else selected
    return dict(lost=sorted(lost), rebound=rebound, choice=choice, changed=choice != selected)


def layer(roles, events, selected, without):
    """Separate one occurrence, its whole confirmation group and an answer class."""
    roots = {ref for r in roles.values() for ref in r["roots"]}
    require(roots and roots <= events.keys(), "late or missing occurrence")
    groups, unconfirmed = defaultdict(set), []
    for ref in sorted(roots):
        g = events[ref]["group"]
        if g is not None:
            groups[g].add(ref)
        else:
            unconfirmed.append(ref)
    cache = {}

    def cut(refs):
        key = frozenset(refs)
        if key not in cache:
            cache[key] = erase(roles, key, selected, without, roots=roots)
        return cache[key]

    one = {ref: cut([ref]) for ref in sorted(roots)}
    confirmation = {group: cut(refs) for group, refs in groups.items()}
    equivalent = {key: cut(role["roots"]) for key, role in roles.items()}
    gone, restored = cut(roots), cut(())
    require(gone["choice"] == without and set(gone["lost"]) == roles.keys() and not restored["lost"]
            and not restored["rebound"] and all(k in equivalent[k]["lost"] for k in roles),
            "ineffective joint removal or changed restoration")
    return dict(roles=roles, origins={k: events[k] for k in sorted(roots)}, unconfirmed=unconfirmed,
                one=one, confirmation=confirmation, equivalent=equivalent, all=gone, restored=restored)


def provenance(release, payment_group):
    """Classify *all* admitted roots first. A possible clean subset is not an actual grant."""
    roots = release["origins"]
    unknown = [ref for ref, src in roots.items() if src["group"] is None]
    shared = [ref for ref, src in roots.items() if src["group"] is not None and src["group"] == payment_group]
    status = "overlap" if shared else ("unknown" if unknown or payment_group is None else "separate")
    independent = {ref for ref, src in roots.items() if payment_group is not None
                   and src["group"] is not None and src["group"] != payment_group}
    unavailable = sorted(k for k, r in release["roles"].items() if independent.isdisjoint(r["roots"]))
    require(sorted(unknown) == release["unconfirmed"] and (status != "separate" or not unavailable),
            "unaccounted measurement source")
    return dict(coverage=status, unavailable=unavailable, shared=sorted(shared), unknown_groups=sorted(unknown))


def bases(reads, offer, release, events, payment_group):
    """Identify the opening image, training transitions and specific signed support.

    The first image stays in the native reading contract. It cannot be
    upgraded into a confirmed outcome, nor omitted from the native measure.
    """
    observed = set(reads[1:])
    extra = set((offer.get("plan") or {}).get("sources", ()))
    extra.update((offer.get("trial") or {}).get("events", ()))
    extra.update(offer["effect"]["sources"])
    if offer.get("opened"):
        extra.add(offer["opened"])
    witnesses = set(release["origins"])
    obligations = witnesses | extra
    require(reads and len(observed)+1 == len(set(reads)) == len(reads)
            and obligations <= observed <= events.keys(), "withdrawn or unknown training transition")

    def status(refs):
        groups = {events[r]["group"] for r in refs}
        if payment_group is not None and payment_group in groups:
            return "overlap"
        return "unknown" if not payment_group or not groups or None in groups else "separate"

    return dict(anchor=reads[0], transitions=len(observed), training=status(observed),
                declaration=status(obligations), extra=sorted(extra-witnesses), extra_roles=sorted(witnesses-extra))
