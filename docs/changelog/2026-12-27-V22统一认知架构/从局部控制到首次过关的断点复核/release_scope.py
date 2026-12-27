"""核对最后汇总函数读取的事实名称。只测试验收契约，不生成游戏、阶段原件或发布结果。"""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys


def main():
    if not __debug__:
        raise RuntimeError("Please enable assertions.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("implementation", type=Path)
    root = parser.parse_args().implementation.resolve()
    assert sha256((root/"scripts/v22_capabilities.py").read_bytes()).hexdigest() == (
        "9706eb7840c28e9a85135bcee4729accb1b992092330ef39c1fd7d9db4301e6f")
    sys.path.insert(0, str(root))
    from scripts.v22_capabilities import release
    configuration = json.loads((root/"config/v22_workplan.json").read_text())
    mapping = configuration["milestones"]
    by_stage = {name: [item for group in groups for item in group["tasks"]] for name, groups in mapping.items()}
    assert sorted(sum(by_stage.values(), [])) == list(range(1,79))
    # 同仓 test_v22_capabilities.py 225–266 的结构条件，假定各阶段的独立检查均已通过。
    build = "contract-test-only"
    stages = {}
    for position, name in enumerate(("regression", "replay", "public50", "intervention", "public300",
                                     "transfer", "methods", "readers", "derived", "refine", "constructions")):
        stages[name] = dict(stage=name, build=build, scope="test", start=position*2+1, end=position*2+2,
                            issues=[], manifest="contract-"+name, status="checked-"+name)
    for name, source in (("intervention", "public50"), ("transfer", "public300")):
        stages[name]["parent"] = {key: stages[source][key] for key in ("manifest", "status")}
    for name in ("public50", "intervention"):
        stages[name]["handoffs"] = {str(number): dict(commitment=str(number)) for number in range(25)}
    for name in ("derived", "refine", "constructions"):
        stages[name]["derivation"] = dict(source="same", commit=build, seal="contract", arms="test")

    def checks(rows):
        status = release(build, list(rows.values()))
        return {name: values["eligible"] for name, values in status.items()}

    original = checks(stages)
    assert original == dict(m1=True, m2=True)
    changed = deepcopy(stages)
    changed["intervention"]["handoffs"]["1"]["commitment"] = "mismatch"
    assert checks(changed) == dict(m1=False, m2=False)
    changed = deepcopy(stages)
    changed["public300"]["issues"] = ["short_horizon"]
    assert checks(changed) == dict(m1=True, m2=False)
    # 此处只检验末层是否依赖阶段给出的业务量。不能由此推断上游接收伪造记录。
    changed = deepcopy(stages)
    for row in changed.values():
        row.update(wins=0, peak_levels=0, corrected_selected_only=0, delta=-1)
    assert checks(changed) == original
    summary = dict(function_only=True, live_release=False, upstream_verification_executed=False,
                   counts={name:len(items) for name, items in by_stage.items()},
                   listed_at_old_review=Counter(r["route"] for r in configuration["tasks"].values()),
                   without_effect_fields=original, effect_fields_ignored=checks(changed)==original,
                   mismatched_handoff_rejected=True, short_public300_blocks_second_stage_only=True)
    print(json.dumps(summary, sort_keys=True, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
