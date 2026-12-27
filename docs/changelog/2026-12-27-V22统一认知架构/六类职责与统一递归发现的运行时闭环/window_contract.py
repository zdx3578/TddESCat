"""跨窗请求的有限契约检查。只测试调度语义，不接入或模拟任何游戏。"""
from dataclasses import dataclass, replace
from itertools import permutations, product
import json


@dataclass(frozen=True)
class Demand:
    # 名称定位一次请求，同批次和同域才允许直接比较；组与残差来自不同的证据维度。
    name: str
    batch: int
    scope: str
    groups: frozenset
    residuals: frozenset
    version: str
    ready: bool = True


def prefer(left, right):
    return (left.ready and right.ready and left.batch == right.batch
            and left.scope == right.scope and len(right.groups) > len(left.groups)
            and right.residuals >= left.residuals)


def reorder(members):
    ordered = list(members)
    for index in range(1, len(ordered)):
        while index > 0 and prefer(ordered[index - 1], ordered[index]):
            ordered[index - 1], ordered[index] = ordered[index], ordered[index - 1]
            index -= 1
    return ordered


def publish(unresolved, active_batch, keep_comparisons):
    # 旧策略的最小投影仅含一种构造请求。改进后对仍有效的原批次复核，不跨批打分。
    ordered = sorted(unresolved, key=lambda item: item.name)
    batches = sorted({item.batch for item in ordered}) if keep_comparisons else [active_batch]
    for batch in batches:
        slots = [index for index, item in enumerate(ordered) if item.batch == batch]
        for slot, item in zip(slots, reorder(ordered[index] for index in slots)):
            ordered[slot] = item
    return [item.name for item in ordered]


@dataclass(frozen=True)
class Question:
    # 问题可未解，但同一依赖版本的尝试只能发生一次；原来的结论不回写。
    identity: str
    attempts: tuple = ()
    waiting_for: str = ""
    complete: bool = False


def advance(question, version, eligible, outcome):
    if question.complete or not eligible or version in question.attempts:
        return question
    reasons = {"public_scope_changed": "scope", "no_construction_work": "producer",
               "generated": "consumer", "verified_use": "", "refuted": ""}
    return replace(question, attempts=question.attempts + (version,),
                   waiting_for=reasons[outcome], complete=outcome in {"verified_use", "refuted"})


def check(value, message):
    if not value:
        raise AssertionError(message)


def verify():
    weak = Demand("earlier_id", 5, "same", frozenset({1}), frozenset({1}), "original")
    strong = Demand("later_id", 5, "same", frozenset({1, 2}), frozenset({1, 2}), "original")
    first = publish([weak, strong], 5, False)
    lost = publish([strong, weak], 10, False)
    kept = publish([strong, weak], 10, True)
    check(first == kept and first[0] == strong.name and lost[0] == weak.name, "priority trace")
    comparisons = 0
    for witnesses, residuals, ready, scope, batch in product(
            (frozenset({1}), frozenset({1, 2})), (frozenset({2}), frozenset({1, 2})),
            (False, True), ("same", "other"), (5, 10)):
        revised = replace(strong, groups=witnesses, residuals=residuals, ready=ready,
                          scope=scope, batch=batch, version="rechecked")
        for incoming in permutations([weak, revised]):
            result = publish(incoming, 10, True)
            justified = (len(witnesses) == 2 and 1 in residuals and ready and scope == "same" and batch == 5)
            check((result[0] == strong.name) == justified, "invalid comparison")
            check(sorted(result) == sorted(first), "request dropped")
            comparisons += 1
    restarts = 0
    for cause, ending in product(("public_scope_changed", "no_construction_work"),
                                 ("verified_use", "refuted")):
        pending = advance(Question("joint_target"), "old_dependency", True, cause)
        check(not pending.complete and bool(pending.waiting_for), "attempt mistaken for resolution")
        snapshot = json.loads(json.dumps(pending.__dict__))
        snapshot["attempts"] = tuple(snapshot["attempts"])
        restored = Question(**snapshot)
        check(advance(restored, "old_dependency", True, ending) == pending, "repeat")
        check(advance(restored, "new_dependency", False, ending) == pending, "not applicable")
        generated = advance(restored, "new_dependency", True, "generated")
        check(not generated.complete and generated.waiting_for == "consumer", "unconsumed program")
        closed = advance(generated, "independent_consumer", True, ending)
        check(closed.complete and len(closed.attempts) == 3, "missing consumption")
        check(advance(closed, "unrelated_change", True, cause) == closed, "spurious wake")
        restarts += 1
    return dict(first_window=first, resort_without_recheck=lost, rechecked_window=kept,
                comparison_cases=comparisons, restart_paths=restarts)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
