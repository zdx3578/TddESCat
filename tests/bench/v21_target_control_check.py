"""Check an unexposed agenda independently by integer readings and prior public screen membership."""

import argparse
from collections import Counter, defaultdict
from functools import reduce
from operator import or_
from pathlib import Path

from tests.bench import v21_target_control_freeze as freeze
from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import digest, legal, require, save
from tests.bench.v21_cross_control_protocol import PUBLIC, opening
from tests.bench.v21_target_control_query import questions
from tests.bench.v21_target_control_terms import Ledger


def sources():
    names = ("v21_target_control_check.py", "v21_target_control_dispatch.py", "v21_control_archive.py",
             "v21_control_register.py", "v21_control_replay.py", "v21_control_review.py", "v21_cross_control_dispatch.py")
    return {name: digest(Path(__file__).with_name(name)) for name in names}


def verify_member_file(raw):
    symbols = raw["codes"]
    ids = raw["inputs"]
    require(len(symbols) == len(ids) == len(set(map(tuple, ids))), "missing or repeated member predicate")
    for (desired, current, control), code in zip(ids, symbols, strict=True):
        require(0 <= desired < 256 and all(-1 <= v < 256 for v in (current, control)), "invalid member")
        def label(value):
            return 0 if value < 0 else 1+int(value != desired)
        require(int(code) == 3*label(current)+label(control), "incorrect member preimage")
    return ids


def verify_group_file(raw):
    output = {}
    for element, code in zip(raw["queries"], raw["symbols"], strict=True):
        n, hits, all_miss = element
        require(0 <= hits <= n and n > 0 and all_miss in (0, 1) and tuple(element) not in output,
                "invalid or duplicate group")
        expected = int(n == hits)+2*int(hits == 0)+4*int(n == hits and all_miss)
        require(code == str(expected), "incorrect global preimage")
        output[tuple(element)] = code
    return output


def connected(pixels, origin, shape):
    """An independent coordinate flood fill for the full translated trigger region."""
    width, height = shape
    lines = [pixels[i:i+width] for i in range(0, len(pixels), width)]
    x0, y0 = origin
    queue, seen = [(x0, y0)], {(x0, y0)}
    for x, y in queue:
        for u, v in ((x, y+1), (x, y-1), (x-1, y), (x+1, y)):
            if (0 <= u < width and 0 <= v < height and (u, v) not in seen
                    and lines[v][u] == lines[y0][x0]):
                queue.append((u, v))
                seen.add((u, v))
    return {(x-x0, y-y0) for x, y in seen}


def frontier(history, screen, command, target, menu):
    mask = int.from_bytes(bytes([1])*len(screen), "big")
    bits = int.from_bytes(screen, "big")
    candidates = []
    for e in history:
        if e.command != command or e.menu != menu:
            continue
        if command[0] == 6:
            index = command[2]*e.width+command[1]
            if screen[index] != e.before[index]:
                continue
        if all(e.before[i] == a for i, (a, _) in target.items()):
            contrast = bits ^ int.from_bytes(e.before, "big")
            mismatch = mask & reduce(or_, (contrast >> k for k in range(8)))
            candidates.append((mismatch, e))
    minimal = [e for key, e in candidates if not any(other != key and other | key == key
                                                    for other, _ in candidates)]
    opposed = [e for e in minimal if any(e.after[i] != b for i, (_, b) in target.items())]
    return [e.step for e in minimal], [e.step for e in opposed]


