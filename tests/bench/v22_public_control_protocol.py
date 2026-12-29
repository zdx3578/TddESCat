"""R11 control comparison. Rank ONLY pre-action declarations and their actual votes.

Reconstruct the pre-vote deletion independently. No receipt, score, later
applicability, confirmation group, game identity or outcome participates in
which eligible antecedent is selected.
"""
from scripts.v22_operational import require
from tests.bench.v22_dispatch_witnesses import leading


TIERS = ("opposed", "opposed_with_defaults", "partial", "agreement")


def endpoints(tables, command, members):
    active = [offer for offer in tables if offer["command"] == command]
    require(len(active) <= 1, "duplicate projection for one command")
    answer = {}
    for row in active:
        for effect in row["effects"]:
            if effect["phase"]:
                continue
            for x, y in effect["members"]:
                if (x, y) not in members:
                    continue
                require((x, y) not in answer, "overlapping materialized endpoint answers")
                answer[x, y] = effect["value"]
    return answer


def classify(plan, predictions):
    if not leading(plan) or not plan["proposal_matches"]:
        return None
    require(plan["kind"] in ("experiment", "prepare", "continue")
            and all(1 <= cmd[0] <= 6 for cmd in (plan["selected"], plan["without"])),
            "not a comparable control role or command")
    goals = plan["goals"]
    sites = {(x, y) for x, y, *_ in goals}
    require(sites and len(sites) == len(goals), "missing or repeated members")
    left = endpoints(predictions, plan["selected"], sites)
    right = endpoints(predictions, plan["without"], sites)
    changed = held = 0
    for x, y, before, target, rival in goals:
        require(left.get((x, y), before) == target and right.get((x, y), before) == rival,
                "forecast does not reproduce the frozen complete target")
        changed += target != rival
        held += target == before
    if changed == len(goals):
        tier = "opposed" if len(left) == len(right) == len(sites) else "opposed_with_defaults"
    else:
        tier = "partial" if changed else "agreement"
    initial = "satisfied" if held == len(goals) else ("partial" if held else "unmet")
    return dict(kind=plan["kind"], initial=initial, size=len(sites), held=held, different=changed,
                selected=len(left), alternative=len(right), tier=tier, step=plan["step"],
                plan=plan["id"], prefix=plan["prefix"])


def candidates(offers):
    choices = [c for plan, table in offers if (c := classify(plan, table))]
    require(len(choices) == len({r["plan"] for r in choices}) == len({r["step"] for r in choices})
            == len({r["prefix"] for r in choices}), "repeated control decision")
    return choices


def choose(choices):
    """One earliest case per game, role and initial state in the strongest available tier."""
    by_type = {}
    for entry in sorted(choices, key=lambda r: (TIERS.index(r["tier"]), r["step"])):
        by_type.setdefault((entry["kind"], entry["initial"]), entry)
    return sorted(by_type.values(), key=lambda r: r["step"])
