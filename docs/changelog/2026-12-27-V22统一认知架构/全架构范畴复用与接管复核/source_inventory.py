"""静态检查。参数依次为实现源码根、固定计划第06篇。只读文件，不执行仓库代码。"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re


def names(path, symbols):
    result = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            field = node.targets[0].id
            if field in symbols:
                result[field] = ast.literal_eval(node.value)
    if set(result) != set(symbols):
        raise ValueError("missing constants")
    return result


def check(condition, label):
    if not condition:
        raise ValueError(label)


def inventory(root, original):
    gap = root / "gap/ActionCognition"
    julia = root / "julia/TddESCat/src"
    scripts = root / "scripts"
    index = names(scripts/"v22_capabilities.py", {"PIN", "BRIDGES", "TRAFFIC_TASKS"})
    check(hashlib.sha256(original.read_bytes()).hexdigest() == index["PIN"], "contract changed")
    capabilities = []
    for line in original.read_text().splitlines():
        if re.match(r"^\| [0-9]", line):
            key, owner, group, _, test = [cell.strip() for cell in line.split("|")[1:-1]]
            number, label = key.split(" ", 1)
            check(int(number) == len(capabilities)+1, "contract order")
            capabilities.append(dict(number=int(number), label=label, owner=owner,
                                     group=group, test=test, pairs=[], traffic=[]))
    check(len(capabilities) == 78, "coverage")
    operations = names(scripts/"v21_action_category.py", {"ACTION_OPERATIONS"})["ACTION_OPERATIONS"]
    transport = (julia/"ActionTransport.jl").read_text()
    service = (gap/"bin/serve.g").read_text()
    native = ast.literal_eval(re.search(r"ops:=(\[.*?\]);", service)[1])
    host = ast.literal_eval(re.search(r"const ACTION_OPERATIONS=(\(.*?\))", transport)[1])
    check(len(set(operations)) == len(operations) and operations == native == list(host), "handshake")
    required = re.search(r"ACFiniteRequirements := Immutable\((\[.*?\])\);",
                         (gap/"gap/FiniteActions.gi").read_text(), re.S)[1]
    required = ast.literal_eval(required)
    widths = ast.literal_eval(re.search(r'ACTransactionWidths",(\[.*?\])',
                                (gap/"gap/Transactions.gi").read_text())[1])
    pairs = []
    for tasks, module, function, consumer, token in index["BRIDGES"]:
        producer = gap/"gap"/(module+".gi")
        caller = julia/(consumer+".jl")
        definition = re.compile(r"(?:^"+function+r"\s*:= function|InstallGlobalFunction\("+function+r",)")
        made = [number for number, line in enumerate(producer.read_text().splitlines(), 1)
                if definition.search(line)]
        read = [number for number, line in enumerate(caller.read_text().splitlines(), 1)
                if token in line and not line.lstrip().startswith("#")]
        check(len(made) == len(read) == 1, function)
        pairs.append(dict(function=function, tasks=tasks, producer=str(producer.relative_to(root)),
                          definition=made[0], consumer=str(caller.relative_to(root)), use=read[0]))
        for task in tasks:
            capabilities[task-1]["pairs"].append(len(pairs))
    traffic = index["TRAFFIC_TASKS"]
    check(set(traffic) <= set(operations), "unknown traffic code")
    for op, tasks in traffic.items():
        for number in tasks:
            capabilities[number-1]["traffic"].append(op)
    # 源码词法上界。共用的分支不判定具体模式，局部函数、动态加载、函数值传递仍需逐条检查。
    blocks = {}
    for path in sorted((gap/"gap").glob("*.gi")):
        code = path.read_text()
        for match in re.finditer(r"^(?:InstallGlobalFunction\((\w+), *function|\b(\w+)\s*:= function).*?^end(?:\);|;)",code,re.S|re.M):
            label = match[1] or match[2]
            blocks[label] = re.sub(r"#[^\n]*", "", match[0])
    def possible(source):
        initial = set(re.findall(r"\b[A-Za-z]\w*\b",re.sub(r"#[^\n]*", "", source)))
        all_words = initial.copy()
        linked = initial & blocks.keys()
        queue = list(linked)
        while queue:
            current = queue.pop()
            words = set(re.findall(r"\b[A-Za-z]\w*\b",blocks[current]))
            queue.extend((words & blocks.keys()) - linked)
            linked.update(words & blocks.keys())
            all_words.update(words)
        return sorted(initial & blocks.keys()), sorted(all_words & set(required))
    for pair in pairs:
        check(pair["function"] in blocks, pair["function"])
        pair["possible_required_symbols"] = possible(pair["function"])[1]
    op_table = {}
    branches = list(re.finditer(r"^    (?:if|elif) op([^\n]*?) then", service, re.M))
    for offset, entry in enumerate(branches):
        stop = branches[offset+1].start() if offset+1 < len(branches) else service.index('Error("unknown action operation')
        branch = service[entry.start():stop]
        endpoints, symbols = possible(branch)
        codes = list(map(int,re.findall(r"\d+",entry[1])))
        for code in codes:
            check(code not in op_table, "duplicate dispatch")
            name = operations[code-1]
            op_table[code] = dict(name=name, branch=1+service[:entry.start()].count("\n"),
                                 shared_branch=len(codes)>1, endpoints=endpoints,
                                 possible_required_symbols=symbols,
                                 tasks=traffic.get(name, []))
    check(set(op_table) == set(range(1,len(operations)+1)), "dispatch coverage")
    summary = dict(registered=len(operations), finite_requirements=len(required),
                   transaction_modes=len(widths), pairs=len(pairs),
                   capabilities_with_pairs=sum(bool(c["pairs"]) for c in capabilities),
                   direct_traffic_names=len(traffic),
                   capabilities_with_traffic=sum(bool(c["traffic"]) for c in capabilities),
                   by_target={key:dict(total=len(rows),linked=sum(bool(c["pairs"]) for c in rows),
                                       mapped=sum(bool(c["traffic"]) for c in rows))
                              for key in sorted(set(c["owner"] for c in capabilities))
                              for rows in [[c for c in capabilities if c["owner"] == key]]},
                   no_direct_mapping=sorted(set(operations)-traffic.keys()))
    return dict(summary=summary, finite_requirements=required, operations=list(op_table.values()),
                pairs=pairs, capabilities=capabilities)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("contract",type=Path)
    args = parser.parse_args()
    print(json.dumps(inventory(args.source,args.contract), ensure_ascii=False,indent=2))
