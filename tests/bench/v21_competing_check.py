"""Independent bounded verifier. It enumerates assignments inside one command at a time."""

import argparse
from collections import Counter, defaultdict
from itertools import permutations, product
from math import prod
from pathlib import Path

from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_shared_grade import operation_model
from tests.bench.v21_unseen_protocol import digest, require, save


def options(view, limit):
    result = []
    for rule in view["operations"]:
        require(int(rule["alternatives"]) <= limit, "per-command audit budget exceeded")
        choices = []
        blocks = [b for b in rule["blocks"] if len(b["sources"]) > 1]
        for images in product(*(permutations(b["targets"]) for b in blocks)):
            move = list(rule["move"])
            for block, image in zip(blocks, images, strict=True):
                for i, j in zip(block["sources"], image, strict=True):
                    move[i-1] = j
            require(sorted(move) == list(range(1, len(move)+1)), "not a measured bijection")
            choices.append(tuple(move))
        require(len(set(choices)) == len(choices) == int(rule["alternatives"]), "omitted alternative")
        result.append(choices)
    return result


def visit(node, values, choices, q, count):
    total = prod(map(len, choices))
    require(node["worlds"] == total, "incorrect number of competing worlds")
    own = [j for j, v in enumerate(values, 1) if v == q["color"]]
    if node["kind"] == "read":
        k = node["key"]-1
        distinct = defaultdict(list)
        for perm in choices[k]:
            result = tuple(values[perm.index(i)] for i in range(1, len(perm)+1))
            distinct[result].append(perm)
        count.update(reads=1, outcomes=len(distinct))
        success, worst, weighted = 0, 0, 0
        for row in node["children"]:
            outcome = tuple(row["reading"]["values"])
            require(outcome in distinct, "impossible or duplicate public branch")
            subset = list(choices)
            subset[k] = distinct.pop(outcome)
            ok, length, cost = visit(row["next"], outcome, subset, q, count)
            if ok:
                success += ok
                worst = max(worst, 1+length)
                weighted += cost+ok
        require(not distinct and success, "ignored a possible return")
    elif node["kind"] == "unresolved":
        count["abstentions"] += 1
        success, worst, weighted = 0, 0, 0
    else:
        require(node["kind"] == "tail", "unknown control rule")
        trace = [own]
        for key, expected, step in zip(node["keys"], node["occupied"], node["steps"], strict=True):
            variants = choices[key-1]
            images = {tuple(sorted(m[x-1] for x in trace[-1])) for m in variants}
            require(images == {tuple(expected)} and step["occupied"] == expected and step["common"],
                    "not all assignments support the claimed successor")
            trace.append(expected)
            count.update(steps=1, tested=len(variants))
        require(trace[-1] == q["targets"], "target absent")
        if node["stable"]:
            site = node["stable"]["site"]
            require(site in q["targets"] and node["stable"]["at"] ==
                    max((i+1 for i, v in enumerate(trace) if site not in v), default=0), "incorrect hold")
        success, worst = total, len(node["keys"])
        weighted = total*worst
        count["tails"] += 1
    require((success, worst, weighted) == (node["covered"], node["worst"], node["total_steps"]),
            "unjustified coverage or distance")
    return success, worst, weighted


def check(args):
    confirmed = read(args.verified/"verified.json")
    frozen = read(args.frozen/"frozen.json")
    require(digest(args.frozen/"frozen.json") == confirmed["frozen"]
            and digest(args.signed/"sealed.json") == frozen["seal"]
            and all(digest(args.frozen/name) == code for name, code in frozen["files"].items()), "changed freeze")
    rows = records(args.frozen/"opportunities.jsonl.gz")
    contracts = {row["id"]: row["packet"] for row in records(args.frozen/"policies.jsonl.gz")}
    seen = set()
    totals = Counter()
    sealed = read(args.signed/"sealed.json")
    for i, file in enumerate(sealed["tallies"], 1):
        offers = args.signed/f"offers-{i}.jsonl.gz"
        require(digest(offers) == file["result"], "unknown signed candidate")
        for offer in records(offers):
            row = next(rows)
            plan = offer["arms"][0].get("plan") if offer["arms"] else None
            require(bool(row.get("plan")) == bool(plan) and row["index"] == offer["index"], "lost opening")
            totals["receipts"] += 1
            if not plan:
                continue
            require(stamp(plan) == row["plan"], "unbound plan")
            packet = contracts[row["contract"]]
            totals["plans"] += 1
            if row["contract"] in seen:
                continue
            seen.add(row["contract"])
            require(stamp(packet) == row["contract"] and packet["reference"] == offer["image"]
                    and packet["bindings"] == plan["bindings"] and packet["members"] == plan["members"],
                    "changed contract")
            model = operation_model(plan)
            choices = options(model, args.limit)
            q = packet["question"]
            require(all(q[k] == plan["question"][k] for k in q), "changed question")
            h = plan["extent"][0]
            values = [plan["reference"][x*h+y] for x, y in plan["sites"]]
            for arm in ("uniform", "selected"):
                visit(packet[arm], values, choices, q, totals)
            if packet["counterexample"]:
                cut = set(packet["counterexample"]["cut"])
                require(cut.intersection(q["start"]) and not cut.intersection(q["targets"]) and
                        all(any({perm[i-1] for i in cut} == cut for perm in variants) for variants in choices),
                        "invalid obstruction")
                totals["obstructions"] += 1
    require(next(rows, None) is None and seen == contracts.keys() and totals["plans"] == frozen["counts"]["plans"],
            "incomplete exterior check")
    result = dict(frozen=confirmed["frozen"], verified=digest(args.verified/"verified.json"),
                  source=digest(Path(__file__)), totals=totals, contracts=len(seen), limit=args.limit)
    save(args.output, result)
    print(digest(args.output), result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("signed", "frozen", "verified", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--limit", type=int, default=256)
    check(parser.parse_args())
