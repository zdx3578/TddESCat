"""在同一批公开历史绑定上对照逐子集计算和按实际划分共享。只使用标准库。"""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import itertools
import json
from pathlib import Path


NAMES = ("offset", "content", "substrate", "direction", "stride", "size", "along", "across")


def canon(values):
    labels = {}
    return tuple(labels.setdefault(value, len(labels)) for value in values)


def project(rows, fields):
    return canon(tuple(row[column] for column in fields) for row in rows)


def exhaustive(rows):
    result = {}
    for size in range(len(rows[0]) + 1):
        for fields in itertools.combinations(range(len(rows[0])), size):
            result[frozenset(fields)] = project(rows, fields)
    return result


def minimize(sets):
    return {group for group in sets if not any(other < group for other in sets)}


def shared(rows, order):
    # 每个结点仅保存所有包含极小配方。为核验另留入边，可逆展开各层被合并的配方。
    empty = (0,) * len(rows)
    live = {empty: {frozenset()}}
    records = []
    work = []
    for column in order:
        alias = defaultdict(list)
        next_live = defaultdict(set)
        work.append(len(live))
        for prior, recipes in live.items():
            after = canon((cell, row[column]) for cell, row in zip(prior, rows, strict=True))
            alias[prior].append((prior, None))
            alias[after].append((prior, column))
            next_live[prior].update(recipes)
            next_live[after].update(recipe | {column} for recipe in recipes)
        records.append(alias)
        live = {key: minimize(recipes) for key, recipes in next_live.items()}

    def restore(depth, key):
        if depth == 0:
            assert key == empty
            yield frozenset()
            return
        for parent, added in records[depth - 1][key]:
            for recipe in restore(depth - 1, parent):
                yield recipe if added is None else recipe | {added}

    recovered = {}
    for key in live:
        for recipe in restore(len(records), key):
            assert recipe not in recovered
            recovered[recipe] = key
    return live, recovered, work


def independent_descent(values, output):
    table = {}
    for index, (value, answer) in enumerate(zip(values, output, strict=True)):
        previous = table.setdefault(value, (answer, index))
        if previous[0] != answer:
            return False, (previous[1], index)
    return True, {value: pair[0] for value, pair in table.items()}


