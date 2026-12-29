"""Two independent executions of each precommitted generated contrast.

Share an existing raw capture only for the same game, complete prefix, and
both complete commands. Keep the denominators of the older goal trials intact.
"""
from collections import Counter, defaultdict
from contextlib import ExitStack
from math import ceil
from random import Random

import numpy as np

from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_generated_comparisons import by_prefix, control, inverse
from scripts.v22_operational import digest, legal, require


def requests(history, plans, legacy):
    """Rebuild the sparse schedule without looking at any target response."""
    commands = {x["command"]: i for i, x in enumerate(history)}
    slots = {(x["index"], x["prefix"], tuple(x["selected"]), tuple(x["alternative"])): i
             for i, x in enumerate(legacy)}
    require(len(commands) == len(history) and len(slots) == len(legacy), "ambiguous paired history")
    output, used = [], set()
    for p in plans:
        i = commands.get(p["command"])
        require(i and i not in used and p["id"] == digest({k: v for k, v in p.items() if k != "id"}),
                "duplicate or mutated generated pair")
        used.add(i)
        step, initial = history[i], history[i-1]["response"]
        image = np.asarray(initial["frame"][-1], dtype=np.uint8)
        require(p["before"] == history[i-1]["event"] and p["prefix"] == step["prefix"]
                and p["step"] == step["step"] and p["decision_sha256"] == step["decision"]
                and p["selected"] == list(step["action"]) and type(p["served"]) is bool
                and all(c[0] in range(1, 7) and legal(c, image, initial["available_actions"])
                        for c in (p["selected"], p["alternative"], p["without"])), "unbound intervention")
        same = p["selected"] == p["alternative"]
        unchanged = p["selected"] == p["without"]
        mode = ("replicated" if same else "retained") if unchanged else ("changed" if p["served"] else "indirect")
        arm = p["generated_arm"]
        require(p["mode"] == mode and arm in ("selected", "alternative") and
                (not p["served"] or arm == "selected") and
                (arm != "selected" or p["alternative"] == p["without"]) and
                (not same or unchanged and arm == "selected" and not p["separates"] and
                 p["predicted"]["selected"] == p["predicted"]["alternative"]),
                "unreproducible retained comparison")
        if p.get("companion"):
            require(p["kind"] == "experiment" and mode == "replicated" and p["served"],
                    "companion intervention claimed a directional comparison")
        require(set(p["predicted"]) == {"selected", "alternative"}, "partial projected frame")
        for changes in p["predicted"].values():
            last = (-1, -1)
            for x, y, value in changes:
                require(all(type(q) is int for q in (x, y, value)) and (y, x) > last
                        and 0 <= x < image.shape[1] and 0 <= y < image.shape[0]
                        and 0 <= value <= 255 and value != image[y, x], "invalid frozen image edit")
                last = y, x
        seen = set()
        for x, y, value, *_ in p["goals"] + p["holds"]:
            require(0 <= x < image.shape[1] and 0 <= y < image.shape[0] and image[y, x] == value
                    and (x, y) not in seen, "stale or overlapping protected target")
            seen.add((x, y))
        require(p["goals"] and p["separates"] is any(a != b for x, y, old, a, b in p["goals"]),
                "missing proposed directional difference")
        slot = slots.get((i, p["prefix"], tuple(p["selected"]), tuple(p["alternative"])))
        output.append(dict(plan=p, index=i, reuse=slot))
    return output


