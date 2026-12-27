"""按公开前缀比较检索与最小区别。只读取历史，不运行环境。Python 3.10 以上。"""
import gzip
import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
from math import exp, fsum
from pathlib import Path

TEMPERATURE_INVERSES = (1, 4, 16, 64)


def features(previous, command, frame):
    prior, changes, windows = previous
    center = None
    if changes:
        columns, rows = zip(*(cell[:2] for cell in changes))
        center = ((max(columns) + min(columns)) // 2, (max(rows) + min(rows)) // 2)
    click = command[1:] if command[0] == 6 else None
    prior_click = prior[1:] if prior[0] == 6 else None

    def delta(point, origin):
        if point is None or origin is None:
            return None
        return point[0] - origin[0], point[1] - origin[1]

    # None 表示结构上没有此端口，档案不完整将被拒绝。
    return (prior[0], len(changes), windows, center, click, prior_click,
            delta(click, prior_click), delta(click, center),
            None if click is None else frame[click[1]][click[0]])


def similarity(left, right):
    # 当前命令种类已分域。可选字段在两侧都不适用时不产生额外的相似度。
    return sum(first == second and first is not None
               for first, second in zip(left, right, strict=True)) / len(left)


def rankings(history, current):
    keys = [key for key, _ in history]
    scores = [similarity(key, current) for key in keys]
    latest = list(reversed(range(len(keys))))

    def rank(values):
        return sorted(latest, key=lambda index: -round(values[index], 12))

    direct = rank(scores)
    result = {"recent": latest, "similarity": direct}
    # 不用显式展开每个离散字段的独热向量。共享内积矩阵等价于取更新后的查询再与各键做内积。
    matrix = [[similarity(left, right) for right in keys] for left in keys]
    for inverse in TEMPERATURE_INVERSES:
        weights = [exp(inverse * (score - max(scores))) for score in scores]
        total = fsum(weights)
        assert sorted(latest, key=lambda position: -weights[position]) == direct
        updated = [fsum(weight * inner for weight, inner in zip(weights, row)) / total
                   for row in matrix]
        result["hopfield_" + str(inverse)] = rank(updated)
    return result


def minimal_masks(masks):
    kept = []
    for mask in sorted(set(masks), key=lambda item: (item.bit_count(), item)):
        if not any(existing & mask == existing for existing in kept):
            kept.append(mask)
    return kept


def update_covers(covers, difference):
    choices = []
    for cover in covers:
        if cover & difference:
            choices.append(cover)
        else:
            remaining = difference
            while remaining:
                bit = remaining & -remaining
                choices.append(cover | bit)
                remaining ^= bit
    return minimal_masks(choices)


def projection(values, mask):
    return tuple(value for position, value in enumerate(values) if mask & (1 << position))


def exhaustive(history, width):
    # 独立地检查按投影分组后结果是否唯一。
    kept = []
    for size in range(width + 1):
        for indices in combinations(range(width), size):
            mask = sum(1 << position for position in indices)
            if any(earlier & mask == earlier for earlier in kept):
                continue
            mapping = {}
            for inputs, answer in history:
                key = tuple(inputs[index] for index in indices)
                if mapping.setdefault(key, answer) != answer:
                    break
            else:
                kept.append(mask)
    return set(kept)


def extend(history, covers, observation, outcome):
    for earlier, answer in history:
        if answer != outcome:
            difference = sum(1 << index for index, (left, right) in enumerate(zip(earlier, observation))
                             if left != right)
            covers = update_covers(covers, difference)
    history.append((observation, outcome))
    assert set(covers) == exhaustive(history, len(observation))
    return covers


def check_changes(history, stats):
    # 将一列暂时屏蔽，再恢复。用所有有出处的冲突对，而不是只保留包含极小的冲突。
    def constraints(rows):
        return Counter(sum(1 << position for position, (left, right) in
                           enumerate(zip(first, second, strict=True)) if left != right)
                       for (first, earlier), (second, later) in combinations(rows, 2)
                       if earlier != later)

    def solve(edges):
        solutions = [0]
        for difference in minimal_masks(edges):
            solutions = update_covers(solutions, difference)
        return set(solutions)

    full = constraints(history)
    complete = solve(full)
    assert complete == exhaustive(history, 9)
    # 去掉上步差分的中心位置。保留其余字段，包括点击相对偏移。
    hidden_bit = 1 << 3
    restricted = solve({edge & ~hidden_bit for edge in full})
    assert restricted == {mask for mask in complete if not mask & hidden_bit}
    assert restricted == exhaustive([(key[:3] + (None,) + key[4:], answer)
                                     for key, answer in history], 9)
    stats["changes_checked"] += 1
    stats["column_adds_minima"] += bool(complete - restricted)
    stats["column_restores_sufficiency"] += bool(complete) and not restricted
    stats["column_adds_with_existing"] += bool(complete - restricted) and bool(restricted)
    # 撤掉首条训练行及其全部冲突边，保持其余已冻结的行不变。不同于删去整条事件及后继依赖。
    forgotten, outcome = history[0]
    for key, answer in history[1:]:
        if outcome != answer:
            difference = sum(1 << position for position, (left, right) in
                             enumerate(zip(forgotten, key, strict=True)) if left != right)
            full[difference] -= 1
            if full[difference] == 0:
                del full[difference]
    assert dict(full) == dict(constraints(history[1:]))
    after = solve(full)
    assert after == exhaustive(history[1:], 9)
    stats["remove_changes_frontier"] += after != complete
    stats["remove_restores_sufficiency"] += not complete and bool(after)


def rebound(target, source, current, frame, mode):
    if mode == "screen":
        shift = (0, 0)
    else:
        slot = 3 if mode == "previous_center" else 4
        if source[slot] is None or current[slot] is None:
            return None
        shift = (current[slot][0] - source[slot][0], current[slot][1] - source[slot][1])
    result = tuple((column + shift[0], row + shift[1], old, new)
                   for column, row, old, new in target)
    if any(row < 0 or column < 0 or row >= len(frame) or column >= len(frame[row])
           or frame[row][column] != old for column, row, old, new in result):
        return None
    return result


def projected_answer(earlier, answer, slot):
    if slot is None:
        return answer
    anchor = earlier[slot]
    return tuple((column - anchor[0], row - anchor[1], old, new)
                 for column, row, old, new in answer)


def read_programs(history, current, frame, slot, enable_growth, trace=None):
    # 用一个固定用途做顺序实验。每次只重建当前前缀，不能读取本步结果。
    if slot is not None and current[slot] is None:
        return None, False, False
    rows = [(key, projected_answer(key, target, slot)) for key, target in history
            if slot is None or key[slot] is not None]
    if not rows:
        return None, False, False
    initial = 7  # 上步命令、变化数、帧数
    all_bits = (1 << 9) - 1
    constraints = set()
    for (first, earlier), (second, later) in combinations(rows, 2):
        if earlier != later:
            constraints.add(sum(1 << position for position, (left, right) in
                                enumerate(zip(first, second, strict=True)) if left != right))
    need = any(difference and not difference & initial for difference in constraints)
    visible = all_bits if need and enable_growth else initial
    solutions = [0]
    for difference in minimal_masks({edge & visible for edge in constraints if edge & visible}):
        solutions = update_covers(solutions, difference)
    votes, uses_new = set(), False
    proofs = []
    for mask in solutions:
        match = projection(current, mask)
        group = [answer for key, answer in rows if projection(key, mask) == match]
        if len(set(group)) > 1:  # 当前类仍有零区别冲突。其他解释也不得覆盖这一反证。
            return None, need, False
        if len(group) >= 2:
            votes.add(group[0])
            proofs.append((mask, len(group)))
            uses_new |= bool(mask & ~initial)
    if len(votes) != 1:
        return None, need, False
    answer = votes.pop()
    anchor = current[slot] if slot is not None else (0, 0)
    prediction = tuple((column + anchor[0], row + anchor[1], old, new)
                       for column, row, old, new in answer)
    if any(row < 0 or column < 0 or row >= len(frame) or column >= len(frame[row])
           or frame[row][column] != old for column, row, old, new in prediction):
        return None, need, False
    if trace is not None:
        trace.extend(proofs)
    return prediction, need, uses_new


def growth_experiment(stats, history, current, frame, actual, frozen, events, game, step):
    for slot, purpose in ((None, "absolute"), (3, "center"), (4, "click")):
        original, need, _ = read_programs(history, current, frame, slot, False)
        grown, trigger, uses_new = read_programs(history, current, frame, slot, True)
        assert need == trigger
        if not need:
            assert original == grown
        # 原三列相同且仍有冲突才局部展开。无关的已决定类继续使用原证明。
        affected = [(key, target) for key, target in history if key[:3] == current[:3]
                    and (slot is None or key[slot] is not None)]
        local = original
        eligible = (slot is None or current[slot] is not None) and len({
            projected_answer(key, target, slot) for key, target in affected}) > 1
        if eligible:
            assert original is None
            trace = []
            local, _, _ = read_programs(affected, current, frame, slot, True, trace)
            if local is not None:
                events.append([game, step, purpose, "local_gain" if local == actual else "local_error",
                               len(actual), len(affected), trace, frozen == actual])
        stats[purpose + "_affected"] += eligible
        # 保留非冲突的旧证明。未答且全域出现可分冲突，另行使用全域新证明。
        # 这条只作消融，实际使用时还须复验来源、保持义务和迁移条件。
        protected = original if original is not None else grown
        for label, result in (("_local", local), ("_protected", protected)):
            stats[purpose + label + "_gain"] += result == actual and original != actual
            stats[purpose + label + "_gain_nonempty"] += bool(actual) and result == actual and original != actual
            stats[purpose + label + "_gain_vs_old"] += result == actual and original != actual and frozen != actual
            stats[purpose + label + "_loss"] += result != actual and original == actual
            stats[purpose + label + "_added_error"] += result is not None and result != actual and original is None
            stats[purpose + label + "_correct"] += result == actual
        stats[purpose + "_trigger"] += need
        stats[purpose + "_used"] += uses_new
        stats[purpose + "_used_correct"] += uses_new and grown == actual
        stats[purpose + "_gain"] += grown == actual and original != actual
        stats[purpose + "_gain_nonempty"] += bool(actual) and grown == actual and original != actual
        stats[purpose + "_loss"] += original == actual and grown != actual
        stats[purpose + "_lost_error"] += original != actual and original is not None and grown is None
        stats[purpose + "_added_error"] += grown != actual and grown is not None and original is None
        stats[purpose + "_new_over_frozen"] += grown == actual and original != actual and frozen != actual
        for name, guess in (("_initial", original), ("_expanded", grown)):
            stats[purpose + name + "_issued"] += guess is not None
            stats[purpose + name + "_correct"] += guess == actual
            stats[purpose + name + "_nonempty_correct"] += bool(actual) and guess == actual


def transfer(stats, order, history, current, frame, actual, covers, frozen):
    # 每项预测均来自此前的完整变化，重绑后逐格核对动作前的原色。
    options = []
    for key, target in history:
        choices = []
        for mode in ("screen", "previous_center", "click"):
            prediction = rebound(target, key, current, frame, mode)
            if prediction is not None and prediction not in choices:
                choices.append(prediction)
        options.append(choices)
    pool = {answer for choices in options for answer in choices}
    stats["distinct_transport_answers"] += len(pool)
    stats["transport_available"] += actual in pool
    stats["transport_nonempty_available"] += bool(actual) and actual in pool
    unshifted = [answer for _, answer in history]
    for name in ("similarity", "hopfield_1", "hopfield_4", "hopfield_16", "hopfield_64"):
        proposed = next((options[index][0] for index in order[name] if options[index]), None)
        stats[name + "_transport_proposed"] += proposed is not None
        stats[name + "_transport_exact"] += proposed == actual
        stats[name + "_transport_nonempty"] += bool(actual) and proposed == actual
        stats[name + "_transport_novel"] += proposed == actual and actual not in unshifted
        stats[name + "_transport_gains"] += proposed == actual and unshifted[order[name][0]] != actual
        stats[name + "_transport_losses"] += proposed != actual and unshifted[order[name][0]] == actual
    # 对比单纯核原色和允许位置迁移。先按同一个顺序尝试屏幕读法。
    plain = next((answer for index in order["similarity"]
                  if (answer := rebound(history[index][1], history[index][0], current, frame, "screen"))
                  is not None), None)
    stats["screen_checked_proposed"] += plain is not None
    stats["screen_checked_exact"] += plain == actual
    stats["screen_checked_nonempty"] += bool(actual) and plain == actual
    selected = next((options[index][0] for index in order["similarity"] if options[index]), None)
    stats["added_by_transport"] += selected == actual and plain != actual
    stats["lost_by_transport"] += selected != actual and plain == actual
    # 旧构建的冻结输出只参与事后核对，不参与检索与候选构造。
    stats["old_composition_exact"] += frozen == actual
    stats["old_composition_nonempty"] += bool(actual) and frozen == actual
    if actual and selected == actual and plain != actual:
        stats["added_nonempty"] += 1
        stats["added_already_frozen"] += frozen == actual
        stats["added_only_boundary"] += all(column in (0, len(frame[row]) - 1)
                                             or row in (0, len(frame) - 1)
                                             for column, row, old, new in actual)
        stats["added_one_cell"] += len(actual) == 1
    for inverse in TEMPERATURE_INVERSES:
        name = "hopfield_" + str(inverse)
        alternative = next((options[index][0] for index in order[name] if options[index]), None)
        stats[name + "_rebound_gain"] += alternative == actual and selected != actual
        stats[name + "_rebound_loss"] += alternative != actual and selected == actual
        stats[name + "_rebound_new_vs_old"] += (bool(actual) and alternative == actual
                                                and selected != actual and frozen != actual)
    check_agreement(stats, history, current, covers, options, actual)
    return selected


def check_agreement(stats, history, current, covers, options, actual):
    # 以下指标检查“只在未解决部分扩展”是否有机会。先收集已有解释，再看有无竞争。
    agree = set()
    for cover in covers:
        matched = [index for index, (key, _) in enumerate(history)
                   if projection(key, cover) == projection(current, cover)]
        if len(matched) >= 2:
            agree.update(answer for index in matched for answer in options[index])
    if len(agree) == 1:
        stats["unanimous_transport"] += 1
        stats["unanimous_transport_correct"] += actual in agree
        stats["unanimous_transport_nonempty_correct"] += bool(actual) and actual in agree
    if len(agree) > 1:
        stats["transport_competing"] += 1


def tally(stats, events, game, step, history, current, actual, covers=None, frame=None, frozen=None):
    order = rankings(history, current)
    targets = [value for _, value in history]
    stats["queries"] += 1
    stats["nonempty"] += bool(actual)
    stats["keys_read"] += len(history)
    stats["available"] += actual in targets
    stats["nonempty_available"] += bool(actual) and actual in targets
    direct = targets[order["similarity"][0]] == actual
    for name, indices in order.items():
        success = targets[indices[0]] == actual
        stats[name + "_correct"] += success
        stats[name + "_nonempty_correct"] += success and bool(actual)
        stats[name + "_top3"] += any(targets[index] == actual for index in indices[:3])
        stats[name + "_gained"] += success and not direct
        stats[name + "_lost"] += direct and not success
        if events is not None and name.startswith("hopfield") and direct != success:
            events.append([game, step, name, "gain" if success else "loss", len(actual)])
    if covers is None:
        return
    selected = transfer(stats, order, history, current, frame, actual, covers, frozen)
    growth_experiment(stats, history, current, frame, actual, frozen, events, game, step)
    if selected == actual and frozen != actual:
        events.append([game, step, "transport_vs_frozen", "exact_only_transport", len(actual)])
    stats["no_cover"] += not covers
    stats["several_covers"] += len(covers) > 1
    stats["minimal_covers"] += len(covers)
    votes = set()
    for cover in covers:
        signature = projection(current, cover)
        matches = [target for key, target in history if projection(key, cover) == signature]
        if len(matches) >= 2:
            assert all(item == matches[0] for item in matches)
            votes.add(matches[0])
    if len(votes) == 1:
        stats["cover_proposals"] += 1
        stats["cover_correct"] += actual in votes
        stats["cover_nonempty"] += bool(actual)
        stats["cover_nonempty_correct"] += bool(actual) and actual in votes
        stats["cover_gained"] += actual in votes and not direct
        stats["cover_lost"] += direct and actual not in votes
    elif votes:
        stats["cover_disagreement"] += 1
    else:
        stats["cover_unbound"] += 1

def study(root):
    summary = json.loads((root / "summary.json").read_text(encoding="utf-8"))
    all_actions, events = Counter(), []
    grouped, per_game, per_action = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    for game, digest in sorted(summary["captures"].items()):
        path = root / "public" / (game + ".jsonl.gz")
        assert sha256(path.read_bytes()).hexdigest() == digest
        history = defaultdict(list)
        families = defaultdict(lambda: [0])
        previous = frame = command = current = None
        with gzip.open(path) as source:
            for line in source:
                record = json.loads(line)
                kind, step, value = record["kind"], record["number"], record["value"]
                if kind == "dispatch":
                    command = tuple(value["action"])
                    assert tuple(value["decision"]["command"]) == command
                    frozen = tuple(sorted((tuple(edit) for edit in value["decision"]["composed"]),
                                          key=lambda edit: (edit[1], edit[0])))
                    all_actions["ACTION" + str(command[0])] += 1
                    current = features(previous, command, frame) if previous and command[0] != 7 else None
                elif kind == "reset":
                    current = command = None
                elif kind == "receipt":
                    frames = value["frame"]
                    if command:
                        observed = value["action_input"]
                        assert observed["id"] == command[0]
                        if command[0] == 6:
                            assert command[1:] == (observed["data"]["x"], observed["data"]["y"])
                elif kind == "settlement":
                    after = frames[-1]
                    if not value["aligned"]:
                        previous, frame = None, after
                        history.clear()
                        families.clear()
                        continue
                    assert command and command[0] != 7 and frame
                    all_actions["continuous"] += 1
                    changes = tuple((column, row, prior, result)
                                    for row, (before_row, after_row) in enumerate(zip(frame, after, strict=True))
                                    for column, (prior, result) in enumerate(zip(before_row, after_row, strict=True))
                                    if prior != result)
                    assert len(changes) == value["counts"]["actual"]
                    if current is not None:
                        action = command[0]
                        pool = history[action]
                        if pool:
                            outcomes = Counter()
                            tally(outcomes, events, game, step, pool, current, changes, families[action], frame, frozen)
                            grouped["full"].update(outcomes)
                            per_game[game].update(outcomes)
                            per_action["ACTION" + str(action)].update(outcomes)
                            if len(pool) >= 8:
                                for size in (2, 4, 8):
                                    tally(grouped["recent_" + str(size)], None, game, step,
                                          pool[-size:], current, changes)
                                grouped["common_full"].update(outcomes)
                        families[action] = extend(pool, families[action], current, changes)
                        if len(pool) >= 2:
                            check_changes(pool, all_actions)
                        all_actions["prefix_checks"] += 1
                    frame = after
                    previous = command, changes, len(frames)
                    command = current = None
    assert all_actions["continuous"] == summary["counts"]["continuous"]
    assert all(all_actions[name] == row["commands"] for name, row in summary["actions"].items())
    assert sum(item["queries"] for item in per_game.values()) == grouped["full"]["queries"]
    assert all(grouped[name]["queries"] == grouped["common_full"]["queries"]
               for name in ("recent_2", "recent_4", "recent_8"))
    return dict(actions=all_actions, scopes=grouped, by_action=per_action, by_game=per_game, comparisons=events)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("需要启用断言")
    print(json.dumps(study(Path(sys.argv[1])), sort_keys=True, indent=2, ensure_ascii=False))
