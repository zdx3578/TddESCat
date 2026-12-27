"""Frozen, non-authorizing comparison on another game's verified read problems."""
import argparse
from hashlib import sha256
from collections import Counter
import json
from pathlib import Path

from scripts.v21_effect_invention import PORTS, require
from scripts.v21_generator_edits import reconstruct, unpack
from scripts.v21_read_generation import actual_read_work, compare_read_route, question
from tests.bench.v21_effect_invention import review


def replay(parent, child, routes, *, ports=PORTS, panel=None):
    """Keep every cut. Do not trust the archived search budget after replacing the program."""
    rules, base = unpack(child), question(ports)
    pairs, traces = [], []
    seen, executed = set(), Counter()
    for position, route in enumerate(routes, 1):
        cuts, trace, used = [], [], 0
        for witness in [*route["conflict"], None]:
            limit = 100000 - used
            q = dict(base, rows=list(cuts))
            answer = reconstruct(q, rules, limit) if limit > 0 else None
            if not answer or answer["status"] != "solved":
                return dict(status="incomplete", savings=None, position=position)
            mark = (limit, tuple(map(tuple, cuts)))
            if mark not in seen:
                seen.add(mark)
                executed.update({k: answer[k] for k in ("states", "created", "removed")})
            trace.append((q, limit, answer))
            used += answer["states"]
            if witness is not None:
                cuts.append(witness["cut"])
                used += 6 + len(witness["cut"])
        pair = compare_read_route(parent, dict(route, work=used), trace)
        if panel is not None:
            require(pair["savings"] is not None, "An incomplete target cannot enter the timed panel")
            rounds = [dict(q=q, **{key: mark[key] for key in
                           ("question", "parent", "child", "parent_limit", "child_limit")})
                      for (q, _, _), mark in zip(trace, pair["rounds"], strict=True)]
            panel.append(dict(position=position, parent=parent, child=child, rounds=rounds))
        pairs.append(dict(position=position, **pair))
        traces.append(trace)
    return actual_read_work(dict(execution=dict(executed=executed)), pairs, traces, True)


def compare(public, image, program, parent, support, *, panel=None):
    # Audit the original generation and its route identities before using any
    # of its question prefixes. The substituted programs have no live grant.
    summary = review(public, image)
    require(image.get("read_factor_version") == 1 and not image.get("read_opportunity_version"),
            "Expected unmodified, priced target replay")
    records = []
    for row in image["rows"]:
        generation = row["judgment"]["generation"]
        packet = generation.get("read_generation")
        if not packet:
            continue
        scope = packet["scope"]
        require(support.isdisjoint(scope["support"]), "Source and target reuse the same receipts")
        accepted = {item["definition"]: item["path"]["route"] for item in generation["accepted"]}
        routes = [accepted.get(p.get("definition"), p) for p in generation["paths"]]
        routes = [r for r in routes if r.get("transport", {}).get("status") != "candidate"]
        require(len(routes) == packet["questions"], "Missing transfer task")
        block = [] if panel is not None else None
        work = replay(parent, program, routes, panel=block) if routes else None
        if panel is not None:
            require(len(block) == len(routes), "Incomplete timed panel")
            trace = packet["decision"]["status"] not in ("unconfirmed", "withdrawn", "shared")
            panel.extend(dict(game=image["game"], event=scope["events"][-1], order=packet["order"],
                              trace=trace, **part) for part in block)
        records.append(dict(event=scope["events"][-1], root=scope["root"], order=packet["order"],
                            questions=len(routes), work=work))
    counts = summary["read_generation"]["counts"]
    require(len(records) == counts.get("transactions", 0) and
            sum(r["questions"] for r in records) == counts.get("questions", 0), "Incomplete transfer")
    return dict(game=summary["game"], actions=summary["actions"], records=records)


def transfer(origin, calibration, frozen, targets, histories, *, panel=None):
    report = review(origin, calibration, compare_reads=True)
    checks = report["read_generation_comparisons"]
    require(any(use["grant"] == frozen for use in checks["applications"]), "Unused source generation")
    reads = [r["judgment"]["generation"].get("read_generation") for r in calibration["rows"]]
    grants = [r["decision"]["result"]["grant"] for r in reads if r and r["decision"]["status"] == "verified"]
    by_id = {g["definition"]: g for g in grants}
    chosen = by_id[frozen]
    require(chosen["prior"] in by_id and chosen["parent"] == by_id[chosen["prior"]]["program"]["definition"],
            "Missing immediate predecessor")
    parent = by_id[chosen["prior"]]["program"]
    sources = {r["scope"]["root"]: r["scope"]["support"] for r in reads if r}
    support = {token for k in chosen["roots"] for token in sources[k]}
    games = [p["game"].split("-")[0] for p in [calibration, *histories]]
    require(len(games) == len(set(games)) and histories, "Repeated game in transfer")
    tasks = [compare(public, image, chosen["program"], parent, support, panel=panel)
             for public, image in zip(targets, histories, strict=True)]
    return dict(mode="shadow", origin=report["game"], grant=frozen, parent=parent["definition"],
                child=chosen["program"]["definition"], tasks=tasks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, help="Retain the complete frozen input for paired kernel timing")
    parser.add_argument("origin", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("grant")
    parser.add_argument("held_out", type=Path)
    parser.add_argument("public", nargs="+", type=Path)
    args = parser.parse_args()
    single, = json.loads(args.source.read_bytes())
    panel = [] if args.panel else None
    result = transfer(args.origin, single, args.grant, args.public, json.loads(args.held_out.read_bytes()), panel=panel)
    if panel is not None:
        require(len(panel) == sum(r["questions"] for t in result["tasks"] for r in t["records"]),
                "Missing requests from timing panel")
        raw = json.dumps(panel, sort_keys=True, separators=(",", ":")).encode()
        with args.panel.open("xb") as out:
            out.write(raw)
        result["panel_sha256"] = sha256(raw).hexdigest()
    print(json.dumps(result, sort_keys=True))
