"""Finite inverse images and game-clustered estimates from verified intervention receipts."""
from collections import Counter, defaultdict
from math import ceil
from random import Random

from scripts.v22_operational import require

ARMS = ("selected", "alternative")
MODES = ("changed", "retained", "indirect")
SCORES = ("target", "protected", "pure", "outside_saved", "errors_saved", "progress", "direction")


def conjunction(conditions):
    """For two complete commands a nonempty minimal split has exactly two atoms.

    A missing atom and a pair of reachable but incompatible atoms are different
    failures. Report both when both occur. A witness names the surviving arm
    after the other constraint is dropped.
    """
    masks = Counter()
    witnesses = {}
    mask = 3
    for hits, data in conditions:
        bits = int(hits[0]) + 2*int(hits[1])
        masks[bits] += 1
        mask &= bits
        if bits != 3 and bits not in witnesses:
            witnesses[bits] = dict(data, via=ARMS[bits-1] if bits else None)
    conflict = [witnesses[k] for k in (1, 2)] if 1 in witnesses and 2 in witnesses else []
    return dict(preimage=[arm for i, arm in enumerate(ARMS) if mask & (1 << i)],
                unreachable=masks[0], first_missing=witnesses.get(0), conflict=conflict)


def inverse(plan, observed, violations):
    """Use the actual replies for both directional goals.

    No cross-command inference is possible for a same-command replica.
    Guards are evaluated over the entire ordered window, including changes
    subsequently repaired before the last observation.
    """
    if plan["mode"] == "replicated":
        return None
    require(len(observed) == 2 and all(len(a) == len(plan["goals"]) for a in observed), "incomplete target")
    lost = [defaultdict(list), defaultdict(list)]
    for index, arm in enumerate(violations):
        for phase, x, y, old, new in arm:
            lost[index][x, y, old].append([phase, new])
    guards = []
    for x, y, value in plan["holds"]:
        changes = [table.get((x, y, value), []) for table in lost]
        guards.append(([not delta for delta in changes],
                       dict(role="guard", point=[x, y], value=value, changes=changes)))
    result = {}
    for j, arm in enumerate(ARMS):
        wanted = []
        for i, (x, y, old, left, right) in enumerate(plan["goals"]):
            value = (left, right)[j]
            actual = [v[i] for v in observed]
            wanted.append(([v == value for v in actual],
                           dict(role="target", point=[x, y], value=value, before=old, observed=actual)))
        result[arm] = dict(target=conjunction(wanted),
                           protected=conjunction(wanted+guards) if guards else None)
    return result


def effect_sizes(row):
    """Use the proposal's arm as the positive direction, including lost votes."""
    differences = {k: None for k in SCORES}
    if row["mode"] == "replicated":
        return differences
    actor = ARMS.index(row["generated_arm"])
    reference = 1-actor
    progress = row["progress"]
    if None not in progress:
        differences["progress"] = progress[actor]-progress[reference]
    if not row["comparable"]:
        return differences
    own = row["own_goal"]
    hit = row["inverse"][row["generated_arm"]]
    require(own == [arm in hit["target"]["preimage"] for arm in ARMS], "wrong inverse image")
    differences["target"] = int(own[actor])-int(own[reference])
    if row["protected"]:
        allowed = hit["protected"]["preimage"]
        differences["protected"] = int(ARMS[actor] in allowed)-int(ARMS[reference] in allowed)
    intact = [success and n == 0 for success, n in zip(own, row["outside"], strict=True)]
    differences["pure"] = int(intact[actor])-int(intact[reference])
    for name in ("errors", "outside"):
        differences[name+"_saved"] = row[name][reference]-row[name][actor]
    if row["separates"]:
        differences["direction"] = int(row["joint"])-int(row["reversed"])
    return differences


def by_prefix(report):
    """Link every prefix back to the full target, conditions and original wires."""
    rows = {}
    for r in report["cases"]:
        key = r["prefix"]
        require(key not in rows and report["game"] == r["game"], "changed comparison prefix")
        rows[key] = dict(step=r["step"], plan=r["id"], family=r["family"], mode=r["mode"],
                         generation=r["generated_arm"], selected=r["selected"], alternative=r["alternative"],
                         eligible=r["eligible"], measured=r["measured"], untested=r["untested"],
                         arm_status=r["arm_status"], members=r["members"], protected=r["protected"],
                         observed=r["observed"], inverse=r["inverse"], differences=effect_sizes(r),
                         damage=r["damage"], guard_visits=r["guard_visits"], progress=r["progress"],
                         outside=r["outside"], errors=r["errors"])
    return dict(game=report["game"], schedule=report["seal"], prefixes=rows, causal_credit=False)


def interval(by_game, options):
    """Resample each observed game as one cluster containing all of its prefixes."""
    values = [x for game in by_game.values() for x in game]
    groups = [(sum(by_game[key]), len(by_game[key])) for key in sorted(by_game)]
    n = len(groups)
    bounds = []
    if n > 1:
        generator = Random(options["bootstrap_seed"])
        for _ in range(options["bootstrap_replicates"]):
            draw = generator.choices(groups, k=n)
            bounds.append(sum(total for total, size in draw)/sum(size for total, size in draw))
        bounds.sort()
    return dict(games=n, prefixes=len(values), wins=sum(x > 0 for x in values),
                losses=sum(x < 0 for x in values), ties=sum(x == 0 for x in values),
                total=sum(values), estimate=sum(values)/len(values) if values else None,
                interval95=[bounds[ceil(q*len(bounds))-1] for q in (.025, .975)] if bounds else None,
                replicates=len(bounds))


def control(cases, options):
    buckets = {mode: {score: defaultdict(list) for score in SCORES} for mode in MODES}
    for row in cases:
        if row["mode"] == "replicated":
            continue
        for metric, value in effect_sizes(row).items():
            if value is not None:
                buckets[row["mode"]][metric][row["game"]].append(value)
    return {mode: {key: interval(distribution, options) for key, distribution in group.items()}
            for mode, group in buckets.items()}