def compare_case(game, plan, initial, arms, replies, reproduced):
    labels = ("selected", "alternative")
    a, b = (arms[k] for k in labels)
    require(a["guid"] and b["guid"] and a["guid"] != b["guid"] and a["card"] and b["card"]
            and a["card"] != b["card"], "non-independent generated comparison")
    comparable = all(arms[k]["status"] == "aligned" for k in labels)
    eligible = sum(1 <= a <= 5 for a in initial["available_actions"])
    if 6 in initial["available_actions"]:
        eligible += int(np.size(initial["frame"][-1]))
    measured = len({tuple(plan[k]) for k in labels if arms[k]["status"] == "aligned"})
    scores = dict(id=plan["id"], game=game, step=plan["step"], prefix=plan["prefix"], kind=plan["kind"],
                  family=plan["family"], selected=plan["selected"], alternative=plan["alternative"],
                  comparable=comparable, reproduced=reproduced, separates=plan["separates"],
                  mode=plan["mode"], generated_arm=plan["generated_arm"], served=plan["served"],
                  signature=digest([plan["goals"], plan["holds"]]), replicated=None,
                  arm_status=[arms[k]["status"] for k in labels], inverse=None,
                  eligible=eligible, measured=measured, untested=eligible-measured,
                  members=len(plan["goals"]), protected=len(plan["holds"]), guard_visits=None,
                  proposal_matches=plan["proposal_matches"],
                  progress=[None if replies[k] is None else
                            replies[k]["levels_completed"]-initial["levels_completed"] for k in labels],
                  states=[None if replies[k] is None else replies[k]["state"] for k in labels],
                  observed=None, joint=None, reversed=None, safe=None, damage=None, outside=None,
                  bounded=None, pure=None, exact=None, errors=None, own_goal=None)
    if plan.get("companion"):
        scores["companion"] = True
    if not comparable:
        return scores
    original = np.asarray(initial["frame"][-1], dtype=np.uint8)
    targets = {(x, y) for x, y, *_ in plan["goals"]}
    writes = {(x, y) for edits in plan["predicted"].values() for x, y, _ in edits}
    expected = [[g[i] for g in plan["goals"]] for i in (3, 4)]
    observed, damage, outside, errors, changed = [], [], [], [], set()
    for k in labels:
        reply = replies[k]
        frames = reply["frame"]
        require(reply["state"] == "NOT_FINISHED" and not reply["full_reset"]
                and reply["levels_completed"] == initial["levels_completed"]
                and all(np.shape(f) == original.shape for f in frames), "crossed control boundary")
        image = np.asarray(frames[-1], dtype=np.uint8)
        observed.append([int(image[y, x]) for x, y, *_ in plan["goals"]])
        damage.append([[i, x, y, value, frame[y][x]] for i, frame in enumerate(frames, 1)
                       for x, y, value in plan["holds"] if frame[y][x] != value])
        delta = {(int(x), int(y)) for y, x in zip(*np.where(original != image), strict=True)}
        outside.append(len(delta-targets))
        changed.update(delta)
        predicted = original.copy()
        for x, y, colour in plan["predicted"][k]:
            predicted[y, x] = colour
        errors.append(int(np.count_nonzero(predicted != image)))
    scores.update(observed=observed, joint=observed == expected, inverse=inverse(plan, observed, damage),
                  guard_visits=[len(replies[k]["frame"])*len(plan["holds"]) for k in labels],
                  reversed=plan["separates"] and observed == expected[::-1],
                  safe=not any(damage), damage=damage, outside=outside, pure=not any(outside),
                  errors=errors, exact=not any(errors), bounded=changed <= writes,
                  replicated=(replies["selected"] == replies["alternative"]
                              if plan["mode"] == "replicated" else None),
                  own_goal=[r == expected[labels.index(plan["generated_arm"])] for r in observed])
    return scores


def run(bundle, root, game, history, plans):
    """Collect only missing arm pairs after the entire batch has been sealed."""
    from scripts.v22_forks import capture_arm, official, read, read_arm

    old = root/"scheduled.json"
    old_seal = file_digest(old)
    tasks = requests(history, plans, read(old))
    target = root/"generated"
    target.mkdir()
    schedule = target/"scheduled.json"
    save(schedule, tasks)
    seal = file_digest(schedule)
    report = dict(game=game, seal=seal, legacy=old_seal, cases=[], receipts=[])
    save(target/"start.json", report)
    with ExitStack() as stack:
        endpoints = {}
        fresh = any(task["reuse"] is None for task in tasks)
        if fresh:
            for key in ("selected", "alternative"):
                folder = target/key
                folder.mkdir()
                endpoints[key] = stack.enter_context(official(bundle, folder))
        for n, task in enumerate(tasks):
            i, slot, plan = task["index"], task["reuse"], task["plan"]
            require(file_digest(schedule) == seal and file_digest(old) == old_seal, "generated schedule changed")
            evidence, replies = {}, {}
            for key in ("selected", "alternative"):
                if slot is None:
                    wire = target/key/(str(n)+".jsonl.gz")
                    capture_arm(endpoints[key], game, history[:i], plan[key], wire, seal)
                else:
                    wire = root/key/(str(slot)+".jsonl.gz")
                evidence[key], replies[key] = read_arm(game, history[:i], plan[key], wire,
                                                        seal if slot is None else old_seal)
            reproduced = replies["selected"] == history[i]["response"]
            report["cases"].append(compare_case(game, plan, history[i-1]["response"], evidence, replies, reproduced))
            report["receipts"].append(dict(index=n, reuse=slot, arms=evidence))
            save(target/"progress.json", report)
    save(target/"control-evidence.json", by_prefix(report))
    save(target/"summary.json", report)
    return report