def replay(path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with gzip.open(path) as stream:
        data = json.load(stream)
    rows = data["vectors"]
    edges = data["edges"]
    positions = [entry[0] for _, entry in edges]
    assert set(positions) == set(range(len(rows)))
    assert len(data["terms"]) == len(NAMES) and all(len(row) == len(NAMES) for row in rows)
    assert all(value is not None for row in rows for value in row)
    expected = exhaustive(rows)
    groups = defaultdict(set)
    for fields, key in expected.items():
        groups[key].add(fields)
    targets = {key: minimize(fields) for key, fields in groups.items()}
    direct = [rows[index] for index in positions]
    # 从未压缩的原序列重新读取，逐列逐行核对所有子集的划分，允许类名重命名。
    for fields, key in expected.items():
        assert project(direct, sorted(fields)) == canon(key[index] for index in positions)
    # 计量每个列序所需的“已有划分沿新增列分裂”调用数，既不计跳过边，也不推断耗时。
    width = len(NAMES)
    prefixes = defaultdict(set)
    for fields, key in expected.items():
        mask = sum(1 << column for column in fields)
        for superset in range(1 << width):
            if mask & superset == mask:
                prefixes[superset].add(key)
    histogram = Counter()
    examples = {}
    for order in itertools.permutations(range(width)):
        active = total = 0
        for column in order:
            total += len(prefixes[active])
            active |= 1 << column
        histogram[total] += 1
        examples.setdefault(total, order)
    # 单列细化关系已物化时，优先取能决定较多其它列的读数，
    # 再尽早取它能决定的列。没有先验的情况单列预检成本单报。
    single = [expected[frozenset([column])] for column in range(width)]
    implies = [{other for other in range(width) if other != column and
                independent_descent(single[column], single[other])[0]} for column in range(width)]
    discovered = []
    pending = set(range(width))
    while pending:
        lead = min(pending, key=lambda column: (-len(implies[column] & pending), column))
        batch = [lead] + sorted(implies[lead] & pending)
        discovered.extend(batch)
        pending.difference_update(batch)
    checked = {}
    for label, order in (("original", tuple(range(width))), ("least", examples[min(histogram)]),
                         ("most", examples[max(histogram)]), ("reverse", tuple(reversed(range(width)))), ("discovered", discovered)):
        live, recovered, work = shared(rows, order)
        assert recovered == expected and live == targets
        checked[label] = dict(order=[NAMES[index] for index in order], splits=work, total=sum(work))
    assert sorted(discovered) == list(range(width))
    assert checked["least"]["total"] == min(histogram)
    assert checked["most"]["total"] == max(histogram)
    # 比较每个划分能否唯一决定另一个划分。正例逐行复合，负例回指同类异答。
    ok = bad = 0
    for first, second in itertools.product(groups, repeat=2):
        good, proof = independent_descent(first, second)
        if good:
            assert tuple(map(proof.__getitem__, first)) == second
            ok += 1
        else:
            left, right = proof
            assert first[left] == first[right] and second[left] != second[right]
            bad += 1
    complete = expected[frozenset(range(width))]
    return dict(sha256=digest, bindings=len(direct), vectors=len(rows), subsets=len(expected),
                distinct=len(groups), all_minimal_recipes=sum(map(len, targets.values())),
                full_recipes=sorted([NAMES[j] for j in sorted(key)] for key in targets[complete]),
                naive_splits=len(expected)-1, orders=sum(histogram.values()),
                single_comparisons=width*(width-1),
                single_dependencies={NAMES[index]:[NAMES[other] for other in sorted(target)]
                                     for index,target in enumerate(implies) if target},
                best_order_count=histogram[min(histogram)], worst_order_count=histogram[max(histogram)],
                checks=checked, factorizations_including_identity=ok, counterexamples=bad)


def verify_goal(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    access, answers, certificate = data["access"], data["answers"], data["certificate"]
    full = [tuple(row) for row in answers]
    keys = list(zip(access, full, strict=True))
    assert canon(keys) == canon(certificate["classes"])
    assert all(len(row) == len(full[0]) for row in full)
    selected = [index + 1 for index, (allow, row) in enumerate(keys) if allow and all(v == 1 for v in row)]
    assert selected == certificate["selected"]
    restored, local = [], []
    for piece in certificate["pieces"]:
        for index, permission in enumerate(piece["allowed"]):
            row = tuple(piece["columns"][slot-1][index]-2 for slot in piece["binding"])
            restored.append((permission == 2, row))
        local += piece["classes"]
    assert restored == keys
    valid, _ = independent_descent(local, keys)
    assert not valid
    return dict(rows=len(full), blocks=len(certificate["pieces"]), ignoring_access=len(set(full)),
                with_access=len(set(keys)), selected=selected, local_numbers_sufficient=valid)


def tiny_checks():
    # 有序过程编号从零开始。两个二进制分量的独立首解与联合极小解不同。
    rows = [(0, 0, 0), (1, 0, 1), (0, 1, 2)]
    columns = exhaustive(rows)
    labels = range(3)
    def covers(answers):
        return minimize({fields for fields, key in columns.items() if independent_descent(key, answers)[0]})
    selected = set()
    for bit in range(2):
        solutions = covers([label >> bit & 1 for label in labels])
        selected.update(min(solutions, key=lambda fields: (len(fields), sum(1 << item for item in fields))))
    assert selected == {0, 1}
    assert covers(labels) == {frozenset({0, 1}), frozenset({2})}
    choices = [{"左", "右"}, {"右", "上"}, {"上", "左"}]
    assert all(left & right for left, right in itertools.combinations(choices, 2))
    assert not set.intersection(*choices)
    # 新行让旧的同划分列分开。撤证后合并恢复。
    old = [(0, 3), (1, 4)]
    for version, count in [(old, 2), (old + [(0, 4)], 4), (old, 2)]:
        live, restored, _ = shared(version, [0, 1])
        assert restored == exhaustive(version) and len(live) == count
    return dict(process_bitwise_width=len(selected), shortest_width=1, minimal_alternatives=2,
                pairwise_but_no_common_action=True, revisions=[2, 4, 2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frontier", type=Path)
    parser.add_argument("goal_example", type=Path)
    options = parser.parse_args()
    if not __debug__:
        raise RuntimeError("验证需要打开 Python 断言")
    print(json.dumps(dict(archive=replay(options.frontier), fixture=verify_goal(options.goal_example),
                          counterexamples=tiny_checks()), indent=2, ensure_ascii=False))
