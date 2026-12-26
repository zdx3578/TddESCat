"""只读复核真实商算子轨迹。仅使用公开事件和汇总，不依赖 SDK、学习器或运行器。"""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path


QUOTIENT_ROUTES = ("quotient_contrast", "quotient_experiment")
FIELDS = ("edits", "lifted", "invented", "eligible", "targets", "lift_targets")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unique_keys(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "duplicate JSON key")
    return result


def compare(actual, stored, label):
    # Counter.__eq__ silently equates absent and zero-valued keys.
    def encode(value):
        return json.dumps(value, sort_keys=True, allow_nan=False)
    check(encode(actual) == encode(stored), f"{label} mismatch")


def public_frame(reply, command):
    action, column, row = command
    expected = {"x": column, "y": row} if action == 6 else {}
    compare(reply["action_input"], {"id": action, "data": expected}, "public command echo")
    menu = reply["available_actions"]
    check(type(menu) is list and all(type(item) is int and 1 <= item <= 7 for item in menu)
          and len(menu) == len(set(menu)), "invalid public menu")
    status = reply["state"]
    check(status in ("NOT_FINISHED", "GAME_OVER", "WIN") and (menu or status != "NOT_FINISHED"),
          "unusable response")
    level = reply["levels_completed"]
    check(type(level) is int and level >= 0 and type(reply["full_reset"]) is bool, "invalid status")
    frames = reply["frame"]
    check(type(frames) is list and frames, "empty response")
    for frame in frames:
        check(len(frame) == 64 and all(len(line) == 64 for line in frame), "unbound public geometry")
        check(all(type(pixel) is int and 0 <= pixel <= 255 for line in frame for pixel in line),
              "bad pixel")
    return status, level, tuple(menu), bytes(pixel for line in frames[-1] for pixel in line)


def verify_issue(stamp, prior, sequence, boundary):
    decision = stamp["decision"]
    before = prior[3]
    check(stamp["input"] == sha256(before).hexdigest(), "stale input")
    compare(stamp["action"], decision["command"], "frozen action")
    for key in ("command", "base", *(("without_distinction",) if "without_distinction" in decision else ())):
        command = decision[key]
        check(type(command) is list and len(command) == 3 and all(type(value) is int for value in command),
              "invalid command")
        action, column, row = command
        check(action in prior[2], "illegal command")
        if action == 6:
            check(0 <= column < 64 and 0 <= row < 64 and divmod(row * 64 + column, 64) == (row, column),
                  "bad click mapping")
        else:
            check(column == row == -1, "coordinates on non-click")
    changed = decision["base"] != decision["command"]
    selected = decision["route"] in QUOTIENT_ROUTES
    check(stamp["changed"] is changed and decision["lift_decision"] is selected, "incorrect routing")
    check(type(decision["held"]) is bool and type(decision["authorized"]) is bool, "untyped authority")
    check(type(decision["candidates"]) is int and decision["candidates"] >= 1 + int(changed),
          "incomplete candidate set")
    refs = decision["witnesses"]
    check(type(refs) is list and len(refs) == len(set(refs))
          and all(type(ref) is str and ref.isdecimal() and str(int(ref)) == ref
                  and boundary <= int(ref) <= sequence for ref in refs), "dependency outside public prefix")
    claims = {}
    for field in FIELDS:
        occupied = set()
        check(type(decision[field]) is list, "missing claims")
        for edit in decision[field]:
            check(type(edit) is list and len(edit) == 4 and all(type(item) is int for item in edit),
                  "invalid write")
            column, row, old, new = edit
            address = row * 64 + column
            check(0 <= column < 64 and 0 <= row < 64 and address not in occupied
                  and old == before[address] and 0 <= new <= 255 and old != new, "unbound write")
            occupied.add(address)
        claims[field] = frozenset(map(tuple, decision[field]))
    check(all(claims[name] <= claims["edits"] for name in FIELDS[1:]), "unsupported claim")
    witnesses = decision.get("distinctions", [])
    check(type(witnesses) is list and len(witnesses) <= 1, "duplicate click evidence")
    if "composed" in decision:
        composed = decision["composed"]
        check(len(composed) == len({tuple(edit[:2]) for edit in composed}), "duplicate combined edit")
        for column, row, old, new in composed:
            check(0 <= column < 64 and 0 <= row < 64 and before[row * 64 + column] == old
                  and 0 <= new <= 255 and new != old, "invalid generated endpoint")
        check(claims["lift_targets"] <= set(map(tuple, composed)), "withdrawn control target")
        check(stamp["action"][0] != 7 or not composed, "generated edit on isolated action")
        check(len(decision["rejected"]) <= 1, "multiple winners")
        for conflict in decision["rejected"]:
            check(not selected and conflict["proposal"] != stamp["action"]
                  and conflict["proposal"][0] in prior[2], "rejected proposal issued")
            check(conflict["missing"] and set(map(tuple, conflict["missing"])) <=
                  set(map(tuple, conflict["targets"])), "missing composition obstruction")
    check(not decision["held"] or not claims["edits"], "write on held endpoint")
    if selected:
        check(changed and claims["lift_targets"] == claims["targets"] and
              bool(claims["targets"]) and claims["targets"] <= claims["eligible"], "unbound promoted goal")
    else:
        check(not claims["lift_targets"], "spurious promoted goal")
        expected = "isolated" if stamp["action"][0] == 7 else "adjacent" if changed else "coverage"
        check(decision["route"] == expected, "unrecognized route")
    if stamp["action"][0] == 7:
        check(not any(claims.values()) and not refs and not decision["held"] and not changed
              and not decision["authorized"] and decision["candidates"] == 1
              and not decision["signatures"] and not decision["learned_hold"], "ACTION7 was not isolated")
    return claims