def review(root, game, history, plans, legacy, identities):
    """Recompute every comparison and guard, rereading the original signed wire."""
    from scripts.v22_forks import read, read_arm

    target = root/"generated"
    tasks = requests(history, plans, legacy)
    require(tasks == read(target/"scheduled.json"), "generated pair schedule differs")
    old_seal, seal = file_digest(root/"scheduled.json"), file_digest(target/"scheduled.json")
    expected = dict(game=game, seal=seal, legacy=old_seal, cases=[], receipts=[])
    require(expected == read(target/"start.json"), "outcome present before observation")
    names = {str(i)+".jsonl.gz" for i, task in enumerate(tasks) if task["reuse"] is None}
    for key in ("selected", "alternative"):
        require(names == {p.name for p in (target/key).glob("*.jsonl.gz")}, "missing or extra arm")
    for n, task in enumerate(tasks):
        i, slot, plan = task["index"], task["reuse"], task["plan"]
        evidence, replies = {}, {}
        for key in ("selected", "alternative"):
            folder, number, signature = (target, n, seal) if slot is None else (root, slot, old_seal)
            wire = folder/key/(str(number)+".jsonl.gz")
            require(wire.resolve(strict=True).is_relative_to(folder.resolve()), "unbound wire")
            evidence[key], replies[key] = read_arm(game, history[:i], plan[key], wire, signature)
            for field in ("guid", "card"):
                tag = field, evidence[key][field]
                require(tag[1] and (tag in identities) == (slot is not None), "changed reuse or duplicate arm")
                identities.add(tag)
        reproduced = replies["selected"] == history[i]["response"]
        expected["cases"].append(compare_case(game, plan, history[i-1]["response"], evidence, replies, reproduced))
        expected["receipts"].append(dict(index=n, reuse=slot, arms=evidence))
    require(by_prefix(expected) == read(target/"control-evidence.json"), "inconsistent paired inverse or coverage")
    require(expected == read(target/"summary.json") and (not tasks or expected == read(target/"progress.json")),
            "unverified control claim")
    return expected


