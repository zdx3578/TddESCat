"""从已归档的公开轨迹复查用途区别、训练前缀和五步诊断，不连接游戏或模型。"""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import json
import runpy
import sys


def frame_of(reply):
    return bytes(value for line in reply["frame"][-1] for value in line)


def samples(path, events):
    ledger = events(path)
    previous = None
    segment = 0
    for issue in ledger:
        receipt = next(ledger)["value"]
        aligned = next(ledger)["value"]["aligned"]
        after = frame_of(receipt)
        if issue["kind"] != "dispatch" or not aligned:
            segment += 1
            previous = None
        else:
            command = tuple(issue["value"]["action"])
            edits = tuple((index % 64, index // 64, old, new)
                          for index, (old, new) in enumerate(zip(before, after)) if old != new)
            original = {tuple(edit) for edit in issue["value"]["decision"]["edits"]}
            yield (issue["number"], (segment, progress, menu), before, command,
                   previous, edits, original == set(edits))
            previous = command[0], edits, len(receipt["frame"])
        before = after
        progress = receipt["levels_completed"]
        menu = tuple(sorted(receipt["available_actions"]))


def incremental_gain(group, answer, indices):
    """只访问新行与既有计数。返回被新读数区分的异答对数和同答对数。"""
    total, by_answer, by_reading, by_joint = 0, Counter(), Counter(), Counter()
    conflict_gain = agreement_loss = 0
    for _, readings, edits in group:
        if readings is None:
            continue
        label = answer(edits)
        values = tuple(readings[index] for index in indices)
        joint = values, label
        conflict_gain += (total - by_answer[label]) - (by_reading[values] - by_joint[joint])
        agreement_loss += by_answer[label] - by_joint[joint]
        total += 1
        by_answer[label] += 1
        by_reading[values] += 1
        by_joint[joint] += 1
    return conflict_gain, agreement_loss


def contrasts(records):
    """每款游戏只在同一连续片段、同一进度和菜单内配对。"""
    names = ("previous_action", "previous_size", "previous_nonempty", "previous_frames")
    statistics = {}
    examples = []
    for title, answer in (("endpoint", tuple), ("has_change", bool)):
        repeated = []
        pairs = []
        distinct = 0
        for game, rows in records.items():
            classes = defaultdict(list)
            for step, domain, before, command, previous, edits, _ in rows:
                readings = None if previous is None else (
                    previous[0], len(previous[1]), bool(previous[1]), previous[2])
                classes[domain, before, command].append((step, readings, edits))
            distinct += len(classes)
            for (_, _, command), group in classes.items():
                if len(group) > 1:
                    repeated.append(group)
                for first, second in combinations(group, 2):
                    conflict = answer(first[2]) != answer(second[2])
                    if first[1] is None or second[1] is None:
                        # 起点缺乏历史时，按单独的适用域记账，不使用缺失值作区别。
                        assert not conflict
                        pairs.append((game, second[0], conflict, None))
                        continue
                    separates = tuple(left != right for left, right in zip(first[1], second[1]))
                    pairs.append((game, second[0], conflict, separates))
                    if conflict and title == "endpoint":
                        examples.append(dict(game=game, steps=[first[0], second[0]], command=command,
                                             history=[first[1], second[1]], sizes=[len(first[2]), len(second[2])]))
        summary = {}
        for portion, selected in (("all", pairs), ("prefix", [pair for pair in pairs if pair[1] <= 40]),
                                  ("later", [pair for pair in pairs if pair[1] > 40])):
            observed = [pair for pair in selected if pair[3] is not None]
            choices = []
            for size in range(len(names)+1):
                for indices in combinations(range(len(names)), size):
                    separated = [pair for pair in observed if any(pair[3][index] for index in indices)]
                    choices.append(dict(fields=[names[index] for index in indices],
                                        separated_conflicts=sum(pair[2] for pair in separated),
                                        separated_agreements=sum(not pair[2] for pair in separated)))
                    if portion == "all":
                        gains = [incremental_gain(group, answer, indices) for group in repeated]
                        assert sum(entry[0] for entry in gains) == choices[-1]["separated_conflicts"]
                        assert sum(entry[1] for entry in gains) == choices[-1]["separated_agreements"]
            conflicts = sum(pair[2] for pair in selected)
            sufficient = [choice for choice in choices if choice["separated_conflicts"] == conflicts]
            minimal = [choice for choice in sufficient if not any(
                set(other["fields"]) < set(choice["fields"]) for other in sufficient)]
            summary[portion] = dict(pairs=len(selected), missing_history=len(selected)-len(observed),
                                    conflicts=conflicts, conflict_games=len({pair[0] for pair in selected if pair[2]}),
                                    minimal=minimal, readings=[choice for choice in choices if len(choice["fields"]) <= 2])
        statistics[title] = dict(input_classes=distinct, **summary)
    return dict(purposes=statistics, examples=examples)


def question(mode, domain, before, command, previous):
    if mode == "exact":
        return (domain, before, command), (0, 0)
    prior_kind, prior_edits = previous[:2] if previous is not None else (None, ())
    key = domain[0], prior_kind, command[0], bool(prior_edits)
    if mode == "absolute":
        return key, (0, 0)
    if command[0] == 6:
        return key, command[1:]
    if prior_edits:
        horizontal, vertical = zip(*(entry[:2] for entry in prior_edits))
        return key, ((min(horizontal) + max(horizontal)) // 2,
                     (min(vertical) + max(vertical)) // 2)
    return key, (0, 0)


def learn(library, query, edits):
    key, (origin_column, origin_row) = query
    normalized = tuple((column-origin_column, row-origin_row, old, new)
                       for column, row, old, new in edits)
    library[key][normalized] += 1


def bind(library, query, support, before):
    key, (origin_column, origin_row) = query
    answers = library.get(key, {})
    if len(answers) != 1 or sum(answers.values()) < support:
        return None
    prediction = tuple((column+origin_column, row+origin_row, old, new)
                       for column, row, old, new in next(iter(answers)))
    if any(not (0 <= column < 64 and 0 <= row < 64) or before[64*row+column] != old
           for column, row, old, new in prediction):
        return None
    return prediction


def trial(rows, mode, prefix, support):
    modes = ("absolute", "relative") if mode == "joint" else (mode,)
    libraries = {kind: defaultdict(Counter) for kind in modes}
    measures = Counter()
    for step, domain, before, command, previous, edits, original_right in rows:
        if prefix < step <= 40:
            continue
        queries = {kind: question(kind, domain, before, command, previous) for kind in modes}
        if step <= prefix:
            for kind in modes:
                learn(libraries[kind], queries[kind], edits)
            measures["train"] += 1
            continue
        measures["test"] += 1
        measures["nonempty"] += bool(edits)
        available = {bind(libraries[kind], queries[kind], support, before) for kind in modes}
        available.discard(None)
        if len(available) != 1:
            measures["conflicts"] += len(available) > 1
            continue
        prediction = available.pop()
        measures["issued"] += 1
        measures["right"] += prediction == edits
        measures["wrong"] += prediction != edits
        measures["right_nonempty"] += bool(edits) and prediction == edits
        measures["right_empty"] += not edits and prediction == edits
        measures["wrong_empty_prediction"] += bool(edits) and not prediction
        measures["wrong_writes"] += bool(prediction) and prediction != edits
        measures["additional"] += bool(edits) and prediction == edits and not original_right
        measures["risk"] += bool(edits) and prediction != edits and original_right
    return measures


def direct(window):
    counts = window["counts"]
    return bool(counts["lifted_writes"] or counts["lift_decisions"])


def diagnostics(verified):
    series = list(verified["five_command_windows"].values())
    windows = [window for batch in series for window in batch]
    following = [later for batch in series for prior, later in zip(batch, batch[1:]) if not direct(prior)]
    indirect = [window for window in windows if not direct(window)]
    return dict(windows=len(windows), without_direct=len(indirect),
                original_last_ten=sum(window["counts"]["exact_nonempty"] for window in windows if window["start"] > 40),
                native_without_direct=sum(window["counters"]["native_calls"] for window in indirect),
                native_all=verified["counters"]["native_calls"], following_without_direct=len(following),
                direct_after_without=sum(map(direct, following)),
                decisions_after_without=sum(window["counts"]["lift_decisions"] for window in following))


def study(root, verifier):
    if sha256(verifier.read_bytes()).hexdigest() != "bcc48b94400093262ec1eefce508e9503880c6c1eabcd7d0ee84a07089b8a15a":
        raise ValueError("请使用 6376657f 对应的审计程序原件")
    checks = runpy.run_path(str(verifier))
    verified = checks["audit"](root)
    if verified["summary_sha256"] != "431de0ea3844e421d0c21a98b0323d88da0d5309a1fe9ae2ef49a12dd7b2b60c":
        raise ValueError("归档版本不符")
    records = {path.name.split(".")[0]: list(samples(path, checks["events"]))
               for path in sorted((root/"public").glob("*.jsonl.gz"))}
    assert sum(map(len, records.values())) == verified["counts"]["continuous"]
    result = dict(archive=verified["summary_sha256"], windows=diagnostics(verified),
                  contrasts=contrasts(records), trials=[])
    for support in (1, 2):
        for mode in ("exact", "absolute", "relative", "joint"):
            for prefix in (10, 20, 30, 40):
                scores = {name: trial(rows, mode, prefix, support) for name, rows in records.items()}
                summary = Counter()
                for record in scores.values():
                    summary.update(record)
                assert summary["test"] == 245 and summary["nonempty"] == 206
                assert summary["issued"] == summary["right_nonempty"] + summary["right_empty"] + summary["wrong"]
                summary["abstained"] = summary["test"] - summary["issued"]
                summary["contributing_games"] = sum(bool(row["right_nonempty"]) for row in scores.values())
                result["trials"].append(dict(mode=mode, prefix=prefix, support=support, scores=summary,
                                             correct_nonempty_by_game={name: row["right_nonempty"]
                                             for name, row in scores.items() if row["right_nonempty"]}))
    return result


if __name__ == "__main__":
    if len(sys.argv) != 3 or not __debug__:
        raise SystemExit("python3 -B verify_efficiency.py 归档目录 审计程序路径，须开启断言")
    report = study(Path(sys.argv[1]), Path(sys.argv[2]))
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
