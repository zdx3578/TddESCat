"""在原实现树上运行。取上次复核的静态清点及原第06篇，再对账操作、事务、任务和证据标签。"""
import argparse
import ast
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(root, plan, inventory_script):
    source = runpy.run_path(str(inventory_script))
    snapshot = source["inventory"](root, plan)
    script = root / "scripts/v22_capabilities.py"
    labels = source["names"](script, {"AUTHORITY_TASKS", "TRAFFIC_TASKS", "FACETS"})
    transactions = labels["AUTHORITY_TASKS"]
    traffic = labels["TRAFFIC_TASKS"]
    require(sorted(transactions) == list(range(1, snapshot["summary"]["transaction_modes"] + 1)),
            "事务模式未覆盖")
    julia = root / "julia/TddESCat/src"
    files = sorted(julia.glob("*.jl"))
    calls, inverse = defaultdict(list), []
    direct = set()
    for path in files:
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if re.search(r"\bgoal_(block|fiber)\b", line) and not line.strip().startswith("#"):
                inverse.append(f"{path.name}:{number}")
            code = line.split("#", 1)[0]
            if not re.search(r"\b(?:action_)?exchange\(", code):
                continue
            for name in re.findall(r'"([a-z_]+)"', code):
                calls[name].append(f"{path.name}:{number}")
    registered = {op["name"] for op in snapshot["operations"]}
    for name in traffic:
        require(name in registered, name)
    rows = []
    for task in snapshot["capabilities"]:
        index = task["number"]
        named = sorted(name for name, tasks in traffic.items() if index in tasks)
        modes = sorted(mode for mode, tasks in transactions.items() if index in tasks)
        if named:
            direct.add(index)
        rows.append(dict(number=index, named=named, modes=modes, bridges=task["pairs"]))
    mapped = {row["number"] for row in rows if row["modes"] or row["named"]}
    linked = {row["number"] for row in rows if row["bridges"]}
    # 直接从实现抽取累计函数。仅构造两条元数据，不接触真实游戏，也不伪造产品日志。
    tree = ast.parse(script.read_text())
    fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "add_evidence")
    namespace = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(script), "exec"), namespace)
    def totals(second):
        report = dict(build="same", stages=[dict(build="same")], evidence=[],
                      items=[dict(evidence=[], observed=dict.fromkeys(labels["FACETS"], 0))])
        for event, facts in [("first", ["production", "dispatch"]), (second, ["independent"])]:
            namespace["add_evidence"](report, 0, [1], facts, event=event)
        return report["items"][0]["observed"]
    require(totals("first") == totals("unrelated"), "计数语义已有变动，重查同事件关联")
    # 这说明按列汇总不保留事件联结，并不否定原始 evidence 或 object_paths 可用于重查。
    summary = dict(julia_files=len(files), operations=len(registered),
                   literal_exchange=len(set(calls) & registered),
                   missing_literal=sorted(registered-set(calls)), direct_tasks=sorted(direct),
                   mode_additions=sorted(mapped-direct), mapped_tasks=len(mapped), bridge_tasks=len(linked),
                   bridge_without_mapping=sorted(linked-mapped), mapping_without_bridge=sorted(mapped-linked),
                   neither=sorted(set(range(1, 79))-linked-mapped),
                   goal_references=inverse, same_facet_counts=True,
                   scope_sha256=sha256(script.read_bytes()).hexdigest())
    return dict(summary=summary, tasks=rows, exchange={key: calls[key] for key in sorted(registered)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="固定实现树")
    parser.add_argument("contract", type=Path, help="原迁移计划第06篇，保留文件摘要")
    parser.add_argument("inventory", type=Path, help="上次复核的 source_inventory.py")
    args = parser.parse_args()
    print(json.dumps(check(args.source, args.contract, args.inventory), ensure_ascii=False, indent=2))
