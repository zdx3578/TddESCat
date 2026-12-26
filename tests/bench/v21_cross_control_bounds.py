"""Post-settlement limits of the original candidate menus. Never imported by the issuance path."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import digest, require, save
from tests.bench.v21_cross_control_protocol import ARMS, PUBLIC


MEMBERSHIP = "08b139923a9108df8a70f64f964eb8e1a4122e64316f3f5f1bf7141c9ef73bb3"


def clauses(forecast, target):
    """The protocol signed writes, explicit binding holds, or a whole-screen hold."""
    issued = {(x, y): b for _, x, y, _, b in forecast["edits"]}
    kept = {(x, y) for _, x, y, _, _ in forecast["held"]}
    status = forecast["status"]
    counts = Counter()
    for x, y, a, b in target:
        require(a != b, "fixed target requires a change")
        if (x, y) in issued:
            counts["yes" if issued[x, y] == b else "opposed_write"] += 1
        elif (x, y) in kept:
            counts["opposed_member_hold"] += 1
        elif status == "hold":
            counts["opposed_screen_hold"] += 1
        else:
            counts["unknown"] += 1
    return counts


def alternatives(issue, physical, agenda, table):
    commands = issue["commands"]
    local = issue["local"]
    rival = commands.index(issue["baseline"])
    active = commands.index(local["selected"])
    n = len(issue["target"])
    require((issue["game"], issue["step"], commands, n, rival, active) ==
            (physical["game"], physical["step"], physical["commands"], physical["target"], physical["rival"],
             physical["selected"]), "changed physical problem")
    exact, hits = set(), {}
    for i, length, reached, verified in physical["known"]:
        require(i not in hits and length == n and 0 <= reached <= n and verified in (0, 1),
                "inconsistent preimage")
        hits[i] = reached
        if verified:
            exact.add(i)
    blocked = hits[rival] > 0
    complete = {i for i, k in hits.items() if i != rival and k == n}
    strict = set() if blocked else complete
    joint = strict & exact
    require(blocked == physical["blocked"] and sorted(complete) == physical["complete"]
            and sorted(complete & exact) == physical["joint"], "incorrect old physical bound")
    unseen = physical["total_untried"]
    possible = int(bool(unseen and not blocked and not strict))
    scores = table["readings"]["local"]
    conflicts, full, rejected = [], set(), set()
    support = Counter()
    for i, f in enumerate(local["forecasts"]):
        c = clauses(f, issue["target"])
        require((c["yes"], c["unknown"], n-c["yes"]-c["unknown"]) ==
                (scores[i]["hit"], scores[i]["unknown"], scores[i]["miss"]), "signed predicates changed")
        conflicts.append(dict(status=f["status"], **c))
        if i == rival:
            continue
        support.update(c)
        support.update(candidates=1, candidate_opposed=int(bool(scores[i]["miss"])),
                       candidate_unknown=int(bool(c["unknown"])), candidate_covered=int(c["yes"] == n))
        if scores[i]["miss"]:
            rejected.add(i)
        elif c["yes"] == n:
            full.add(i)
    owned = commands.index(issue["action"])
    eligible = full if full else {owned}
    keep_anchor = {owned} if owned in full else eligible
    require(sorted(full) == agenda["choices"]["local"]["possible"] and active in keep_anchor,
            "nonconforming old choice")
    counts = Counter(groups=1, candidates=len(commands), boundaries=len(commands)-len(hits), blocked=int(blocked),
                     selected=int(active in strict), attainable=int(bool(strict)), exact_choice=int(active in joint),
                     attainable_exact=int(bool(joint)), untested_open=possible,
                     untested_commands=unseen*possible, missing_cell=int(not blocked and not strict and
                                                                       physical["undisplayed"] > 0),
                     no_single_command=int(not blocked and not strict and not physical["undisplayed"]),
                     exhausted=int(not blocked and not strict and not possible))
    policy = {}
    for k, allowed in (("fixed", {active}), ("anchor_first", keep_anchor), ("covered_or_anchor", eligible),
                       ("covered_and_anchor", full | {owned}), ("unopposed", set(hits)-rejected),
                       ("unopposed_and_anchor", (set(hits)-rejected) | {owned}), ("all", set(hits))):
        policy[k] = dict(strict=int(bool(strict & allowed)), joint=int(bool(joint & allowed)))
    by_arm = {}
    for arm in ARMS:
        chosen = agenda["choices"][arm]
        require(chosen["selected"] in commands and chosen["selected"] != issue["baseline"],
                "unregistered issued choice")
        by_arm[arm] = dict(selected=commands.index(chosen["selected"]), reason=chosen["reason"],
                           proof=chosen["strict"], possible=chosen["possible"])
    return dict(game=issue["game"], step=issue["step"], prefix=issue["prefix"], target=stamp(issue["target"]),
                counts=counts, support=support, selected=active, rival=rival, commands=commands, strict=sorted(strict),
                joint=sorted(joint), hits=sorted(hits.items()), signed=conflicts, policy=policy, choices=by_arm)


def run(args):
    path = args.frozen
    public, membership = args.public, args.membership
    require(digest(public) == PUBLIC and digest(membership) == MEMBERSHIP, "changed fixed menus")
    meta = read(path/"frozen.json")
    choices, answers = path/"agenda.jsonl.gz", path/"readings.jsonl.gz"
    require(all(digest(p) == meta["output"][p.name] for p in (choices, answers)), "altered commitment")
    args.output.mkdir(exist_ok=False, parents=True)
    rows = iter(records(membership))
    prior = next(rows, None)
    totals, supports = Counter(), Counter()
    policies, family = defaultdict(Counter), defaultdict(Counter)
    opportunities = []
    target = args.output/"bounds.jsonl.gz"
    with writer(target) as write:
        for issue, agenda, table in zip(records(public), records(choices), records(answers), strict=True):
            require(stamp(table) == agenda["table"] and issue["prefix"] == agenda["prefix"]
                    and issue["step"] == agenda["step"], "changed opening")
            if prior is None or (prior["game"], prior["step"]) != (issue["game"], issue["step"]):
                continue
            result = alternatives(issue, prior, agenda, table)
            totals.update(result["counts"])
            supports.update(result["support"])
            family[issue["game"]].update(result["counts"])
            for key, value in result["policy"].items():
                policies[key].update(value)
            if any(result["policy"]["all"][k] > result["policy"]["fixed"][k] for k in ("strict", "joint")):
                opportunities.append((issue["game"], issue["step"]))
            write(result)
            prior = next(rows, None)
    require(prior is None and totals["groups"] == totals["blocked"]+totals["missing_cell"]+
            totals["no_single_command"]+totals["attainable"] == 4220, "lost physical menus")
    result = dict(usage="post_settlement_only", source=digest(Path(__file__)), public=PUBLIC,
                  preimages=MEMBERSHIP, freeze=digest(path/"frozen.json"), table=digest(target),
                  totals=totals, policy=policies, family=family, local=supports, discrepancies=opportunities)
    save(args.output/"summary.json", result)
    print(totals, supports, policies)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("public", "membership", "frozen", "output"):
        parser.add_argument(field, type=Path)
    run(parser.parse_args())
