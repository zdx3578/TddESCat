"""纯逻辑边界检查。枚举有限用途答案，直接调用现有覆盖判断，不产生任何游戏记录。"""
from collections import Counter
from itertools import product
from pathlib import Path
import argparse
import ast
import json


def require(ok, message):
    if not ok:
        raise ValueError(message)


def select(legal, answers, requested):
    # 只有已知且等于本项要求，才命中该项义务。未读不会自动获得保持信用。
    column_groups = {}
    for slot, wanted in enumerate(requested):
        column = tuple(row[slot] == wanted for row in answers)
        column_groups.setdefault(column, []).append(slot)
    eligible = {index for index, value in enumerate(legal) if value}
    for column in column_groups:
        eligible.intersection_update(index for index, value in enumerate(column) if value)
    recovered = sorted(index for slots in column_groups.values() for index in slots)
    require(recovered == list(range(len(requested))), "lost member")
    return eligible


def obligation_test():
    counts = Counter()
    for wanted in product(("change", "hold"), repeat=3):
        if len(set(wanted)) == 1:
            continue
        for observations in product(("change", "hold", None), repeat=6):
            rows = (observations[:3], observations[3:])
            for legal in product((False, True), repeat=2):
                expected = {index for index, flag in enumerate(legal) if flag and rows[index] == wanted}
                actual = select(legal, rows, wanted)
                require(actual == expected, "incorrect joint answer")
                swapped = select(legal, [row[::-1] for row in rows], wanted[::-1])
                require(swapped == actual, "member order changed")
                all_marginal = all(any(flag and row[slot] == target for flag, row in zip(legal, rows))
                                   for slot, target in enumerate(wanted))
                counts["cases"] += 1
                counts["joint_nonempty"] += int(bool(actual))
                counts["separate_but_no_joint"] += int(all_marginal and not actual)
                counts["known_change_only_false_positive"] += int(any(
                    flag and all(row[slot] == target for slot, target in enumerate(wanted) if target == "change")
                    and row != wanted for flag, row in zip(legal, rows)) and not actual)
    return dict(counts)


def horizon_test(source):
    path = source / "tests/bench/v22_object_closure.py"
    parsed = ast.parse(path.read_text())
    fn = next(entry for entry in parsed.body if isinstance(entry, ast.FunctionDef) and entry.name == "coverage")
    namespace = dict(Counter=Counter, require=require)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), namespace)
    # 仅代表分母，未生成动作、画面、命令或伪造回执。
    def coverage(lengths):
        rows = [dict(game=str(position), counts=dict(actions=value, connected=0, object_refusals=0))
                for position, value in enumerate(lengths)]
        return namespace["coverage"](rows)["complete_horizon"]
    result = dict(all_selected=coverage([50]*25), one_short=coverage([50]*24+[49]),
                  same_total_ragged=coverage([50]*23+[49, 51]), long_format=coverage([300]*25))
    require(result == dict(all_selected=True, one_short=False, same_total_ragged=False, long_format=False),
            "coverage implementation changed")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    print(json.dumps(dict(obligations=obligation_test(), coverage=horizon_test(args.source)), indent=2))