def _metrics(samples):
    counts = Counter(planned=len(samples))
    for row in samples:
        counts.update(eligible=row["eligible"], measured=row["measured"], untested=row["untested"],
                      served=int(row["served"]), companions=int(row.get("companion", False)), reproduced=int(row["reproduced"] is True),
                      members=row["members"], protected=row["protected"],
                      proposal_matches=int(row["proposal_matches"]))
        for name, progress in zip(("selected", "alternative"), row["progress"], strict=True):
            if progress is not None:
                counts[name+"_level_reads"] += 1
                counts[name+"_levels"] += progress
        if not row["comparable"]:
            continue
        if row["inverse"] is not None:
            for role in ("target", "protected"):
                entry = row["inverse"][row["generated_arm"]][role]
                if entry is not None:
                    counts[role+"_reachable"] += int(bool(entry["preimage"]))
                    counts[role+"_unreachable"] += int(entry["unreachable"] > 0)
                    counts[role+"_conflict"] += int(bool(entry["conflict"]))
        for field in ("comparable", "joint", "separates", "reversed"):
            counts[field] += int(row[field])
        counts.update(paid_change=int(row["mode"] == "changed" and row["served"] and row["reproduced"] is True),
                      directional=int(row["separates"] and row["joint"]),
                      replicated=int(row["replicated"] is True),
                      selected_only=int(row["own_goal"] == [True, False]),
                      alternative_only=int(row["own_goal"] == [False, True]),
                      damaged=int(not row["safe"]), damage=sum(map(len, row["damage"])),
                      outside=sum(row["outside"]), errors=sum(row["errors"]))
        counts.update(guard_visits=sum(row["guard_visits"]), guarded=int(bool(row["protected"])),
                      joint_safe=int(bool(row["protected"]) and row["joint"] and row["safe"]),
                      joint_no_guard=int(not row["protected"] and row["joint"]))
        for i, arm in enumerate(("selected", "alternative")):
            counts[arm+"_outside"] += row["outside"][i]
            counts[arm+"_errors"] += row["errors"][i]
            counts[arm+"_exact"] += int(not row["errors"][i])
            counts[arm+"_goal"] += int(row["own_goal"][i])
            counts[arm+"_damage"] += len(row["damage"][i])
        for field in ("bounded", "exact", "pure"):
            counts["joint_"+field] += int(row["joint"] and row[field])
    return counts


def statistics(reports, options):
    cases = [x for report in reports for x in report["cases"]]
    receipts = [x for report in reports for x in report["receipts"]]
    require(len(cases) == len(receipts) == len({(x["game"], x["prefix"]) for x in cases}),
            "repeated or unpaired payment")
    by_game = defaultdict(list)
    by_role = defaultdict(list)
    coordinates = defaultdict(list)
    for x in cases:
        by_game[x["game"]].append(x)
        if x["selected"][0] == 6:
            coordinates[tuple(x["selected"])].append(x)
        if x["comparable"] and x["separates"]:
            by_role[x["game"], x["family"], x["signature"], x["mode"],
                    tuple(x["selected"]), tuple(x["alternative"])].append(x)
    repeats = [r for r in by_role.values() if len(r) > 1]
    game_scores = {r["game"]: _metrics(by_game[r["game"]]) for r in reports}
    clusters = [r for r in game_scores.values() if r["separates"]]
    intervals = []
    seed = options["bootstrap_seed"]
    # Keep all actions in one prefix, and all prefixes in a game, together.
    if len(clusters) > 1:
        rng = Random(seed)
        for _ in range(options["bootstrap_replicates"]):
            sample = rng.choices(clusters, k=len(clusters))
            intervals.append(sum(r["directional"]-r["reversed"] for r in sample)/sum(r["separates"] for r in sample))
        intervals.sort()
    modes = ("changed", "retained", "replicated", "indirect")
    kinds = ("experiment", "prepare", "continue")
    require(all(c["kind"] in kinds and c["mode"] in modes for c in cases), "unattributed intervention")
    counted = _metrics(cases)
    return dict(counts=counted, reuse=sum(r["reuse"] is not None for r in receipts),
                exercised=any(c["comparable"] and c["mode"] != "replicated" for c in cases),
                extra_arms=2*sum(r["reuse"] is None for r in receipts), by_game=game_scores,
                by_action={i: _metrics([x for x in cases if x["selected"][0] == i]) for i in range(1, 8)},
                by_mode={k: _metrics([x for x in cases if x["mode"] == k]) for k in modes},
                by_kind={k: _metrics([x for x in cases if x["kind"] == k]) for k in kinds},
                by_kind_mode={k: {m: _metrics([x for x in cases if x["kind"] == k and x["mode"] == m])
                                   for m in modes} for k in kinds},
                coordinates=[dict(command=list(c), counts=_metrics(group)) for c, group in sorted(coordinates.items())],
                control=control(cases, options),
                repeated_scopes=len(repeats), stable_scopes=sum(all(x["joint"] for x in r) for r in repeats),
                paired_games=len(clusters), seed=seed, replicates=len(intervals), unit="game",
                direction_interval95=[intervals[ceil(q*len(intervals))-1] for q in (.025, .975)] if intervals else None,
                causal_credit=False)
