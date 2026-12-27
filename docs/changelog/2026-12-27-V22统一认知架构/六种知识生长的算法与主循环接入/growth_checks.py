"""V22 六种知识生长的独立验收示例。只读公开归档和已有计算回执，不执行游戏。"""
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import sys

ARCHIVE = Path("docs/changelog/2026-12-26-V21共同程序与参照系/多维偏序递归商算子实发/evidence/final")
DEMAND = Path("tests/fixtures/v22_demand")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def difference(before, after):
    return tuple((column, row, old, new)
                 for row, (left, right) in enumerate(zip(before, after, strict=True))
                 for column, (old, new) in enumerate(zip(left, right, strict=True))
                 if old != new)


def move(edits, horizontal, vertical):
    return tuple((column + horizontal, row + vertical, old, new)
                 for column, row, old, new in edits)


def read_context(frame, previous, command):
    prior, edits, windows = previous
    if not edits:
        return None
    columns, rows = zip(*(entry[:2] for entry in edits))
    center = ((min(columns) + max(columns)) // 2, (min(rows) + max(rows)) // 2)
    labels = {"previous_center": center}
    if prior[0] == 6:
        labels["previous_click"] = prior[1:]
    if command[0] == 6:
        horizontal, vertical = command[1:]
        labels["current_click"] = command[1:]
        labels["from_center"] = (horizontal - center[0], vertical - center[1])
        if prior[0] == 6:
            labels["click_displacement"] = (horizontal - prior[1], vertical - prior[2])
        for shift in (-1, 0, 1):
            if 0 <= horizontal + shift < len(frame[vertical]):
                labels["click_color_" + str(shift)] = frame[vertical][horizontal + shift]
    return (command[0], prior[0], len(edits), windows), center, labels


def strict_projection(parent, child):
    require(len(parent) == len(child), "unaligned")
    mapping = {}
    for original, result in zip(parent, child):
        if mapping.setdefault(original, result) != result:
            return False
    return len(set(child)) < len(set(parent))


def decisions(history, current):
    # 只读旧答案。按子集包含枚举全部极小解释，不以最短长度替代极小性。
    if len(history) < 2:
        return [], []
    names = set.intersection(*(set(values) for _, values, _ in history))
    previous = [answer for _, _, answer in history]
    minimal, votes = [], []
    for width in range(len(names) + 1):
        for choice in combinations(sorted(names), width):
            if any(set(held).issubset(choice) for held in minimal):
                continue
            groups = defaultdict(set)
            for _, values, answer in history:
                groups[tuple(values[key] for key in choice)].add(answer)
            if any(len(answers) != 1 for answers in groups.values()):
                continue
            minimal.append(choice)
            # 单个轴在其他轴取值条件下得到有限的用途轮廓。缺失组合不推定相等。
            values = [tuple(features[key] for key in choice) for _, features, _ in history]
            maps, strict = [], []
            for axis, name in enumerate(choice):
                profile = defaultdict(set)
                for inputs, output in zip(values, previous):
                    others = inputs[:axis] + inputs[axis + 1:]
                    profile[inputs[axis]].add((others, output))
                code = {raw: frozenset(entries) for raw, entries in profile.items()}
                maps.append(code)
                if strict_projection([row[axis] for row in values], [code[row[axis]] for row in values]):
                    strict.append(name)
            if any(key not in current or current[key] not in maps[index] for index, key in enumerate(choice)):
                continue
            def project(inputs):
                return tuple(code[value] for code, value in zip(maps, inputs))
            table = defaultdict(set)
            for inputs, output in zip(values, previous):
                table[project(inputs)].add(output)
            require(all(len(outputs) == 1 for outputs in table.values()), "joint insufficiency")
            query = tuple(current[key] for key in choice)
            support = [event for (event, _, _), row in zip(history, values) if project(row) == project(query)]
            if len(support) >= 2:
                votes.append((choice, strict, support, next(iter(table[project(query)])), values.count(query)))
    return minimal, votes


def choose(votes, frame, center, use_coarse):
    selected = [vote for vote in votes if use_coarse or vote[4] >= 2]
    answers = {vote[3] for vote in selected}
    if len(answers) != 1:
        return None
    restored = move(answers.pop(), *center)
    if any(row < 0 or row >= len(frame) or column < 0 or column >= len(frame[row])
           or frame[row][column] != prior for column, row, prior, _ in restored):
        return None
    return restored


class IncrementalGain:
    """一个固定输入组中的有限列。未读的值不入计数，组或定义变化时调用者须重建。"""
    def __init__(self):
        self.valid = Counter()
        self.outputs = Counter()
        self.values = Counter()
        self.joint = Counter()
        self.gain = Counter()

    def change(self, readings, outcome, direction):
        require(direction in (-1, 1), "direction")
        for name, value in readings.items():
            result = name, outcome
            observed = name, value
            both = name, value, outcome
            if direction == -1:
                require(self.joint[both] > 0, "row missing")
            # 删除前当行对自身的贡献为 1-1-1+1=0，故可沿用同一差额。
            separated = (self.valid[name] - self.outputs[result]
                         - self.values[observed] + self.joint[both])
            self.gain[name] += direction * separated
            self.valid[name] += direction
            self.outputs[result] += direction
            self.values[observed] += direction
            self.joint[both] += direction

    def check(self, rows):
        expected = Counter()
        for (_, left, first), (_, right, second) in combinations(rows, 2):
            if first != second:
                for name in left.keys() & right.keys():
                    expected[name] += left[name] != right[name]
        require(expected == self.gain, "different separation gain or missing tie")
        return sum(self.gain.values())


def finite_relation_tests():
    # 这是有限关系上的明确输入输出，不模拟游戏或回执。
    rows = [(value, {"left": value, "right": value}, "hold" if value <= 2 else "change")
            for value in range(1, 5)]
    minimal, split = decisions(rows, {"left": 1, "right": 4})
    require(minimal == [("left",), ("right",)], "alias loss")
    require({row[3] for row in split} == {"hold", "change"}, "false agreement")
    require(all(row[1] and len(row[2]) == 2 and row[4] == 1 for row in split), "missing quotient")
    require(not decisions(rows, {"left": 5, "right": 5})[1], "unseen label")
    refined = [*rows, (5, {"left": 1, "right": 4}, "hold")]
    require(decisions(refined, {"left": 2, "right": 3})[0] == [("left",)], "scope leak")
    require(decisions(refined[:-1], {"left": 2, "right": 3})[0] == minimal, "withdrawal")
    # 粗类的多值原像必须先取并集，联合条件必须同时满足。
    sites = list(product(range(1, 6), repeat=2))
    left = {site for site in sites if site[0] in (1, 2)}
    right = {site for site in sites if site[1] in (3, 4)}
    expected = {(1, 3), (1, 4), (2, 3), (2, 4)}
    require(left & right == expected, "lost aliases")
    require(not strict_projection([1, 1, 2, 2], [1, 2, 1, 2]), "sibling crossed")
    require(not strict_projection([1, 1, 2, 2], [4, 4, 3, 3]), "renaming")
    joint = [(number, {"horizontal": first, "vertical": second}, first != second)
             for number, (first, second) in enumerate(product(range(2), repeat=2))]
    require(decisions(joint, {})[0] == [("horizontal", "vertical")], "lost conjunction")
    # 充分性只对已观察的行成立。旧右侧解释失效后，新输入只能从左侧取得支持。
    reread = decisions(refined, {"left": 1, "right": 4})[1]
    require(len(reread) == 1 and reread[0][3] == "hold", "wrong later answer")
    return dict(original=minimal, opposing=sorted(row[3] for row in split),
                after_counterexample=[["left"]], restored=minimal, inverse=sorted(expected))


def read_methods(directory):
    modes = ["trial", "installed", "withdrawn", "ancestor"]
    batches = [json.loads((directory / (mode + ".json")).read_bytes()) for mode in modes]
    require([batch["mode"] for batch in batches] == modes, "mode")
    for label in ["parent", "questions", "transfer"]:
        require(len({batch[label] for batch in batches}) == 1, label)
    stages = list(batches[0]["phases"])
    require(all(set(batch["phases"]) == set(stages) for batch in batches), "stage mismatch")
    result = {}
    for stage in stages:
        reports = [batch["phases"][stage] for batch in batches]
        cases = [report["cases"] for report in reports]
        require(cases[0] == cases[1], "trial and installed schedules differ")
        for items in zip(*cases, strict=True):
            require(all(item[:4] == items[0][:4] for item in items), "input or answer changed")
            require([item[4][4] for item in items] == [1, 1, 0, 0], "demand grant")
            disabled = items[3][4]
            require(len(disabled) == 9 and not any(disabled[:7]) and not disabled[8]
                    and disabled[7] == items[2][4][7] > 0, "ancestor revoked, base terms retained")
            require(items[2][4][0] in (1, 2), "parent must remain when only child revoked")
        result[stage] = dict(requests=len(cases[0]), installed=reports[1]["work"]["actual"],
                             child_removed=reports[2]["work"]["actual"],
                             parent_removed=reports[3]["work"]["actual"])
    return result


def replay(archive):
    summary = json.loads((archive / "summary.json").read_bytes())
    totals, games, actions, details = Counter(), {}, Counter(), []
    for game, digest in sorted(summary["captures"].items()):
        path = archive / "public" / (game + ".jsonl.gz")
        require(sha256(path.read_bytes()).hexdigest() == digest, "capture " + game)
        counts = Counter()
        groups = defaultdict(list)
        gain_tables = defaultdict(IncrementalGain)
        frame = previous = pending = None
        with gzip.open(path) as stream:
            for line in stream:
                record = json.loads(line)
                step, kind, value = record["number"], record["kind"], record["value"]
                if kind == "reset":
                    require(pending is None, "pending at reset")
                    frame = previous = None
                    groups.clear()
                    gain_tables.clear()
                    continue
                if kind == "dispatch":
                    require(pending is None and frame is not None, "dispatch order")
                    command = tuple(value["action"])
                    require(tuple(value["decision"]["command"]) == command, "command changed")
                    actions[str(command[0])] += 1
                    context = read_context(frame, previous, command) if previous and command[0] != 7 else None
                    frozen = tuple(sorted((tuple(edit) for edit in value["decision"]["composed"]),
                                          key=lambda item: (item[1], item[0])))
                    pending = step
                    if context is not None:
                        group, origin, readings = context
                        history = groups[group]
                        minima, votes = decisions(history, readings)
                        raw = choose(votes, frame, origin, False)
                        merged = choose(votes, frame, origin, True)
                    continue
                if kind == "receipt":
                    frames = value["frame"]
                    if pending is not None:
                        actual = value["action_input"]
                        require(pending == step and actual["id"] == command[0], "wrong receipt")
                        if command[0] == 6:
                            require(command[1:] == (actual["data"]["x"], actual["data"]["y"]), "click")
                    continue
                require(kind == "settlement", "unexpected record")
                after = frames[-1]
                if not value["aligned"]:
                    frame, previous, pending = after, None, None
                    groups.clear()
                    gain_tables.clear()
                    continue
                require(pending == step and command[0] != 7, "boundary")
                pending = None
                net = difference(frame, after)
                require(len(net) == value["counts"]["actual"], "net")
                counts["aligned"] += 1
                # 有序帧逐次应用原色、新色；端点相同不抹掉过程。
                running, touched = [list(row) for row in frame], set()
                for observed in frames:
                    for column, row, old, new in difference(running, observed):
                        require(running[row][column] == old, "old color")
                        running[row][column] = new
                        touched.add((column, row))
                    require(running == observed, "frame reconstruction")
                counts["with_restored_cells"] += len(touched) > len(net)
                if context is not None:
                    counts["context"] += 1
                    if len(history) >= 2:
                        counts["queries"] += 1
                        counts["ambiguous_without_reads"] += len({entry[2] for entry in history}) > 1
                        counts["multiple_minima"] += len(minima) > 1
                        counts["joint_minimum"] += any(len(term) > 1 for term in minima)
                        counts["strict_supported"] += any(vote[1] for vote in votes)
                        counts["competing"] += len({vote[3] for vote in votes}) > 1
                        for name, candidate in (("raw", raw), ("coarse", merged)):
                            counts[name + "_available"] += candidate is not None
                            counts[name + "_exact"] += candidate == net
                            counts[name + "_nonempty"] += bool(net) and candidate == net
                        if any(vote[1] for vote in votes):
                            counts["with_strict_color"] += any(any(name.startswith("click_color") for name in vote[1]) for vote in votes)
                        counts["old_exact"] += frozen == net
                        counts["coarse_gain"] += merged == net and raw != net
                        counts["coarse_loss"] += raw == net and merged != net
                        counts["coarse_error_added"] += merged is not None and merged != net and raw is None
                        counts["gain_uncovered_by_old"] += merged == net and raw != net and frozen != net
                        if raw != merged:
                            details.append(dict(game=game, step=step, action=command, actual_edits=len(net),
                                                raw_hit=raw == net, coarse_hit=merged == net, old_hit=frozen == net,
                                                raw_prediction=raw, coarse_prediction=merged, actual=net,
                                                alternatives=len({vote[3] for vote in votes}),
                                                families=[dict(fields=fields, coarsened=strict, support=support,
                                                               raw_support=exact, edits=move(answer, *origin))
                                                          for fields, strict, support, answer, exact in votes]))
                    answer = move(net, -origin[0], -origin[1])
                    history.append((step, readings, answer))
                    gain = gain_tables[group]
                    gain.change(readings, answer, 1)
                    gain.check(history)
                    counts["gain_insert_checks"] += 1
                    if len(history) >= 2:
                        _, removed, earlier = history[0]
                        gain.change(removed, earlier, -1)
                        gain.check(history[1:])
                        gain.change(removed, earlier, 1)
                        gain.check(history)
                        counts["gain_remove_restore_checks"] += 1
                previous = command, net, len(frames)
                frame = after
        require(pending is None, "incomplete")
        games[game] = counts
        totals.update(counts)
    require(totals["aligned"] == summary["counts"]["continuous"], "continuity")
    require(sum(actions.values()) == summary["counts"]["commands"], "dispatch count")
    return dict(totals=totals, games=games, actions=actions, differences=details)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    source = Path(sys.argv[2]) if len(sys.argv) > 2 else root / ARCHIVE
    output = dict(finite=finite_relation_tests(), methods=read_methods(root / DEMAND), history=replay(source))
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))
