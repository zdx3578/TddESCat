"""只读历史。重算局部 decision.edits 结果，不评价最终 decision.composed，再测 V22 对象通路的几项必要条件。"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np


def setup(root):
    for name, expected in {
        "v22_operational": "f91d65825ec8c6f198c5397fa53bc33045c4c02a0c681ed8b1db614bf87219d5",
        "v22_reader_check": "6aaff2312e61b51738c1e6e152dbfdccff923b7b0fd63b130ef2a026b8e564c3",
    }.items():
        assert sha256((root/"scripts"/(name+".py")).read_bytes()).hexdigest() == expected
    sys.path.insert(0, str(root))
    from scripts import v22_operational
    assert sha256((root/"tests/bench/v22_role_ablation.py").read_bytes()).hexdigest() == (
        "b803747dde5b7ed97425b3c7fb36d1613f72c57d68c700b0207bc61d55bae754")
    from tests.bench.v22_role_ablation import predict
    return v22_operational, predict


def unique_binding(frame, pattern):
    """与逐点查找相同，只在剩余位置已少时逐个验证。"""
    ys, xs = np.nonzero(frame == pattern[0][2])
    for dx, dy, color in pattern[1:]:
        inside = ((xs+dx >= 0) & (xs+dx < frame.shape[1]) &
                  (ys+dy >= 0) & (ys+dy < frame.shape[0]))
        xs, ys = xs[inside], ys[inside]
        keep = frame[ys+dy, xs+dx] == color
        xs, ys = xs[keep], ys[keep]
        if not len(xs):
            break
    return ((int(xs[0]), int(ys[0])) if len(xs) == 1 else None, len(xs))


def screen_sites(pattern, site):
    return [(site[0]+dx, site[1]+dy) for dx, dy, _ in pattern]


def inspect_before(checker, predict, memory, frame, menu, command, event, crosscheck):
    # 只读动作前。不给检查器提供被测动作的回执。一次只检查已发的动作类型。
    action = command[0]
    by_event = {row["event"]: row for row in memory}
    previous = by_event[event]["command"][0] if event in by_event else 0
    trials = []
    patterns = checker.members(memory, version=2)
    visible, mixed, same, fixed, translated, conflicts = (set() for _ in range(6))
    seen_answers = defaultdict(set)
    origins_count = Counter()
    for pattern, origins in patterns.items():
        fixed_origins = [site for site in origins if checker.match(frame, pattern, site)]
        if fixed_origins:
            bindings = fixed_origins
            origins_count["fixed"] += 1
        else:
            unique, number = unique_binding(frame, pattern)
            if crosscheck:
                assert unique == checker.unique_site(frame, pattern)
            if unique is None:
                origins_count["ambiguous" if number else "absent"] += 1
                continue
            bindings = [unique]
            origins_count["unique_translation"] += 1
        prior_values = tuple(color for _, _, color in pattern)
        answers, holds = set(), False
        examples = []
        for site in origins:
            sites = screen_sites(pattern, site)
            for sample in memory:
                if not checker.match(sample["prior"], pattern, site):
                    continue
                examples.append((sample, site))
                kind = sample["command"][0]
                if kind not in menu:
                    continue
                output = tuple(int(sample["after"][y, x]) for x, y in sites)
                if output == prior_values:
                    holds = True
                else:
                    answers.add((kind, output))
        has_type = any(kind == action for kind, _ in answers)
        if (holds and answers) or has_type:
            table = checker.response_frontier(pattern, examples, by_event)
            values = table[1]
            if holds and answers and None in values:
                origins_count["mixed_patterns_with_unresolved_rows"] += 1
        for site in bindings:
            points = screen_sites(pattern, site)
            visible.update(points)
            (fixed if fixed_origins else translated).update(points)
            if has_type:
                # 固定来源样本，查询历史真实命令。唯一平移的目的地不补例，故属诊断。
                result = predict(pattern, examples, table, command, site, previous)
                guess = result["answer"]
                if guess is not None and tuple(guess) != prior_values:
                    trials.append((holds, tuple(points), tuple(guess)))
                elif holds:
                    if guess is not None:
                        origins_count["query_hold"] += 1
                    else:
                        reason = "query_conflict" if result["conflict"] else "query_missing"
                        origins_count[reason] += 1
            if not (holds and answers):
                continue
            mixed.update(points)
            if None in values:
                conflicts.update(points)
            for kind, output in answers:
                if kind == action:
                    same.update(points)
                    seen_answers[tuple(points)].add(output)
    return visible, mixed, same, fixed, translated, seen_answers, origins_count, conflicts, trials


def delta(prior, after):
    ys, xs = np.nonzero(prior != after)
    return {(int(x), int(y), int(prior[y, x]), int(after[y, x])) for y, x in zip(ys, xs, strict=True)}


def blind_prediction(history, event, before):
    """仅将前两次同形同色的非空净差分再平移一次。完全不读本次命令及预测。"""
    if len(history) < 2:
        return None
    early, late = history[-2:]
    if late["event"] != event or late["before"] != early["event"]:
        return None
    left, right = early["delta"], late["delta"]
    if not left or len(left) != len(right):
        return None
    dx, dy = (min(right)[j]-min(left)[j] for j in (0, 1))
    def shift(edits):
        return {(x+dx, y+dy, a, b) for x, y, a, b in edits}
    if shift(left) != right:
        return None
    forecast = shift(right)
    if not all(0 <= x < before.shape[1] and 0 <= y < before.shape[0] and int(before[y, x]) == a
               for x, y, a, _ in forecast):
        return None
    return forecast


def replay_game(path, checker, predict, crosscheck):
    with gzip.open(path) as stream:
        log = list(map(json.loads, stream))
    memory = defaultdict(list)
    seen, previous, before = set(), None, None
    output, counts = [], Counter()
    experiments = defaultdict(lambda: defaultdict(list))
    for number in range(0, len(log), 3):
        launch, reply, receipt = log[number:number+3]
        assert (reply["kind"], receipt["kind"]) == ("receipt", "settlement")
        current = reply["value"]
        post = np.asarray(current["frame"][-1], dtype=np.uint8)
        if launch["kind"] == "reset":
            before, previous, seen = post, None, {post.tobytes()}
            prior, before_event = current, number
            continue
        assert launch["kind"] == "dispatch" and before is not None
        plan = launch["value"]
        decision = plan["decision"]
        command = tuple(plan["action"])
        kind, x, y = command
        observed_action = current["action_input"]
        assert list(command) == decision["command"] and kind == observed_action["id"]
        assert kind in prior["available_actions"]
        if kind == 6:
            assert (x, y) == (observed_action["data"]["x"], observed_action["data"]["y"])
        else:
            assert (x, y) == (-1, -1)
        step = launch["number"]
        progress = current["levels_completed"] > prior["levels_completed"]
        continuous = (kind != 7 and prior["levels_completed"] == current["levels_completed"]
                      and current["state"] == "NOT_FINISHED" and before.shape == post.shape)
        evidence = receipt["value"]["counts"]
        assert continuous == bool(evidence["continuous"])
        row = dict(step=step, command=command, route=decision["route"], continuous=int(continuous),
                   level=prior["levels_completed"], progress=int(progress), end=current["state"])
        output.append(row)
        if continuous:
            history = memory[prior["levels_completed"], before.shape]
            visible, mixed, same, fixed, translated, answers, stats, conflicts, trials = inspect_before(
                checker, predict, history, before, prior["available_actions"], command, before_event, crosscheck)
            counts.update(stats)
            blind = blind_prediction(history, before_event, before)
            # 精确过程重用途径同一画面、菜单和命令的最宽松匹配，不要求已在两个独立段出现。
            menu = tuple(sorted(prior["available_actions"]))
            same_frame = any(sample["menu"] == menu and np.array_equal(before, sample["prior"])
                             for sample in history)
            same_query = any(sample["menu"] == menu and sample["command"] == command and
                             np.array_equal(before, sample["prior"]) for sample in history)
            actual = delta(before, post)
            profile = (prior["levels_completed"], menu, before.shape, before.tobytes())
            ordered = tuple(np.asarray(window, dtype=np.uint8).tobytes() for window in current["frame"])
            experiments[profile][command].append((step, ordered))
            traces = checker.ordered_paths(dict(prior=before, after=post, frames=current["frame"]), 2)
            recovered = len(traces)-len(actual)
            assert recovered >= 0
            edits = set(map(tuple, decision["edits"]))
            target = set(map(tuple, decision["targets"]))
            paid = bool(target and plan["changed"])
            hit = paid and target <= actual
            assert len(actual) == evidence["actual"] and len(edits) == evidence["writes"]
            assert int(hit) == evidence.get("control_complete", 0)
            assert int(paid) == evidence.get("control_steps", 0)
            assert int(bool(actual) and actual == edits) == evidence["exact_nonempty"]
            changed = {edit[:2] for edit in actual}
            covered = set()
            for contrasted, label in [(True,"contrast"), (False,"no_hold")]:
                touched = set()
                issued = good = holds = 0
                for is_contrast, site_list, guess in trials:
                    if is_contrast != contrasted:
                        continue
                    issued += 1
                    observed = tuple(int(post[y, x]) for x, y in site_list)
                    if observed == guess:
                        touched.update(site_list)
                        good += 1
                    elif all(post[y, x] == before[y, x] for x, y in site_list):
                        holds += 1
                row[label+"_trials"] = issued
                row[label+"_matches"] = good
                row[label+"_false_hold"] = holds
                row[label+"_coverage"] = len(changed & touched)
                row[label+"_any"] = int(good > 0)
                row[label+"_available"] = int(issued > 0)
                row[label+"_all"] = int(good == issued > 0)
            for sites, values in answers.items():
                if tuple(int(post[y, x]) for x, y in sites) in values:
                    covered.update(sites)
            assert covered <= same <= mixed <= visible
            row.update(repeated_input=int(same_frame), repeated_query=int(same_query),
                       blind=int(blind is not None), blind_hit=int(blind == actual),
                       blind_same=int(blind == actual == edits), target_blind=int(hit and target <= (blind or set())),
                       blind_alone=int(blind == actual and actual != edits),
                       onetrace=int(len(actual)==1), restored=recovered, frames=len(current["frame"]),
                       edits_in_process=sum(len(stages[1]) for _, stages in traces), changes=len(actual), exact=int(bool(actual) and edits == actual),
                       paid=int(paid), hit=int(hit), target_size=len(target), predictions=len(edits),
                       correct_writes=len(actual & edits), missing=len(actual - edits),
                       extra=len(edits - actual), outside=len(actual - target),
                       seen=int(post.tobytes() in seen),
                       back=int(bool(actual) and previous is not None and np.array_equal(post, previous)),
                       visible=len(changed & visible), mixed=len(changed & mixed),
                       same=len(changed & same), supported=len(changed & covered),
                       fixed=len(changed & fixed), moved_only=len(changed & (translated - fixed)),
                       with_conflict=len(changed & conflicts),
                       has_visible=int(bool(visible)), has_mixed=int(bool(mixed)),
                       has_same=int(bool(same)))
            history.append(dict(event=number, before=before_event, command=command, prior=before, delta=actual, menu=menu,
                                after=post, frames=[np.asarray(f, dtype=np.uint8) for f in current["frame"]]))
            previous = before
        else:
            previous, seen = None, set()
        seen.add(post.tobytes())
        before, prior, before_event = post, current, number
    assert len(output) == 50 and [row["step"] for row in output] == list(range(1, 51))
    groups = []
    for commands in experiments.values():
        if len(commands) <= 1:
            continue
        sequences = {frames for samples in commands.values() for _, frames in samples}
        if len({frames[-1] for frames in sequences}) == 1:
            groups.append(dict(process_classes=len(sequences),
                               commands=[dict(command=cmd, steps=[step for step, _ in samples])
                                         for cmd, samples in sorted(commands.items())]))
    return output, counts, groups


def aggregate(rows):
    common = [r for r in rows if r["continuous"]]
    changed = [r for r in common if r["changes"]]
    hits = [r for r in common if r["hit"]]
    result = dict(commands=len(rows), progress=sum(r["progress"] for r in rows),
                  continuous=len(common), nonempty=len(changed), games_over=sum(r["end"]=="GAME_OVER" for r in rows))
    for key in ("changes", "exact", "correct_writes", "predictions", "missing", "extra", "paid", "hit",
                "has_visible", "has_mixed", "has_same", "visible", "mixed", "same", "supported",
                "fixed", "moved_only", "with_conflict", "back", "blind", "blind_hit", "blind_same", "target_blind", "blind_alone",
                "onetrace", "restored", "frames", "edits_in_process", "repeated_input", "repeated_query"):
        result[key] = sum(r[key] for r in common)
    for key in ("visible", "mixed", "same", "supported"):
        result[key+"_any"] = sum(bool(r[key]) for r in changed)
        result[key+"_full"] = sum(r[key] == r["changes"] for r in changed)
    for label in ("contrast","no_hold"):
        for measure in ("trials", "matches", "false_hold", "coverage", "any", "available", "all"):
            name = label+"_"+measure
            result[name] = sum(r[name] for r in common)
    result.update(restored_steps=sum(r["restored"]>0 for r in common),
                  steps_with_no_matching_input=sum(r["restored"]>0 and not r["repeated_query"] for r in common),
                  many_contrast_any=sum(bool(r["contrast_any"]) and r["changes"]>1 for r in common),
                  many_supported_any=sum(r["supported"]>0 and r["changes"]>1 for r in common),
                  restored_only=sum(r["restored"]>0 and not r["changes"] for r in common),
                  one_exact=sum(r["exact"] and r["onetrace"] for r in common),
                  one_shared=sum(r["blind_same"] and r["onetrace"] for r in common),
                  one_hit=sum(r["onetrace"] for r in hits),
                  hit_full=sum(r["exact"] for r in hits), hit_revisit=sum(r["seen"] for r in hits),
                  hit_back=sum(r["back"] for r in hits), hit_other_changes=sum(r["outside"]>0 for r in hits),
                  hit_local_size=sum(r["target_size"] for r in hits),
                  hit_actual_size=sum(r["changes"] for r in hits),
                  nonempty_revisit=sum(r["seen"] for r in changed))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("implementation", type=Path)
    parser.add_argument("--steps", type=Path)
    parser.add_argument("--crosscheck", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run without optimization so that all assertions are active.")
    root = args.implementation.resolve()
    checker, predict = setup(root)
    folder = root/"docs/changelog/2026-12-26-V21共同程序与参照系/多维偏序递归商算子实发/evidence/final"
    summary = json.loads((folder/"summary.json").read_bytes())
    by_game, patterns, shared_endpoints = {}, Counter(), {}
    for filename in sorted((folder/"public").glob("*.jsonl.gz")):
        name = filename.name.split(".")[0]
        assert sha256(filename.read_bytes()).hexdigest() == summary["captures"][name]
        by_game[name], stats, shared_endpoints[name] = replay_game(filename, checker, predict, args.crosscheck)
        patterns.update(stats)
    assert len(by_game) == len(summary["captures"]) == 25
    rows = [row for game in by_game.values() for row in game]
    overall = aggregate(rows)
    for key, source in [("commands","commands"), ("continuous","continuous"), ("nonempty","nonempty"),
                        ("changes","actual"), ("exact","exact_nonempty"), ("paid","control_steps"),
                        ("hit","control_complete"), ("predictions","writes"), ("correct_writes","hits")]:
        assert overall[key] == summary["counts"][source]
    results = dict(archive_sha256=sha256((folder/"summary.json").read_bytes()).hexdigest(), overall=overall,
                   patterns=patterns, shared_endpoints=shared_endpoints, cases={
                       game:dict(
                           progress=[r["step"] for r in records if r["progress"]],
                           immediate_return_on_hit=[r["step"] for r in records if r.get("hit") and r["back"]],
                           target_blind=[r["step"] for r in records if r.get("target_blind")],
                           only_process=[r["step"] for r in records if r.get("restored") and not r["changes"]],
                           example=next((r for r in records if r["progress"]), None),
                       ) for game, records in by_game.items()},
                   games={g:aggregate(v) for g,v in by_game.items()},
                   actions={f"ACTION{a}":aggregate([r for r in rows if r["command"][0]==a]) for a in range(1,8)},
                   windows={str(s):aggregate([r for r in rows if s-4<=r["step"]<=s]) for s in range(5,51,5)})
    if args.steps:
        args.steps.write_text(json.dumps(by_game, sort_keys=True, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(results, sort_keys=True, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