def measure(stamp, claims, prior, after, continuous):
    chosen = stamp["decision"]
    counts = Counter(commands=1, changed=int(stamp["changed"]), lift_decisions=int(chosen["lift_decision"]),
                     isolated=int(stamp["action"][0] == 7), continuous=int(continuous))
    if not continuous:
        return counts, set()
    before, final = prior[3], after[3]
    truth = {(index % 64, index // 64, before[index], actual) for index, actual in enumerate(final)
             if before[index] != actual}
    edits, additions, invented = (claims[name] for name in ("edits", "lifted", "invented"))
    def hits(rows):
        return sum(final[row * 64 + column] == new for column, row, _, new in rows)
    written, correct = len(edits), hits(edits)
    complete = bool(truth) and len(truth) == correct == written
    old = edits.difference(additions)
    previous_complete = bool(truth) and len(truth) == len(old) == hits(old)
    supported = invented.intersection(claims["lift_targets"])
    new_supported = invented.intersection(additions)
    counts.update(nonempty=int(bool(truth)), actual=len(truth), writes=written, hits=correct,
                  wrong=written - correct, missed=len(truth) - correct, exact_nonempty=int(complete),
                  false_empty=int(not truth and bool(written)), held=int(chosen["held"]),
                  correct_holds=int(chosen["held"] and not truth), unknown=int(not written and not chosen["held"]),
                  lifted_steps=int(bool(additions)), lifted_writes=len(additions), lifted_hits=hits(additions),
                  lifted_wrong=len(additions) - hits(additions),
                  lifted_clean=int(bool(additions) and hits(additions) == len(additions)),
                  gained=int(complete and not previous_complete), lost=int(previous_complete and not complete),
                  invented_issued=int(bool(invented)), invented_writes=len(invented), invented_hits=hits(invented),
                  invented_new=len(new_supported), invented_new_hits=hits(new_supported),
                  invented_control=int(bool(supported)), invented_control_targets=len(supported),
                  invented_control_hits=hits(supported))
    for prefix, goals in (("control", claims["targets"]), ("lift_control", claims["lift_targets"])):
        if stamp["changed"] and goals:
            counts[prefix + "_steps"] = 1
            counts[prefix + "_targets"] = len(goals)
            counts[prefix + "_hits"] = hits(goals)
            counts[prefix + "_complete"] = int(goals <= truth)
    return counts, truth


def events(path):
    last = 0
    with gzip.open(path, "rb") as stream:
        for raw in stream:
            check(raw.endswith(b"\n"), "truncated record")
            row = json.loads(raw, object_pairs_hook=unique_keys)
            check(type(row["time_ns"]) is int and row["time_ns"] > last, "non-increasing ledger time")
            check(type(row["number"]) is int and type(row["value"]) is dict, "malformed event")
            last = row["time_ns"]
            yield row


def summarize_targets(records):
    """Count repetitions per game and level, both with and without exact visible screens."""
    result = {}
    for group in ("all", *QUOTIENT_ROUTES):
        selected = [row for row in records if group == "all" or row["route"] == group]
        if not selected:
            result[group] = {"steps": 0}
            continue
        seen, bound, screens = set(), set(), set()
        counts = Counter()
        for row in selected:
            key = (row["game"], row["level"], row["targets"])
            fixed = (*key, row["command"])
            observed = (*fixed, row["input"])
            counts.update(steps=1, complete=int(row["complete"]), targets=len(row["targets"]),
                          hits=row["hits"], repeated_targets=int(key in seen),
                          repeated_command_targets=int(fixed in bound), repeated_screen_bindings=int(observed in screens),
                          first_command_targets_complete=int(fixed not in bound and row["complete"]),
                          lifted_target_steps=int(bool(row["added_goals"])), lifted_targets=row["added_goals"],
                          lifted_target_hits=row["added_hits"],
                          invented_targets=row["invented"], invented_hits=row["invented_hits"])
            seen.add(key)
            bound.add(fixed)
            screens.add(observed)
        counts.update(distinct_targets=len(seen), distinct_command_targets=len(bound),
                      distinct_screen_bindings=len(screens))
        result[group] = counts
    return result


def action_counts():
    return {f"ACTION{action}": Counter() for action in range(1, 8)}


def feedback(start, counts, counters, routes, trace):
    # Summaries are retrospective only. No information goes back to the solver.
    return dict(start=start, end=start + 4, counts=counts, counters=counters, routes=routes, evidence=trace)


def verify_distinction(decision, claims, prior, history, witness):
    """Re-read both earlier clicks and the current binding, using only the public prefix."""
    def reading(command, image):
        action, column, row = command
        horizontal, vertical = witness["offset"]
        column += horizontal
        row += vertical
        check(action == 6 and 0 <= column < 64 and 0 <= row < 64, "invalid learned click offset")
        return image[64 * row + column]

    target = tuple(witness["target"])
    check(target in claims["eligible"] & claims["invented"] and
          list(target[:2]) == decision["command"][1:], "unissued click claim")
    check(witness["support"] >= 2 and witness["reading"] != witness["alternate"]
          and reading(decision["command"], prior[3]) == witness["reading"], "unsupported test")
    for field, colour, answer in (("source", witness["reading"], target[3]),
                                  ("obstruction", witness["alternate"], witness["opposite"])):
        event = witness[field]
        check(event in history and event in decision["witnesses"], "missing prior click witness")
        command, image, outcome = history[event]
        position = command[2] * 64 + command[1]
        actual = 256 if outcome[position] == image[position] else outcome[position]
        check(reading(command, image) == colour and actual == answer, "wrong historical response")
    check(target[3] != witness["opposite"], "identical response after removing the distinction")


def inspect_game(game, path, versions, changed_goals):
    source = events(path)
    totals, counters, routes = Counter(), Counter(), Counter()
    by_action = action_counts()
    windows = []
    part, work, routing, trace = Counter(), Counter(), Counter(), Counter()
    step, sequence, boundary = 0, 0, 0
    prior = None
    history = {}

    def take(kind):
        event = next(source, None)
        check(event and event["kind"] == kind and event["number"] == step,
              f"{game} step {step} expected {kind}")
        return event["value"]

    while step < 50:
        opening = prior is None or prior[0] != "NOT_FINISHED"
        if opening:
            compare(take("reset"), {"initial": prior is None}, "reset origin")
            sequence = 0
            history.clear()
            command = (0, -1, -1)
            totals["resets"] += 1
            part["resets"] += 1
        else:
            step += 1
            stamp = take("dispatch")
            decision = stamp["decision"]
            claims = verify_issue(stamp, prior, sequence, boundary)
            for witness in decision.get("distinctions", []):
                verify_distinction(decision, claims, prior, history, witness)
                trace["click_distinctions"] += 1
            command = tuple(stamp["action"])
            versions.add(tuple(decision["versions"]))
            route = decision["route"]
            routes[route] += 1
            routing[route] += 1
            trace["witness_references"] += len(decision["witnesses"])
            for conflict in decision.get("rejected", []):
                trace["rejected_commands"] += 1
                trace["rejected_missing"] += len(conflict["missing"])
            trace["post_boundary_first_commands"] += int(sequence == boundary)
        receipt = take("receipt")
        after = public_frame(receipt, command)
        sequence += 1
        aligned = bool(1 <= command[0] <= 6 and not receipt["full_reset"]
                       and after[0] == "NOT_FINISHED" and after[:2] == prior[:2])
        if not aligned:
            boundary = sequence
            history.clear()
        elif command[0] == 6:
            history[str(sequence)] = command, prior[3], after[3]
        if opening:
            check(after[0] == "NOT_FINISHED", "unplayable reset")
            counts = Counter()
        else:
            counts, truth = measure(stamp, claims, prior, after, aligned)
            by_action["ACTION" + str(command[0])].update(counts)
            if aligned:
                if "composed" in decision:
                    final = set(map(tuple, decision["composed"]))
                    trace.update(composed_writes=len(final), composed_hits=len(final & truth),
                                 composed_nonempty_correct=int(bool(truth) and truth == final),
                                 composed_false_empty=int(not truth and bool(final)))
                for witness in decision.get("distinctions", []):
                    target = tuple(witness["target"])
                    if target in claims["lift_targets"]:
                        trace["click_distinction_goals"] += 1
                        trace["click_distinction_hits"] += int(target in truth)
                        trace["click_rank_changed"] += int(decision["without_distinction"] != decision["command"])
                authorized = decision["authorized"]
                trace.update(whole_enabled=int(authorized), whole_correct=int(authorized and claims["edits"] == truth),
                             enabled_hold=int(authorized and decision["held"]),
                             eligible_steps=int(bool(claims["eligible"])),
                             eligible_writes=len(claims["eligible"]),
                             eligible_hits=len(claims["eligible"] & truth),
                             eligible_new=len(claims["eligible"] & claims["lifted"]),
                             explicit_member_holds=decision["learned_hold"])
                if claims["targets"] and not stamp["changed"]:
                    trace.update(unchanged_target_steps=1,
                                 unchanged_target_complete=int(claims["targets"] <= truth))
                if claims["lift_targets"]:
                    goals = claims["lift_targets"]
                    invented = goals & claims["invented"]
                    added = goals & claims["lifted"]
                    changed_goals.append(dict(game=game, level=prior[1], step=step, route=route, command=command,
                                              base=tuple(decision["base"]), input=stamp["input"],
                                              targets=tuple(sorted(goals)), complete=goals <= truth,
                                              hits=len(goals & truth), added_goals=len(added),
                                              added_hits=len(added & truth), invented=len(invented),
                                              invented_hits=len(invented & truth)))
            else:
                reason = ("isolated" if command[0] == 7 else "reset" if receipt["full_reset"]
                          else "terminal" if after[0] != "NOT_FINISHED" else "progress")
                trace["excluded_" + reason] += 1
        settlement = take("settlement")
        check(settlement["aligned"] is aligned, "misclassified continuity")
        compare(counts, settlement["counts"], f"{game} step {step}")
        delta = settlement["counters"]
        check(type(delta) is dict and all(type(value) is int and value >= 0 for value in delta.values()),
              "invalid work counters")
        check(aligned or not any(delta.values()), "learning on an isolated transition")
        check(delta.get("failures", 0) <= delta.get("native_calls", 0), "unaccounted native failures")
        totals.update(counts)
        counters.update(delta)
        part.update(counts)
        work.update(delta)
        if not opening and step % 5 == 0:
            check(part["commands"] == 5, "short diagnostic window")
            windows.append(feedback(step - 4, part, work, routing, trace))
            part, work, routing, trace = Counter(), Counter(), Counter(), Counter()
        prior = after
    check(next(source, None) is None, "trailing record")
    check(len(windows) == 10 and totals["commands"] == 50, "incomplete game")
    return dict(counts=totals, counters=counters, routes=routes, actions=by_action), windows


def verify_metrics(counts, metrics):
    for label, key in (("实际非重置动作", "commands"), ("连续可比动作", "continuous"), ("隔离第七动作", "isolated"),
                       ("无预测步", "unknown"), ("空步误写次数", "false_empty"), ("实际命令异于基线次数", "changed"),
                       ("商算子改选次数", "lift_decisions"), ("同命令删除提升写入后可归因的非空整步新增", "gained"),
                       ("同命令删除提升写入后可归因的非空整步损失", "lost")):
        compare(counts[key], metrics[label], label)
    for label, top, bottom in (("写入精确率", "hits", "writes"), ("变化捕获率", "hits", "actual"),
                               ("非空整步全对率", "exact_nonempty", "nonempty"),
                               ("商算子写入精确率", "lifted_hits", "lifted_writes"),
                               ("改选目标全部命中率", "control_complete", "control_steps"),
                               ("商算子改选目标全部命中率", "lift_control_complete", "lift_control_steps")):
        compare(counts[top] / counts[bottom] if counts[bottom] else None, metrics[label], label)


def audit(root):
    manifest = (root / "summary.json").read_bytes()
    summary = json.loads(manifest, object_pairs_hook=unique_keys)
    check(summary["mode"] == "live" and summary["complete"] is True, "incomplete physical run")
    files = {file.name.removesuffix(".jsonl.gz"): file for file in (root / "public").glob("*.jsonl.gz")}
    check(len(files) == 25 and files.keys() == summary["captures"].keys() == summary["by_game"].keys(),
          "incomplete or extra traces")
    all_counts, all_counters, all_routes, evidence = Counter(), Counter(), Counter(), Counter()
    actions = action_counts()
    windows, versions, goals = {}, set(), []
    for game, path in sorted(files.items()):
        check(sha256(path.read_bytes()).hexdigest() == summary["captures"][game], f"{game} capture drift")
        records, windows[game] = inspect_game(game, path, versions, goals)
        compare(records, summary["by_game"][game], game)
        for window in windows[game]:
            all_counts.update(window["counts"])
            all_counters.update(window["counters"])
            all_routes.update(window["routes"])
            evidence.update(window["evidence"])
        for action, counts in records["actions"].items():
            actions[action].update(counts)
    check(len(versions) == 1 and all_counts["commands"] == 1250, "inconsistent build or action count")
    compare(all_counts, summary["counts"], "counts")
    compare(all_counters, summary["counters"], "work counters")
    compare(actions, summary["actions"], "actions")
    verify_metrics(all_counts, summary["metrics"])
    check(len(goals) == all_counts["lift_control_steps"], "missing routed targets")
    return dict(summary_sha256=sha256(manifest).hexdigest(), verified=True, counts=all_counts,
                native_versions=sorted(versions), counters=all_counters, routes=all_routes, evidence=evidence,
                actions=actions, quotient_goals=summarize_targets(goals), control_events=goals,
                windows=sum(len(batch) for batch in windows.values()), five_command_windows=windows,
                limits=[
                    "逐格真值、公开命令回显、前缀依赖时序及签发记录可复核。计算量按结算记录加总。",
                    "每五个非重置动作构成一个回顾窗口。重置归入后继窗口。",
                    "对照与探索按签发路由分列。未保存全部对手预测，无法据此独立证明对手反证或独有因果。",
                    "重复目标按同游戏、同进度、同整组目标统计，另列同命令及同画面的重复绑定。",
                    "发明读数支持表示参与预测，因果必要性仍需独立删项试验。商新增指同一命令的新增格。",
                ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("live", type=Path)
    print(json.dumps(audit(parser.parse_args().live), ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False))
