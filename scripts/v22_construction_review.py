"""Independent, post-run evidence for articles 13, 39, 44, 45 and 46.

The tables are visible only to this reviewer. A test can witness several
requirements. Count each physical invocation and each assertion only once.
The result does not confer application, dispatch, causal or progress credit.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts import v22_capabilities as index
from scripts.v22_blind_reads import parse_layers
from scripts.v22_capabilities import evidence_file, require

PLAN = "8feaf9532505f71d498bd326e56950cc66e04844"
REFERENCES = {
    11: "eceb34a2b4818dcc82f0c8ad7e05f97f5ee6038fa6eb16354559279eb1b29576",
    13: "9796e48a71eba37b851b1037dca017c0248f767a9bb96fb87ad02c75328d74d4",
    44: "be28395639411ec5cab25c5a8ea840ace7de0ad207aaa37b54e96b68ec8852c5",
    45: "1784bd3c5c5c8e77fd7826014b2e1fc8842c18686c88f7c6f5139a4cc660128c",
    46: "e925627f0768917569242dd1c10a8d9337806aefb1b26d735e0f8360cd4be88e",
}
# Independently matched on the two hosts. Includes each archive digest,
# teacher occurrence, derived term and alias, both baselines and per-game
# holdout counters. Transport clocks and bytes are accounted separately.
FIXED = "1d2d30feaf61168f29ec5ebb01121a2baa69107e10680414aa36408707351ad2"

# Keys here are retrospective test titles, never names offered to a learner.
PROBES = {
    "finite_presentations": {
        "path": "有向重边、按需路径与方程",
        "internal": "内部范畴、预层、可表性、元素投影与内部函子",
        "action": "作用、缺测及先后文稳定性",
        "over": "切片、换基、可追溯的多后继",
        "glue": "有标签余积、推出、识别与悬边检查",
        "bind": "成员实际位置重绑",
        "refine": "真实异答约束导出守卫修订",
    },
    "finite_capabilities": {"term": "去名程序的闭包、时点、按用途读取与撤证"},
    "portfolio": {"clients": "独立消费者共用生成定义"},
    "generated_control": {
        "natural": "共同签名上的自然性", "relation": "关系合成只联结同一中间对象",
        "fiber": "完整命令纤维区分可达", "risk": "只对后续决定的风险变化计收益",
    },
    "generated_reads": {
        "first": "从首笔真实差分生成未列名的读数",
        "past": "同画面同命令的不同后继",
        "joint": "假设接收集合有三重冲突",
        "feedback": "压缩读法跨命令失败",
        "remove": "缺失不是反例，联合删除只有真实异答才给资格",
        "transfer": "同前缀不同命令，未提供成员与问题的角色迁移",
    },
    "generated_routes": {
        "issue": "问题来自真实分歧，固定前缀去掉新供方",
        "reverse": "目标原像不混配无共同来源的成员",
        "handoff": "只付当前一步，逐相位保护",
    },
    "generated_methods": {"method": "去名修订、真实来源分离、双推出、内部函子、九种纯递归执行"},
}
# One row per requirement in the pinned document. Each reference joins to
# an actual passed section, with its invocation, log, source and count.
MAPPING = {
    "representations": (32, ["path", "path", "internal", "path natural", "action", "internal"]),
    "constructions": (45, ["path", "path", "action", "over", "over bind", "internal",
                           "glue", "natural path", "relation", "glue method", "internal", "internal method"]),
    "operations": (66, ["path term", "joint over", "action fiber", "glue", "term relation",
                        "bind natural", "term method", "action past refine"]),
    "directions": (13, ["first bind", "past feedback", "joint remove", "transfer",
                        "term clients", "risk issue", "fiber relation", "reverse fiber",
                        "handoff relation", "method"]),
}
SCHEMES = ("cata", "para", "histo", "zygo", "ana", "apo", "futu", "hylo", "chrono")


def reference(root, number):
    paths = sorted(root.glob(f"{number}-*.md"))
    require(len(paths) == 1, f"missing or ambiguous article {number}")
    evidence_file(root.resolve(), paths[0].name, REFERENCES[number])
    return paths[0]


def controls(data):
    measured = {k: v for k, v in data.items() if k != "traffic"}
    fingerprint = sha256(json.dumps(measured, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(fingerprint == FIXED, "fixed comparison, holdout, program or source changed")
    require(all(type(data["traffic"][k]) is int and data["traffic"][k] > 0
                for k in ("startup_ns", "runtime_ns", "sent", "received")), "missing native call accounting")
    return dict(digest=fingerprint, source=data["source"], archives=len(data["archives"]),
                full=data["fixed"]["totals"], training=len(data["training"]),
                patterns=len(data["program"]["domain"]), functions=data["functions"],
                judgments=len(data["program"]["roots"]), new_inputs=len(data["fresh"]),
                holdout=data["checks"], traffic=data["traffic"])


def summaries(raw, record):
    sections = []
    for line, text in enumerate(raw.decode("utf-8").splitlines(), 1):
        match = re.fullmatch(r"(.+?)\s*\|\s*(\d+)\s+(\d+)\s+[\dm.]+s\s*", text)
        if match:
            label, count, total = match.groups()
            require(int(count) == int(total) > 0, "failed or empty Julia section")
            sections.append(dict(line=line, title=label.strip(), assertions=int(count)))
    require(len(sections) == record["sections"] and
            sum(s["assertions"] for s in sections) == record["passed"] > 0,
            "inconsistent Julia section counts")
    return sections


def probe_rows(suite, sections, source):
    probes = {}
    for key, title in PROBES[suite].items():
        matches = [r for r in sections if r["title"].startswith(title)]
        titles = {r["title"] for r in matches}
        require(len(titles) == 1 and next(iter(titles)) in source, "missing or ambiguous section "+key)
        probes[key] = dict(suite=suite, title=matches[0]["title"], log_lines=[r["line"] for r in matches])
    return probes


def align(text, modes, probes):
    groups = {}
    lines = text.splitlines()
    for family, (start, selectors) in MAPPING.items():
        rows = []
        for number, selector in enumerate(selectors, start):
            cells = [x.strip() for x in lines[number-1].split("|")[1:-1]]
            title = cells[1].split("。")[0] if family == "representations" else cells[0]
            keys = selector.split()
            require(all(k in probes for k in keys), "unwitnessed construction "+title)
            rows.append(dict(line=number, claim=title, test_sections=keys, evidence="finite_regression"))
        groups[family] = rows
    groups["recursion"] = [dict(claim=title, mode=tag, test_sections=["method"],
                                evidence="restoration_and_pure_execution")
                           for title, tag in zip(modes, SCHEMES, strict=True)]
    return groups


def recursive_source(source, tests):
    match = re.search(r"const REVISION_SCHEMES=\(([^)]+)\)", source)
    require(match and tuple(re.findall(r":(\w+)", match[1])) == SCHEMES and
            all(item in tests for item in ("for scheme in T.REVISION_SCHEMES", "v.effects==0", "v.sources==",
                                           "generation=2", ".status==:withdrawn", ".status===:unknown",
                                           "T.revision_value(joint,[2,4],:apo")), "incomplete recursive regression")


def review(root, papers, build):
    root = root.resolve(strict=True)
    evidence, status = index.stage(root)
    require(evidence["stage"] == "regression" and evidence["build"] == build and evidence["scope"]
            and not index.stage_result(status)["issues"], "missing or different regression")
    commands = index.command_chain(root, status, build)
    sources = {s: f"tests/julia/v22_{s}.jl" for s in PROBES}
    engine = "julia/TddESCat/src/RevisionPrograms.jl"
    frozen = index.snapshot(build, sorted([*sources.values(), engine]))
    require(set(frozen) == set(sources.values()) | {engine}, "missing test sources")
    probes, suites = {}, {}
    for suite, path in sources.items():
        filename = f"julia-v22_{suite}.command.json"
        invocation, content = evidence_file(root, filename)
        record = json.loads(content)
        log, raw = evidence_file(root, record["log"], record["log_sha256"])
        sections = summaries(raw, record)
        source = frozen[path].decode()
        if suite == "generated_methods":
            recursive_source(frozen[engine].decode(), source)
        found = probe_rows(suite, sections, source)
        require(probes.keys().isdisjoint(found), "duplicate section")
        probes.update(found)
        suites[suite] = dict(command=invocation, path=path, sha256=sha256(frozen[path]).hexdigest(),
                             log=record["log"], log_sha256=log, sections=sections)
    native, raw = evidence_file(root, "v22_finite_terms.command.json")
    record = json.loads(raw)
    require(record["result"] == "v22_finite_terms.json" and record["code"] == 0,
            "unbound native comparison")
    result, raw = evidence_file(root, record["result"], record["sha256"])
    measured = controls(json.loads(raw))
    refs = {number: reference(papers, number) for number in REFERENCES}
    _, modes = parse_layers(refs[13].read_text(encoding="utf-8"))
    groups = align(refs[45].read_text(encoding="utf-8"), modes, probes)
    lines = {(probe["suite"], line) for probe in probes.values() for line in probe["log_lines"]}
    used = Counter()
    for suite, trace in suites.items():
        for section in trace["sections"]:
            if (suite, section["line"]) in lines:
                used.update(physical_sections=1, assertions=section["assertions"])
    require(used["physical_sections"] == len(lines), "lost or duplicated physical section")
    return dict(plan=PLAN, articles=REFERENCES, stage=evidence, commands=commands, suites=suites,
                finite=dict(command=native, result=result, **measured), sections=probes, groups=groups, counts=used,
                scheme_source=dict(path=engine, sha256=sha256(frozen[engine]).hexdigest()),
                online_use=None, causal_improvement=None, progress=None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("regression", type=Path)
    parser.add_argument("--papers", type=Path, required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = review(args.regression, args.papers, args.build)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
    print(json.dumps(report["counts"]))