def witness(examples, prior, screen, row, q, claim, target, totals):
    command = tuple(claim["command"])
    require(command != tuple(row["baseline"]) and (q["kind"] != "fixed" or
            (command[0] == 6 and list(command) not in row["commands"])), "wrong action scope")
    positives, opposed = frontier(examples, screen, command, target, tuple(sorted(row["menu"])))
    evidence = {r.step: r for r in examples}
    require(set(claim["sources"]) <= evidence.keys(), "action lacks an observed support")
    if "rejected" in claim:
        require(claim["rejected"] == "history" and opposed and opposed == claim["conflicts"],
                "unexplained refusal")
        totals["refuted"] += 1
        return None
    require(not opposed and positives == claim["matches"] and claim["source"] in claim["sources"]
            and claim["prior"] == [e.step for e in examples if e.command == command], "lost contradiction")
    source = evidence[claim["source"]]
    dx, dy = claim["offset"]
    w, h = source.width, source.height
    require(row["segment"] < source.step < row["step"] and source.menu == tuple(sorted(row["menu"]))
            and tuple(claim["trigger"]) == source.command and source.command[0] == command[0],
            "disconnected trigger or time")
    map_colors = dict(claim["palette"])
    if command[0] == 6:
        x, y = source.command[1:]
        require(command[1:] == (x+dx, y+dy), "incorrect transformed action")
        initial = source.before[y*w+x]
        require(screen[(y+dy)*w+x+dx] == map_colors.get(initial, initial), "unbound trigger")
        if dx or dy or map_colors:
            require(connected(source.before, (x, y), (w, h)) == connected(screen, command[1:], (w, h)),
                    "only part of the trigger survived")
    else:
        require(command == source.command, "changed button")
    source_payload = {}
    if map_colors:
        require(len(map_colors) == len(set(map_colors.values())) == 2 and claim["method"] == "palette",
                "noninvertible pair")
        known = [(a, b) for a, b in source.edits.values() if a in map_colors and b in map_colors]
        require(known and Counter(known) == Counter((b, a) for a, b in known), "incomplete reversal")
        parts = [tuple(i for i, (a, b) in source.edits.items() if a in map_colors and b in map_colors)]
    else:
        require(claim["method"] == ("translated" if dx or dy else "literal"), "incorrect provenance")
        parts = source.parts
    omitted = []
    for n, region in enumerate(parts):
        inserted = {}
        for site in region:
            x, y = site % w+dx, site//w+dy
            a, b = source.before[site], source.after[site]
            if not (0 <= x < w and 0 <= y < h) or screen[y*w+x] != map_colors.get(a, a):
                omitted.append(n)
                break
            inserted[y*w+x] = map_colors.get(b, b)
        else:
            source_payload.update(inserted)
    require(omitted == claim["withdrawn"], "hidden region conflict")
    earlier = prior.get(command)
    if earlier:
        require(earlier["status"] != "hold", "conflict with global hold")
        for _, x, y, a, b in earlier["edits"]+earlier["held"]:
            require(source_payload.get(y*w+x, b) == b, "conflict with committed reading")
            if a != b:
                source_payload[y*w+x] = b
    expected = [[i % w, i//w, screen[i], b] for i, b in sorted(source_payload.items())]
    require(expected == claim["writes"] and all(source_payload.get(i) == b for i, (_, b) in target.items()),
            "unjustified historical result")
    require(claim["rank"][:3] == [-int(bool(positives)), -len(positives), -len(claim["sources"])],
            "incorrect support rank")
    totals["supported"] += 1
    return source_payload


def direct(known, w, target):
    if known is None:
        return [None]*len(target)
    values = {y*w+x: b for _, x, y, a, b in known["edits"]+known["held"]}
    return [values.get(i, a if known["status"] == "hold" else None) for i, (a, _) in target.items()]


def ratings(target, actual, comparator):
    wanted = [b for a, b in target.values()]
    match = {i for i, v in enumerate(actual) if v == wanted[i]}
    reject = {i for i, v in enumerate(actual) if v is not None and v != wanted[i]}
    other = {i for i, v in enumerate(comparator) if v == wanted[i]}
    denial = {i for i, v in enumerate(comparator) if v is not None and v != wanted[i]}
    both_unknown = sum(a is None and b is None for a, b in zip(actual, comparator, strict=True))
    return dict(hit=len(match), opposed=len(reject), unknown=len(wanted)-len(match | reject),
                rival_hit=len(other), rival_miss=len(denial), common=len(match & other),
                unique=len(match & denial), both_unknown=both_unknown)


def verify_goal(q, row, ledger, frames, trial, form, member_inputs, verdicts, seen, costs):
    before = opening(row)
    screen, w = before.image, before.width
    target = {y*w+x: (a, b) for x, y, a, b in q["target"]}
    n = len(target)
    require(0 < n == len(q["target"]) == form["size"] and
            all(0 <= x < w and 0 <= y < before.height and screen[y*w+x] == a != b for x, y, a, b in q["target"]),
            "untied member or condition")
    require(trial["kind"] == form["kind"] == q["kind"] and trial["target"] == form["target"] == stamp(q["target"]),
            "altered purpose")
    if q["kind"] == "fixed":
        require(q["target"] == row["target"] and q["source"] is None,
                "original target changed")
    else:
        require(q["source"] == row["step"]-1 > row["segment"] and ledger.ending().step == q["source"],
                "future source for generated relation")
        if q["kind"].startswith("restore_"):
            require(all(ledger.ending().before[i] == b for i, (_, b) in target.items()), "invented earlier value")
        require(target != {y*w+x: (a, b) for x, y, a, b in row["target"]}, "duplicate original goal")
    rival = direct(frames.get(tuple(row["baseline"])), w, target)
    require(rival == q["rival"], "comparator changed")
    candidates = []
    for command in row["commands"]:
        if command != row["baseline"] and command[0] != 7:
            candidates.append((command, None, direct(frames.get(tuple(command)), w, target)))
    for j, claim in enumerate(q["extra"]):
        legal(claim["command"], before)
        payload = witness(ledger.examples, frames, screen, row, q, claim, target, costs)
        if payload is not None:
            candidates.append((claim["command"], j, [payload.get(i) for i in target]))
    scores, flags = [], []
    for (cmd, j, known), proof in zip(candidates, form["candidates"], strict=True):
        require(proof["command"] == cmd and proof.get("extra") == j and
                proof["origin"] == ("history" if j is not None else "local"), "changed trial order")
        for (a, b), value, contrast, code in zip(target.values(), known, rival, proof["members"], strict=True):
            entry = [b, -1 if value is None else value, -1 if contrast is None else contrast]
            require(type(code) is int and 0 <= code < len(member_inputs) and member_inputs[code] == entry,
                    "member crossed a binding")
            seen[0].add(code)
            costs["members"] += 1
        info = ratings(target, known, rival)
        triplet = n, info["hit"], int(info["rival_miss"] == n)
        seen[1].add(triplet)
        scores.append(info)
        flags.append(verdicts[triplet])
        costs["candidates"] += 1
    complete = [i for i, s in enumerate(scores) if s["hit"] == n]
    require(trial["complete"] == complete and trial["scores"] == scores and
            trial["preimages"] == "".join(flags), "added or lost a full response")
    current = row["local"]["selected"] or row["action"]
    if complete:
        def order(j):
            cmd, source, _ = candidates[j]
            if source is None:
                return 0, int(current != cmd), j
            return 1, q["extra"][source]["rank"], j
        index = min(complete, key=order)
        reason = "local" if candidates[index][1] is None else q["extra"][candidates[index][1]]["method"]
    elif q["kind"] == "fixed":
        index = next(i for i, (cmd, source, _) in enumerate(candidates) if cmd == current and source is None)
        reason = "fallback"
    else:
        index, reason = None, "unresolved"
    strict = "unknown"
    command = None
    if index is not None:
        row_score = scores[index]
        strict = ("opposed" if row_score["opposed"] or row_score["rival_hit"] else
                  "supported" if row_score["unique"] == n else "unknown")
        command = candidates[index][0]
    require((trial["selected"], trial["strict"], trial["reason"], trial["command"]) ==
            (index, strict, reason, command), "wrong nomination")
    if q["kind"] == "fixed":
        require(trial["cautious"] == (command if strict == "supported" else current),
                "cautious policy altered")
    costs["queries"] += 1

def registration(row, compiled, bindings, plan, ledger, member_inputs, codes, seen, costs):
    regenerated = questions(row, ledger)
    require(stamp(regenerated) == stamp(compiled) == bindings["proof"] and stamp(bindings) == plan["predicates"],
            "unreproducible registered question")
    require((row["prefix"], row["step"], row["game"], row["stream"]) ==
            (plan["prefix"], plan["step"], plan["game"], plan["stream"])
            and (bindings["stream"], bindings["step"]) == (row["stream"], row["step"]),
            "moved branch")
    earlier = {tuple(f["command"]): f for f in row["local"]["forecasts"]}
    needed = defaultdict(list)
    for q, form, trial in zip(compiled["queries"], bindings["queries"], plan["answers"], strict=True):
        verify_goal(q, row, ledger, earlier, trial, form, member_inputs, codes, seen, costs)
        if trial["command"]:
            name = q["kind"]
            needed[tuple(trial["command"])].append(name+".active")
            needed[tuple(row["baseline"])].append(name+".rival")
            if name == "fixed":
                needed[tuple(row["local"]["selected"])].append("fixed.local")
                needed[tuple(trial["cautious"])].append("fixed.cautious")
    branches = []
    for cmd in sorted(needed):
        require(1 <= cmd[0] <= 6 and legal(list(cmd), opening(row)) == cmd, "unavailable extension")
        existing = bool(row["target"] and list(cmd) in row["commands"])
        branches.append(dict(command=list(cmd), roles=needed[cmd], original=existing))
    require(plan["branches"] == branches, "incorrect execution or alias set")
    if compiled["isolated"]:
        require(not branches and not compiled["queries"], "isolated action became a question")


def match_sources(frozen, proposals):
    data = read(frozen/"frozen.json")
    meta = read(proposals/"index.json")
    require(data["schema"] == freeze.SCHEMA and data["rules"] == freeze.RULES
            and data["source"] == freeze.sources() and data["history"] == PUBLIC == meta["history"]
            and data["proposals"] == digest(proposals/"index.json")
            and meta["artifact"] == digest(proposals/"questions.jsonl.gz")
            and meta["source"] == freeze.compiler.sources(), "different frozen query builder")
    files = ("members.json", "preimages.json", "predicates.jsonl.gz", "agenda.jsonl.gz")
    require({f: digest(frozen/f) for f in files} == data["files"], "modified commands or predicates")
    return data


def audit(args):
    frozen, proposals = args.frozen, args.queries
    require(digest(args.history) == PUBLIC, "invalid issue source")
    data = match_sources(frozen, proposals)
    memberships = read(frozen/"members.json")
    groups = read(frozen/"preimages.json")
    require(data["native"] == memberships["versions"] == groups["versions"], "native solver changed")
    predicates = verify_member_file(memberships)
    codes = verify_group_file(groups)
    seen = set(), set()
    costs = Counter()
    totals, by_kind, scope = Counter(), defaultdict(Counter), Counter()
    ledger = Ledger()
    material = args.history, proposals/"questions.jsonl.gz", frozen/"predicates.jsonl.gz", frozen/"agenda.jsonl.gz"
    for row, compiled, bindings, plan in zip(*map(records, material), strict=True):
        registration(row, compiled, bindings, plan, ledger, predicates, codes, seen, costs)
        freeze.count(row, plan, totals, by_kind, scope)
    require(len(seen[0]) == data["member_atoms"] == len(predicates)
            and len(seen[1]) == data["group_atoms"] == len(codes), "missing native queries")
    for name in ("members", "candidates", "queries"):
        totals[name] = costs[name]
    require(totals == data["totals"] and by_kind == data["groups"] and scope == data["scope"]
            and match_sources(frozen, proposals) == data and digest(args.history) == PUBLIC,
            "incomplete confirmation")
    result = dict(schema=freeze.SCHEMA, frozen=digest(frozen/"frozen.json"), source=sources(),
                  costs=costs, counts=totals, scope=scope)
    save(args.output, result)
    print(digest(args.output), costs, totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("history", "queries", "frozen", "output"):
        parser.add_argument(name, type=Path)
    audit(parser.parse_args())
