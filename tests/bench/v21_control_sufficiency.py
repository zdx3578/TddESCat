"""Independently replay the native sufficiency audit against a fixed set of public prefixes."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

from scripts.v21_action_category import require, verify_category
from scripts.v21_inverse_actions import canonical, verify_relation_windows
from scripts.v21_projection import command, partition
from tests.bench.v21_common_online import classify, evaluate_prefix, image


def digest(blob):
    data = json.dumps(blob, sort_keys=True, separators=(",", ":"))
    return sha256((data + "\n").encode()).hexdigest()


def available(cmd, menu, extent):
    button, x, y = cmd
    if button == 6:
        return button in menu and 0 <= x < extent[1] and 0 <= y < extent[0]
    return button in menu and x == y == -1


def continuations(plan, step, after, sizes, arrived):
    """Take the direct forward image. Keep concrete commands, never local command numbers."""
    targets = tuple(plan["question"]["targets"])
    values = plan["steps"][step-1]["values"]
    positions = plan["trace"][step-1]
    following = None if arrived or step == len(plan["path"]) else plan["path"][step]
    require(following is None or 1 <= following <= len(plan["moves"]), "Unknown next command")
    valid, hold = None, [] if arrived else None
    for i, (move, cmd) in enumerate(zip(plan["moves"], plan["bindings"], strict=True), 1):
        require(sorted(move) == list(range(1, len(values)+1)), "Not a permutation of all members")
        forward = canonical((move[p-1] for p in positions), sizes)
        legal = available(cmd, after["available_actions"], plan["extent"])
        if following == i:
            valid = legal and list(forward) == plan["trace"][step]
        if arrived and legal and forward == targets:
            moved = [None] * len(move)
            for j, dest in enumerate(move):
                moved[dest-1] = values[j]
            if moved != values:
                hold.append(cmd)
    return valid, hold


def inspect_step(row, plan):
    ctrl, result, event = row["ctrl"], row["result"], row["event"]
    before, after = row["before"], row["after"]
    action = list(command(event))
    step, n = ctrl["step"], len(plan["path"])
    levels = [before["levels_completed"], after["levels_completed"]]
    advanced = levels[0] < levels[1]
    boundary = classify(before, event, after)
    require(digest(before) == event["dispatch"]["before_response"] and digest(after) == event["response_blob"],
            "Changed public evidence")
    require(before["game_id"] == after["game_id"] == row["game"] and before["guid"] == after["guid"]
            and event["completion"] == "confirmed" and ctrl["before"] == event["before_ref"] == result["before"]
            and event["event_id"] == result["event"] and result["advanced"] is advanced
            and result["progress"] == levels and result["boundary"] == boundary
            and result["status"] == "checked" and 1 <= step <= n == result["length"]
            and ctrl["current"]["sites"] == plan["sites"] and step == ctrl["current"]["step"]
            and n == ctrl["current"]["length"] and ctrl["issued"] == result["command"] == action
            and available(action, before["available_actions"], plan["extent"]), "Unbound public receipt")
    frames = list(map(image, after["frame"]))
    verified = evaluate_prefix(plan, step, ctrl, result, frames, 0 if boundary == "level_boundary" else len(frames)-1)
    verify_relation_windows(plan, step, ctrl, result, frames, Counter())
    require(verified["status"] == "compared", "Incomparable member domain")
    q = plan["question"]
    roles = q.get("components", [q])
    sizes = [len(role["start"]) for role in roles]
    observed = verified["observed"]
    raw = after["frame"][result["index"]-1]
    assigned = all(sum(raw[y][x] == role["color"] for x, y in plan["sites"]) == n_sites
                   for role, n_sites in zip(roles, sizes, strict=True))
    require(assigned == verified["assigned"], "Incorrect role cardinality")
    reached = assigned and observed == q["targets"]
    intact, refs, missed = verified["complete"], verified["references"], verified["missed"]
    ok = intact and refs and verified["projected"] and not missed
    if not refs:
        relation = "lost_reference"
    elif not ok:
        relation = "member_counterexample"
    elif reached:
        relation = "supported_progress" if advanced else "reached_without_progress"
    else:
        relation = "progress_without_goal" if advanced else "in_transit"
    require(relation == result["relation"] and result["continuation"] is
            (ok and not reached and step < n and boundary == "continuous"), "Different settlement")
    following, hold = None, None
    if ok and boundary == "continuous":
        following, hold = continuations(plan, step, after, sizes, reached)
    before_frame, checked = before["frame"][-1], after["frame"][result["index"]-1]
    changed = sum(before_frame[y][x] != checked[y][x] for group in plan["members"] for x, y in group)
    features = (len(plan["sites"]), len(plan["moves"]), len(q["targets"]), len(roles),
                min(map(len, plan["members"])), sum(len(ref["pixels"]) for role in roles for ref in role["refs"]))
    entry = dict(game=row["game"], origin=row["origin"], number=row["number"], step=step, progress=levels,
                 event=event["event_id"], id=plan["id"], role=q["relation"], key=action, length=n, missed=missed, changed=changed,
                 intact=intact, refs=refs, assigned=assigned, projected=verified["projected"], reached=reached,
                 advanced=advanced, ok=ok, hold=hold, next=following)
    return entry, features, tuple(q["targets"])


def adjoining(rows, steps, plans):
    followups = []
    for i, (previous, row) in enumerate(zip(steps[:-1], rows[1:], strict=True), 1):
        if (previous["hold"] is None or row["ctrl"]["step"] != 1 or previous["game"] != row["game"]
                or row["ctrl"]["before"] != previous["event"]):
            continue
        require(rows[i-1]["after"] == row["before"], "Discontinuous plan boundary")
        plan = plans[(previous["game"], previous["origin"])]
        cmd = row["ctrl"]["issued"]
        if cmd not in plan["bindings"]:
            continue
        move = plan["moves"][plan["bindings"].index(cmd)]
        frames = row["after"]["frame"][:row["result"]["index"]]
        q, members = plan["question"], plan["members"]
        roles = q.get("components", [q])
        expected = [None] * len(members)
        prior = plan["steps"][previous["step"]-1]
        for dest, value in zip(move, prior["values"], strict=True):
            expected[dest-1] = value
        errors = sum(frames[-1][y][x] != v for g, v in zip(members, expected, strict=True) for x, y in g)
        predicted = all(expected[k-1] == role["color"] for role in roles for k in role["targets"])
        covered = all(f[y][x] == role["color"] for f in frames for role in roles
                      for k in role["targets"] for x, y in members[k-1])
        present = all(f[y][x] == ref.get("color", role["color"]) for f in frames for role in roles
                      for ref in role["refs"] for x, y in ref["pixels"])
        followups.append(dict(input=i, command=cmd, windows=len(frames), predicted=predicted,
                              nontrivial=cmd in previous["hold"], maintained=covered and present,
                              errors=errors, advanced=row["result"]["advanced"]))
    return followups


def projections(items, plans):
    inputs = [[] for _ in range(4)]
    before = [[] for _ in range(3)]
    for step, features, targets in items:
        origin = step["game"], step["origin"]
        plan = plans[origin]
        move = plan["moves"][plan["path"][step["step"]-1]-1]
        shape = step["role"], tuple(step["key"]), features[:3]
        transport = shape, tuple(move), targets
        scheduled = transport, tuple(plan["trace"][step["step"]-1]) == targets
        symptom = step["refs"], step["intact"], step["projected"], not step["missed"], step["advanced"]
        successor = step["next"], None if step["hold"] is None else bool(step["hold"])
        for rows, key in zip(before, (shape, transport, scheduled), strict=True):
            rows.append((key, symptom, successor, origin))
        if step["ok"]:
            goal = step["reached"]
            role = (goal, step["role"])
            shape = (role, features[:3])
            local = (shape, step["game"], step["progress"][0], targets, tuple(step["key"]))
            for rows, key in zip(inputs, (goal, role, shape, local), strict=True):
                rows.append((key, step["advanced"], successor, origin))

    def analyze(rows):
        origins = defaultdict(set)
        for key, _, _, origin in rows:
            origins[key].add(origin)
        totals, reps, failed = partition([row[:3] for row in rows])
        return dict(totals, representative=reps, failed=[int(row[0] in failed) for row in rows],
                    multiple_plans=sum(len(v) > 1 for v in origins.values()))

    return list(map(analyze, inputs)), list(map(analyze, before))


def distinguish(items, covers, name, positive):
    signs, roles = defaultdict(int), {}
    for row, features, _ in items:
        role = roles.setdefault(row["role"], len(roles)+1)
        signs[(role, *features)] |= 1 if row[positive] else 2
    answer = None
    pos = sum(bool(v & 1) for v in signs.values())
    neg = sum(bool(v & 2) for v in signs.values())
    if pos and neg:
        rows = [[*key, signs[key]] for key in sorted(signs)]
        matches = [p for p in covers if p["rows"] == rows]
        require(len(matches) == 1, "Missing distinction for a control failure")
        answer = dict(mask=matches[0]["mask"], pairs_count=pos*neg, unknown=sum(v == 3 for v in signs.values()))
    return dict(name=name, observations=len(items), answer=answer)


def bindings(rows):
    """Check the two legs against the original command keys, including multiplicity."""
    expected = Counter()
    for i in range(0, len(rows), 32):
        block = rows[i:i+32]
        issued = [(r["game"], r["ctrl"]["before"], tuple(r["ctrl"]["issued"])) for r in block]
        actual = sorted((r["game"], r["event"]["before_ref"], command(r["event"])) for r in block)
        require(len(set(issued)) == len(issued) and sorted(issued) == actual, "Unpaired dispatch")
        left = tuple(range(1, len(issued)+1))
        right = tuple(issued.index(a)+1 for a in actual)
        move = tuple(actual.index(a)+1 for a in issued)
        expected[(move, left, right)] += 1
    return expected


def verify(rows, selection, proof):
    expected = [(slug, start, step, length)
                for slug, plans in sorted(selection["plans"].items()) for start, length, seen in sorted(plans)
                for step in range(1, seen+1)]
    require(proof["schema"] == 1 and proof["scope"] == "observed_public_prefixes"
            and len(rows) == len(expected) == proof["bound"] > 0, "Incomplete prefix selection")
    cert = proof["certificate"]
    counts = verify_category(cert)
    require(cert["versions"] == proof["identity"]["versions"] and counts["cap_equalizers"] > 0
            and counts["cap_bindings"] == (len(rows)+31)//32, "Incomplete native session")
    observed = {tuple(tuple(d[k]) for k in ("move", "left", "right")): d["uses"] for d in cert["bindings"]}
    require(observed == bindings(rows), "Different pullback for the same dispatches")
    items, plans = [], {}
    outcomes, next_receipts = Counter(), 0
    for row, (slug, start, step, length) in zip(rows, expected, strict=True):
        ctrl, event = row["ctrl"], row["event"]
        require(row["build"] == selection["build"] and row["game"].split("-")[0] == slug and row["origin"] == start
                and row["number"] == start+step-1 and ctrl["step"] == step and ctrl["current"]["length"] == length,
                "Prefix missing or spliced")
        key = (row["game"], start)
        if step == 1:
            require(key not in plans and ctrl["plan"]["origin"] == ctrl["before"], "Changed plan origin")
            plans[key] = ctrl["plan"]
        else:
            last = items[-1][0]
            require(ctrl["plan"] is None and last["next"] is True and last["event"] == event["before_ref"]
                    and last["id"] == ctrl["id"] and last["step"]+1 == step, "Unverified continuation")
            next_receipts += 1
        items.append(inspect_step(row, plans[key]))
        outcomes[row["result"]["relation"]] += 1
    steps = [s for s, _, _ in items]
    require(proof["plans"] == len(plans) and proof["steps"] == steps, "Changed control comparison")
    for field, predicate in (
        ("reached", lambda r: r["intact"] and r["refs"] and r["reached"]),
        ("supported", lambda r: r["ok"] and r["reached"] and r["advanced"]),
        ("missed", lambda r: r["ok"] and r["reached"] and not r["advanced"]),
        ("continued", lambda r: r["next"] is True),
    ):
        require(proof[field] == [i for i, s in enumerate(steps, 1) if predicate(s)], "Invalid goal preimage")
    followups = adjoining(rows, steps, plans)
    require(followups == proof["followups"], "Wrong adjacent control outcome")
    diagrams, before = projections(items, plans)
    require(diagrams == proof["diagrams"] and before == proof["before"], "Incorrect purpose quotient")
    covers = cert["covers"]
    problems = [distinguish([p for p in items if p[0]["reached"] and p[0]["ok"]], covers, "progress", "advanced"),
                distinguish([p for p in items if p[0]["refs"]], covers, "members", "ok")]
    require(problems == proof["distinctions"] and counts["cap_covers"] == sum(p["answer"] is not None for p in problems),
            "Wrong distinction evidence")
    defects = Counter((s["game"], "changed" if s["changed"] else "unchanged") for s in steps
                      if s["refs"] and not s["ok"])

    def scores(diagrams):
        return [{k: v for k, v in d.items() if k not in ("representative", "failed")} for d in diagrams]

    return dict(build=selection["build"], plans=len(plans), steps=len(steps), observed_continuations=next_receipts,
                member_counterexamples=[[game, mode, n] for (game, mode), n in sorted(defects.items())],
                followups=[dict(item, game=steps[item["input"]-1]["game"], number=steps[item["input"]-1]["number"])
                           for item in followups],
                modeled_continuations=len(proof["continued"]), outcomes=dict(outcomes),
                holding_possible=[(s["game"], s["number"], s["hold"]) for s in steps if s["hold"]],
                counts=dict(counts), distinctions=problems,
                diagrams=scores(diagrams), before=scores(before))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("selection", type=Path)
    parser.add_argument("cases", type=Path)
    parser.add_argument("proof", type=Path)
    args = parser.parse_args()
    proof = json.loads(args.proof.read_bytes())
    require(proof["source"] == sha256(args.cases.read_bytes()).hexdigest(), "Source digest mismatch")
    with gzip.open(args.cases) as rows:
        report = verify(list(map(json.loads, rows)), json.loads(args.selection.read_bytes()), proof)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
