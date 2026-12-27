"""对公开归档复算局部商的读数关系。只分析既有动作，不运行游戏或调用生产求解器。"""
import gzip
import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, product
from math import gcd
from pathlib import Path


def codes(values):
    labels = {}
    return tuple(labels.setdefault(value, len(labels) + 1) for value in values)


def split_pair(source, target):
    first = {}
    for position, value in enumerate(source):
        previous = first.setdefault(value, position)
        if target[previous] != target[position]:
            return previous, position
    return None


def determines(source, target):
    return split_pair(source, target) is None


def readings(previous, command):
    prior, edits, windows = previous
    fields = dict(current_kind=command[0], previous_kind=prior[0],
                  edit_count=len(edits), window_count=windows)
    if edits:
        columns, rows = zip(*[edit[:2] for edit in edits])
        fields["location"] = ((min(columns) + max(columns)) // 2,
                              (min(rows) + max(rows)) // 2)
    if command[0] == 6:
        fields["click"] = command[1:]
    if prior[0] == 6:
        fields["previous_click"] = prior[1:]
    for source, name in (("previous_click", "displacement"), ("location", "from_effect")):
        if "click" in fields and source in fields:
            fields[name] = tuple(now - origin for now, origin in zip(fields["click"], fields[source]))
    return fields


def alternatives(values, purposes):
    primary = codes(values)
    width = max(primary)
    versions = defaultdict(list)
    versions[primary].append("identity")

    def add(column, name):
        partition = codes(column)
        if 1 < max(partition) < width:
            assert determines(primary, partition)
            versions[partition].append(name)

    if width > 2:
        if isinstance(values[0], tuple):
            add((point[0] for point in values), "column")
            add((point[1] for point in values), "row")
            add((tuple(number // max(1, gcd(*point)) for number in point)
                 for point in values), "direction")
            add((gcd(*point) for point in values), "size")
            add((tuple((number > 0) - (number < 0) for number in point)
                 for point in values), "side")
        for label, purpose in purposes.items():
            groups = defaultdict(set)
            for value, answer in zip(primary, purpose):
                groups[value].add(answer)
            add((frozenset(groups[value]) for value in primary), "class_" + label)
    return versions


def recursive_check(versions, answers, strict):
    """按生产搜索的顺序递归，用作直接枚举的交叉核对。"""
    visited, leaves = set(), set()

    def visit(current):
        if current in visited:
            return
        visited.add(current)
        expanded = False
        for position, source in enumerate(current):
            for target in versions[position]:
                if max(target) >= max(source):
                    continue
                if strict and len(set(zip(source, target))) != len(set(source)):
                    continue
                updated = current[:position] + (target,) + current[position + 1:]
                joint = tuple(zip(*updated))
                if len(set(zip(joint, answers))) != len(set(joint)):
                    continue
                expanded = True
                visit(updated)
        if not expanded and len(set(zip(*current))) < len(answers):
            leaves.add(current)

    visit(tuple(next(iter(version)) for version in versions))
    return leaves


def compare_choices(versions, answers):
    # 只需看同一极小键中每个位置可达的划分，直接替换即可到达所有充分组合。
    # 从更细值能确定粗值，故若最终组合充分，逐个从原轴替换的每个中间组合也充分。
    complete = {choice for choice in product(*versions)
                if determines(tuple(zip(*choice)), answers)}
    # 排除联合读数全为单例的规则。仍须允许这些组合在搜索中作为中间节点。
    valid = {choice for choice in complete
             if len(set(zip(*choice))) < len(answers)}
    width_ends, strict_ends = set(valid), set(valid)
    crossings = []
    for choice in sorted(complete):
        for index, axis in enumerate(choice):
            for candidate in versions[index]:
                if max(candidate) >= max(axis):
                    continue
                replacement = choice[:index] + (candidate,) + choice[index + 1:]
                if replacement not in complete:
                    continue
                width_ends.discard(choice)
                if determines(axis, candidate):
                    strict_ends.discard(choice)
                else:
                    assert not determines(candidate, axis)
                    crossings.append((choice, index, candidate))
    assert width_ends == recursive_check(versions, answers, False)
    assert strict_ends == recursive_check(versions, answers, True)
    assert width_ends <= strict_ends
    shared = {codes(zip(*choice)) for choice in width_ends}
    missing = {codes(zip(*choice)) for choice in strict_ends} - shared
    return crossings, strict_ends - width_ends, missing, width_ends


def evaluate(method, value, history, partition):
    if method.startswith("class_") or method == "identity":
        return dict(zip(history, partition)).get(value)
    operations = {
        "column": lambda point: point[0],
        "row": lambda point: point[1],
        "direction": lambda point: tuple(number // max(1, gcd(*point)) for number in point),
        "size": lambda point: gcd(*point),
        "side": lambda point: tuple((number > 0) - (number < 0) for number in point),
    }
    operation = operations[method]
    return dict(zip(map(operation, history), partition)).get(operation(value))


def next_answers(options, versions, names, values, observations, shifted, reference, following):
    # 使用本前缀确定的程序。新输入可以有未见坐标，已学习的有限映射不推测未知键。
    inputs, frame = following
    found = set()
    for choice in options:
        for methods in product(*(version[axis] for version, axis in zip(versions, choice))):
            key = tuple(evaluate(method, inputs[name], values[name], axis)
                        for name, method, axis in zip(names, methods, choice))
            matches = [position for position, seen in enumerate(zip(*choice)) if seen == key]
            if len(matches) < 2 or all(observations[position]["current_kind"] != inputs["current_kind"]
                                      for position in matches):
                continue
            origin = inputs.get(reference, (0, 0))
            edits = tuple((column + origin[0], row + origin[1], prior, after)
                          for column, row, prior, after in shifted[matches[0]])
            if all(0 <= row < len(frame) and 0 <= column < len(frame[row])
                   and frame[row][column] == prior for column, row, prior, after in edits):
                found.add(edits)
    return found


def minimal_keys(columns, answers):
    dynamic = [name for name, column in columns.items() if max(column) > 1]
    if not dynamic or not determines(tuple(zip(*(columns[name] for name in dynamic))), answers):
        return
    found = []
    for width in range(1, len(dynamic) + 1):
        for names in combinations(dynamic, width):
            if any(previous.issubset(names) for previous in found):
                continue
            if determines(tuple(zip(*(columns[name] for name in names))), answers):
                found.append(set(names))
                yield names


def inspect_prefix(game, samples, stats, examples, future=None):
    if len(samples) < 3:
        return
    steps, observations, results = zip(*samples)
    prior_count = stats["minimal_keys"]
    pooled_width, pooled_extra = set(), set()
    values = {name: [row[name] for row in observations] for name in observations[0]}
    columns = {name: codes(series) for name, series in values.items()}
    for reference in ("screen", "location", "click"):
        if reference != "screen" and reference not in values:
            continue
        shifted = []
        for observed, edits in zip(observations, results):
            origin = observed.get(reference, (0, 0))
            shifted.append(tuple((column - origin[0], row - origin[1], prior, after)
                                 for column, row, prior, after in edits))
        answers = codes(shifted)
        if max(answers) in (1, len(samples)):
            continue
        purposes = dict(endpoint=answers, count=tuple(map(len, results)),
                        colors=[frozenset(edit[3] for edit in edits) for edits in results],
                        empty=[not edits for edits in results])
        choices = {}
        for names in minimal_keys(columns, answers):
            stats["minimal_keys"] += 1
            stats["key_width_" + str(len(names))] += 1
            for name in names:
                if name not in choices:
                    choices[name] = alternatives(values[name], purposes)
            versions = [choices[name] for name in names]
            crossings, lost, missing, retained = compare_choices(versions, answers)
            stats["keys_with_crossing"] += bool(crossings)
            stats["keys_with_omitted_end"] += bool(lost)
            stats["keys_with_omitted_joint_partition"] += bool(missing)
            stats["omitted_ends"] += len(lost)
            if future is not None:
                following, expected_edits, assessment = future
                stats["omitted_with_next"] += bool(lost)
                arguments = (versions, names, values, observations, shifted, reference, following)
                extra = next_answers(lost, *arguments)
                baseline = next_answers(retained, *arguments)
                pooled_width.update(baseline)
                pooled_extra.update(extra)
                if extra - baseline:
                    assessment["keys"].append(dict(fields=names, reference=reference,
                        expected=len(expected_edits), additions=sorted(len(item) for item in extra - baseline),
                        correct=expected_edits in extra - baseline, width_has_answer=bool(baseline)))
                stats["omitted_matching_next"] += bool(extra)
                stats["omitted_matching_correct"] += expected_edits in extra
                stats["additional_answer"] += bool(extra - baseline)
                stats["additional_correct"] += expected_edits in extra - baseline
                stats["additional_incorrect"] += bool(extra - baseline - {expected_edits})
            if not crossings:
                continue
            for selection, index, candidate in crossings:
                if lost and selection not in lost:
                    continue
                before = selection[index]
                example = dict(game=game, through=steps[-1], reference=reference,
                               fields=names, steps=steps, answers=answers,
                               raw_values=values[names[index]], edit_counts=list(purposes["count"]),
                               selected=[version[axis] for version, axis in zip(versions, selection)],
                               replaced_field=names[index], proposed=versions[index][candidate],
                               before=before, after=candidate, other=[axis for position, axis in enumerate(selection) if position != index],
                               split=[steps[position] for position in split_pair(before, candidate)],
                               reverse_split=[steps[position] for position in split_pair(candidate, before)],
                               omitted=selection in lost, distinct_joint_missing=bool(missing))
                examples.append(example)
                break

    if stats["minimal_keys"] > prior_count:
        stats["eligible_prefixes"] += 1
    if future is not None:
        following, expected_edits, assessment = future
        assessment["distinct_additions"] = len(pooled_extra - pooled_width)
        assessment["added_edits"] = sorted(pooled_extra - pooled_width)
        assessment["correct_addition"] = expected_edits in pooled_extra - pooled_width
        assessment["present_width"] = len(pooled_width)
        assessment["present_correct"] = expected_edits in pooled_width


def audit(root):
    expected = json.loads((root / "summary.json").read_text(encoding="utf-8"))
    counters, counts, actions, findings = Counter(), Counter(), Counter(), Counter()
    by_game, examples, applications, comparisons = {}, [], [], []
    for game, fingerprint in sorted(expected["captures"].items()):
        path = root / "public" / (game + ".jsonl.gz")
        assert sha256(path.read_bytes()).hexdigest() == fingerprint
        group = defaultdict(list)
        frame = previous = command = None
        stats = Counter()
        with gzip.open(path) as source:
            for line in source:
                record = json.loads(line)
                kind, step, value = record["kind"], record["number"], record["value"]
                if kind == "dispatch":
                    decision = value["decision"]
                    command = tuple(decision["command"])
                    assert command == tuple(value["action"])
                    actions["ACTION" + str(command[0])] += 1
                elif kind == "reset":
                    command = None
                elif kind == "receipt":
                    frames = value["frame"]
                    if command:
                        observed = value["action_input"]
                        assert observed["id"] == command[0]
                        if command[0] == 6:
                            assert command[1:] == (observed["data"]["x"], observed["data"]["y"])
                elif kind == "settlement":
                    counters.update(value["counters"])
                    counts.update(value["counts"])
                    current = frames[-1]
                    if not value["aligned"]:
                        for samples in group.values():
                            inspect_prefix(game, samples, stats, examples)
                        group.clear()
                        previous = None
                        frame = current
                        continue
                    assert command and command[0] != 7 and frame
                    edits = tuple((column, row, prior, after)
                                  for column, (old_column, new_column) in
                                  enumerate(zip(zip(*frame), zip(*current), strict=True))
                                  for row, (prior, after) in enumerate(zip(old_column, new_column, strict=True))
                                  if prior != after)
                    assert len(edits) == value["counts"]["actual"]
                    if value["counts"].get("invented_issued"):
                        applications.append([game, step, command[0], value["counts"]["invented_control"]])
                    if previous:
                        scope = (bool(previous[1]), previous[0][0] == 6, command[0] == 6)
                        samples = group[scope]
                        inputs = readings(previous, command)
                        assessment = dict(game=game, step=step, action=command[0], keys=[])
                        inspect_prefix(game, samples, stats, examples, ((inputs, frame), edits, assessment))
                        if assessment["keys"]:
                            frozen_result = tuple(sorted(tuple(edit) for edit in decision["composed"]))
                            assessment["frozen_edits"] = frozen_result
                            assessment["frozen_correct"] = frozen_result == edits
                            assessment["actual_edits"] = edits
                            comparisons.append(assessment)
                        samples.append((step, inputs, edits))
                    previous = command, edits, len(frames)
                    frame = current
        for samples in group.values():
            inspect_prefix(game, samples, stats, examples)
        by_game[game] = stats
        findings.update(stats)
    assert counters == Counter(expected["counters"])
    assert all(counts[name] == value for name, value in expected["counts"].items() if name != "resets")
    assert len(examples) == findings["keys_with_crossing"]
    assert sum(item["omitted"] for item in examples) == findings["keys_with_omitted_end"]
    findings["eligible_game_steps"] = sum(row.get("eligible_prefixes", 0) for row in by_game.values())
    findings["affected_game_steps"] = len({(item["game"], item["through"]) for item in examples if item["omitted"]})
    findings["affected_games"] = sum(bool(row["keys_with_omitted_end"]) for row in by_game.values())
    findings["games_with_keys"] = sum(bool(row["minimal_keys"]) for row in by_game.values())
    findings["distinct_next_actions"] = sum(bool(row["distinct_additions"]) for row in comparisons)
    findings["next_correct"] = sum(row["correct_addition"] for row in comparisons)
    findings["next_frozen_correct"] = sum(row["frozen_correct"] for row in comparisons if row["distinct_additions"])
    findings["unique_next_correct"] = sum(row["correct_addition"] and not row["frozen_correct"] for row in comparisons)
    witnesses = sorted((item for item in examples if item["omitted"]), key=lambda item: len(item["steps"]))
    totals = {name: counts[name] for name in ("commands", "continuous", "invented_issued", "invented_hits",
              "invented_writes", "invented_new", "invented_new_hits", "invented_control")}
    activity = {name: counters[name] for name in ("recursive_fits", "invented_fits", "invented_candidates")}
    return dict(comparisons=comparisons, actions=actions, counts=totals, counters=activity, applications=applications,
                findings=findings, by_game=by_game, shortest_witness=witnesses[0])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("请开启断言后重新运行")
    print(json.dumps(audit(Path(sys.argv[1])), ensure_ascii=False, indent=2, sort_keys=True))
