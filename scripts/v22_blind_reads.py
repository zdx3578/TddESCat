"""离线盲验。先封存原件复核结果，再打开第 11、13 篇参照表。

这个模块不向学习、出令或结算路径提供程序、问题、答案或图式。
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v22_blind_evidence import PaidEvidence, detail, fingerprint


GRADES = ("no_opportunity", "uncovered", "partial", "equivalent")


def require(condition, message):
    if not condition:
        raise ValueError("blind review: " + message)


def numbers(cell):
    if cell in ("外部", "尚无必需项"):
        return set()
    values = cell.split("、")
    require(all(v.isdigit() for v in values), "unknown reference cell")
    result = set(map(int, values))
    require(len(result) == len(values), "duplicate edge")
    return result


def parse_table(text, sizes=(63, 11, 20, 189, 140)):
    names, membership, tools, views, goals, groups = {}, {}, {}, {}, {}, {}
    graph, inverse, feedback = {}, {}, {}
    mode = heading = None
    for line in text.splitlines():
        if match := re.fullmatch(r"## ([0-9]+)　(.+)", line):
            heading = int(match[1])
            require(heading not in views, "duplicate view")
            views[heading] = match[2]
        if not line.startswith("| "):
            continue
        cells = [item.strip() for item in line.split("|")[1:-1]]
        label = cells[0]
        if label in ("维度与名称", "维度", "范畴组"):
            mode = label
        elif re.fullmatch(r"\d{2}", label):
            i = int(label)
            require(mode == "范畴组" and i not in tools, "invalid category row")
            tools[i] = numbers(cells[2])
        elif re.match(r"\d{2}　", label):
            i = int(label[:2])
            require(len(cells) == 5 and all(cells), "unfinished reference")
            if mode == "维度与名称":
                require(i not in names and heading is not None, "missing view or duplicate dimension")
                names[i] = label.rsplit("（", 1)[-1].rstrip("）")
                membership[i] = heading
                groups[i] = numbers(cells[2])
                goals[i] = cells[4]
                graph[i] = numbers(cells[1])
            else:
                require(mode == "维度" and i not in inverse and label[3:] == names.get(i), "mismatched reference")
                inverse[i] = numbers(cells[1])
                feedback[i] = numbers(cells[3])
    n, v, t, d, f = sizes
    ids = set(range(1, n+1))
    require(set(names) == set(inverse) == set(feedback) == ids and len(set(names.values())) == n and
            set(views) == set(range(1, v+1)) == set(membership.values()) and set(tools) == set(range(1, t+1)),
            "incomplete reference domains")
    for i in ids:
        require(graph[i] <= ids and feedback[i] <= ids and groups[i] and groups[i] <= set(tools), "unknown vertex")
        require(inverse[i] == {k for k in ids if i in graph[k]}, "changed dependency orientation")
    for k in tools:
        require(tools[k] == {i for i in ids if k in groups[i]}, "invalid reverse category index")
    deps = {(names[j], names[i]) for i in ids for j in graph[i]}
    returns = {(names[i], names[j]) for i in ids for j in feedback[i]}
    require((len(deps), len(returns)) == (d, f), "changed incidence counts")
    return dict(names=names, membership=membership, tools=tools, views=views, goals=goals, groups=groups,
                dependencies=deps, feedback=returns)


def parse_layers(text):
    layers = re.findall(r"^### [1-7]　.+?（(.+?)）$", text, re.MULTILINE)
    modes = re.findall(r"^\| [^|]* \| ([A-Za-z]+morphism（[^）]+）) \|", text, re.MULTILINE)
    require(len(set(layers)) == len(layers) == 7 and len(set(modes)) == len(modes) == 9,
            "layer or recursive scheme reference changed")
    return layers, modes


def register(table, key, status, example):
    row = table.setdefault(key, dict(status="no_opportunity", examples=0, by_grade=Counter(), example=None))
    row["examples"] += 1
    row["by_grade"][status] += 1
    if GRADES.index(status) > GRADES.index(row["status"]):
        row.update(status=status, example=example)


def resolution(table, key):
    return table.get(key, dict(status="no_opportunity", examples=0, by_grade={}, example=None))


class Measurements:
    """Align only verified effects. Co-occurrence is never a dependency."""

    def __init__(self):
        self.dimensions = {}
        self.dependencies = {}
        self.feedback = {}
        self.notices = {}
        self.revisions = {}
        self.completed = set()
        self.classes = {}
        self.collisions = {}
        self.totals = Counter()
        self.layers = {}
        self.evidence = PaidEvidence(self)

    def edge(self, key, grade, evidence, *, feedback=False):
        register(self.feedback if feedback else self.dependencies, key, grade, evidence)

    def observe(self, evidence, *names, status="partial"):
        for name in names:
            register(self.dimensions, name, status, evidence)

    def window(self, trace, where):
        """Project away order and compare the raw observations in that fiber."""
        require(trace["event"] == where["event"], "unbound window")
        example = dict(where, projection=trace)
        hidden, pair = trace["hidden"], trace["pair"]
        require(hidden is not None or pair is not None, "empty window evidence")
        if hidden is not None:
            require(hidden["phase"] > 0 and hidden["observed"] not in (hidden["prior"], hidden["endpoint"])
                    and (not trace["equal_frames"] or hidden["prior"] == hidden["endpoint"]),
                    "no actual omitted value")
            self.observe(example, "可观察性", "时序与相位", status="equivalent")
            register(self.dependencies, ("时序与相位", "转移语义"), "equivalent", example)
            self.totals["events_with_intermediate_loss"] += 1
            if trace["equal_frames"]:
                self.totals["equal_frames_with_loss"] += 1
                self.collisions.setdefault("equal_frames", example)
        if pair is not None:
            require(pair["phase"] > 0 and len(pair["points"]) == len(pair["observed"]) == 2 and
                    pair["points"][0] != pair["points"][1] and pair["observed"][0] != pair["observed"][1] and
                    (not trace["equal_frames"] or pair["prior"] == pair["endpoint"]),
                    "pair has no observed member distinction")
            self.observe(example, "组成尺度", "时序与相位", status="equivalent")
            register(self.dependencies, ("时序与相位", "组成尺度"), "equivalent", example)
            register(self.dependencies, ("组成尺度", "关系结构"), "partial", example)
            self.totals["events_with_split_members"] += 1
            self.collisions.setdefault("different_words", example)

    def impact(self, record, where):
        example = dict(where, witness=record)
        unique = record["replacement"] is None
        complete = record.get("complete", True)
        require(record["source"] != record["conflict"] and record["loss"] in ("output", "domain") and
                record["replacement"] in (None, "alias", "key") and record["count"] > 0, "invalid guard deletion")
        grade = "partial" if not complete else "equivalent" if unique else "uncovered"
        if "measured" in record:
            measured, prior, output = record["measured"], record["priors"], record["outputs"]
            require(len(measured) == len(prior) == len(output) == 2 and measured[0] == record["value"] and
                    measured[1] not in (measured[0], -1) and record["lost_supports"] >= 1 and
                    ((prior[0] != prior[1]) if record["loss"] == "domain" else
                     (prior[0] == prior[1] and output[0] != output[1])), "changed loss witness")
            if record["kind"] == "pixel":
                register(self.dependencies, ("参照系", "属性生成"), grade, example)
            if record["loss"] == "domain":
                register(self.dependencies, ("适用范围", "抽象粗细"), grade, example)
            if record["lost_supports"] == 1:
                # This is the sole old row requiring the guard under the
                # retained key. Other keys still prevent a necessity claim.
                register(self.dependencies, ("发生身份", "证据来源"), grade, example)
            if unique and complete:
                register(self.dependencies, ("证明义务", "数据依赖"), "partial", example)
        register(self.dependencies, ("属性生成", "抽象粗细"), grade, example)
        key = "unmeasured_guards" if not complete else "essential_guards" if unique else "substituted_guards"
        self.totals[key] += record["count"]
        if unique and complete:
            self.observe(example, "属性生成", "抽象粗细", status="equivalent")
        if record["lag"] > 0:
            self.observe(example, "时序与相位", "状态记忆")
            origin = record.get("lag_origin")
            require(origin and len(set(origin)) == 2, "history used before a direct input collision")
            if unique and complete and record["direct_collision"]:
                self.observe(example, "状态记忆", status="equivalent")
                register(self.dependencies, ("时序与相位", "状态记忆"), "equivalent", example)
                register(self.dependencies, ("时序与相位", "属性生成"), "equivalent", example)
                register(self.dependencies, ("抽象粗细", "状态记忆"), "equivalent", example)
                self.collisions.setdefault("state", example)
        key = (record["kind"], record["lag"], record["loss"], record["replacement"], complete)
        group = self.classes.setdefault(key, dict(kind=record["kind"], lag=record["lag"], loss=record["loss"],
                                                 substitute=record["replacement"], complete=complete,
                                                 count=0, example=example))
        group["count"] += record["count"]

    def notice(self, feedback, where):
        game, step, event = where["game"], where["step"], where["event"]
        link = ("抽象粗细", "属性生成")
        for r in feedback["received"]:
            key = game, r["id"]
            require(r["loss"] == event != r["source"] and key not in self.notices, "feedback receipt changed")
            if "removed" in r:
                require(r["id"] == "generated-feedback/"+fingerprint([r["scope"], event]) and
                        r["removed"] and r["prior"] != r["value"], "changed loss claim")
            self.notices[key] = step, r
            register(self.feedback, link, "partial", dict(where, received=r))
            register(self.feedback, ("抽象粗细", "知识维护"), "partial", dict(where, received=r))
            self.observe(where, "知识维护", "修订对象")
            for prior in ("适用范围", "证据来源", "判断状态"):
                register(self.dependencies, (prior, "知识维护"), "partial", dict(where, received=r))
        for r in feedback["processed"]:
            source = game, r["notice"]
            key = game, r["revision"]
            require(source in self.notices and key not in self.revisions and
                    self.notices[source][0] < step and self.notices[source][1]["loss"] == r["loss"] and
                    r["processed"] == event, "unbound feedback processing")
            if "removed" in self.notices[source][1]:
                require(r["revision"] == "generated-correction/"+fingerprint([r["notice"], r["guard"]])
                        and r["guard"] in self.notices[source][1]["removed"], "foreign correction")
            self.revisions[key] = step, r
            self.observe(where, "学习规则", "反馈闭合")
            register(self.dependencies, ("实际结果", "修订对象"), "partial", dict(where, processed=r))
            register(self.dependencies, ("修订对象", "学习规则"), "partial", dict(where, processed=r))
        same_answer = Counter((site, item["predicted"]) for item in feedback["reused"] for site in item["sites"])
        for use in feedback["reused"]:
            key = game, use["revision"]
            require(key in self.revisions and key not in self.completed, "unprocessed or repeated correction")
            earlier, r = self.revisions[key]
            origin = self.notices[game, r["notice"]][1]
            require(earlier < step and use["event"] == event and use["sites"] == origin["sites"] and
                    all(use[k] == r[k] for k in ("notice", "processed", "loss")) and
                    len(use["actual"]) == len(use["sites"]) > 0 and
                    use["predicted"] != use["without"] and
                    use["actual"].count(use["predicted"]) == use["improved"] and
                    use["actual"].count(use["without"]) == use["regressed"], "false suppression comparison")
            self.completed.add(key)
            require(len(set(use["sites"])) == len(use["sites"]), "duplicated corrected member")
            # Withhold just this notice. Other independently purchased
            # corrections at the same occurrence still get their answers.
            exclusive = [v for site, v in zip(use["sites"], use["actual"], strict=True)
                         if same_answer[site, use["predicted"]] == 1]
            gain, loss = exclusive.count(use["predicted"]), exclusive.count(use["without"])
            evidence = dict(where, received=origin, processed=r, reused=use, unique=len(exclusive),
                            substituted=len(use["sites"])-len(exclusive), unique_gain=gain, unique_loss=loss)
            self.totals.update(revision_improved=use["improved"], revision_regressed=use["regressed"],
                               unique_revision_improved=gain, unique_revision_regressed=loss)
            if not exclusive:
                self.totals["substituted_corrections"] += 1
                self.collisions.setdefault("correction_substitution", evidence)
                continue
            if "removed" in origin:
                require(use["without"] == origin["value"] and use["predicted"] == origin["prior"] and
                        origin["source"] != origin["loss"] != r["processed"] != event, "detached correction use")
                self.edge(("实际结果", "转移语义"), "equivalent", evidence, feedback=True)
                self.edge(("学习规则", "抽象粗细"), "equivalent", evidence, feedback=True)
                self.edge(("修订对象", "学习规则"), "equivalent", evidence, feedback=True)
                self.edge(("实际结果", "修订对象"), "equivalent", evidence)
                self.edge(("实际结果", "学习规则"), "partial", evidence)
                self.edge(("判断状态", "学习规则"), "partial", evidence)
                self.edge(("结构保持", "修订对象"), "partial", evidence)
                self.edge(("实际结果", "独立对照"), "partial", evidence)
                self.edge(("独立对照", "改善归因"), "partial", evidence)
                self.edge(("改善归因", "反馈闭合"), "partial", evidence)
                self.observe(evidence, "修订对象", "反馈闭合", status="equivalent")
            self.edge(link, "equivalent", evidence, feedback=True)
            self.edge(("抽象粗细", "知识维护"), "equivalent", evidence, feedback=True)
            self.edge(("知识维护", "反馈闭合"), "equivalent", evidence)
            self.edge(("独立对照", "学习规则"), "partial", evidence)
            self.collisions.setdefault("correction", evidence)
            self.observe(evidence, "反馈闭合", "独立对照", "改善归因")

    def consume(self, game, row):
        where = dict(game=game, event=row["event"], before=row["before"], step=row["step"])
        self.evidence.consume(row, where)
        self.totals["steps"] += 1
        self.observe(where, "所指领域", "发生身份", "适用范围", "信息时点", "采样与编码",
                     "证据来源", "动作落实", "实际结果", "实现状态", "机会覆盖")
        register(self.layers, "真实证据", "partial", where)
        if row["boundary"] != "continuous":
            self.observe(where, "停止与恢复", "判断状态")
        if row.get("projection"):
            self.observe(where, "角色绑定", "索引与召回", "物理表示")
        if row.get("refused"):
            self.observe(where, "资格判断", "效应约束", "决定权限")
        if row.get("payments") or row.get("pairs"):
            self.observe(where, "目标来源", "备选生成")
        if row.get("changes"):
            self.observe(where, "可观察性", "转移语义", "时序与相位")
        if row.get("comparisons"):
            self.observe(where, "独立对照")
        read = row.get("generated_reads")
        if read:
            require(read["event"] == row["event"] and read["before"] == row["before"], "foreign read")
            counts = read["counts"]
            self.totals.update({"reader_"+k: v for k, v in counts.items()})
            evidence = dict(where, source=read["seal"])
            if counts.get("candidates"):
                self.observe(evidence, "组成尺度", "关系结构", "角色绑定", "参照系")
                register(self.layers, "范畴结构", "partial", evidence)
            if counts.get("omissions") or counts.get("phase_uses"):
                self.observe(evidence, "时序与相位", "可观察性", "问题生成")
            if counts.get("inseparable") or counts.get("missing_read"):
                self.observe(evidence, "状态记忆", status="uncovered")
            if counts.get("repairs"):
                self.observe(evidence, "构造问题", "属性生成", "问题生成", "结构保持", "构造深度")
                register(self.layers, "递归构造", "partial", evidence)
            if counts.get("deletions"):
                self.observe(evidence, "证明义务", "数据依赖", "抽象粗细", "独立对照")
            if counts.get("derived_uses"):
                self.observe(evidence, "消费用途", "语义解释", "判断状态")
                register(self.layers, "认知能力", "partial", evidence)
            if counts.get("reused"):
                self.observe(evidence, "知识维护", "索引与召回")
                register(self.layers, "知识组织", "partial", evidence)
            if read.get("window_loss") is not None:
                self.window(read["window_loss"], evidence)
            for item in read.get("impacts", []):
                self.impact(item, evidence)
            self.notice(read.get("feedback", dict(received=[], processed=[], reused=[])), where)
        capability = row.get("capability") or {}
        if capability.get("uses"):
            self.observe(where, "签名与语法", "语义解释", "消费用途", "数据依赖", "主张强度")
            if capability.get("errors") and capability.get("needed"):
                self.observe(where, "自我预报", "独立对照", "物理表示")
                register(self.layers, "世界、认知与计算模型", "partial", where)
        route = row.get("generated_route") or {}
        if route.get("experiments"):
            self.observe(where, "问题生成", "备选生成", "干预与因果")
        if route.get("plans"):
            self.observe(where, "策略跨度", "保护与风险", "目标来源")
        if route.get("served"):
            self.observe(where, "资格判断", "优先与注意", "决定权限")
        method = row.get("generated_methods") or {}
        if method.get("published"):
            self.observe(where, "学习规则", "方法谱系", "构造深度", "递归方式")
        if method.get("used"):
            self.observe(where, "方法谱系", "递归深度", "知识维护")
        if method.get("unseen") or method.get("new_role"):
            self.observe(where, "相对新颖性", "迁移与泛化")
        if method.get("revised"):
            self.observe(where, "反思阶次", "修订对象", "反馈闭合")
            register(self.layers, "递归自我改进", "partial", where)


def digest(path):
    with path.open("rb") as file:
        checksum = sha256()
        while chunk := file.read(1 << 20):
            checksum.update(chunk)
    return checksum.hexdigest()


def trajectories(directory, *, preview=False, guards=None, recurrences=None, observations=None):
    """Freeze each source identity before opening any descriptive reference."""
    files = []
    seen = set()
    ledger = Measurements()
    for path in sorted(directory.rglob("steps.json")):
        summary = path.with_name("summary.json")
        if not summary.is_file():
            continue
        hashes = [digest(path), digest(summary)]
        totals = json.loads(summary.read_bytes())
        if not {"game", "actions", "windows"} <= set(totals):
            continue
        game = totals["game"]
        require(game not in seen and (preview or not totals["partial"]), "repeated or partial game")
        seen.add(game)
        rows = json.loads(path.read_bytes())
        auxiliary = {name: path.with_name(name+".json") for name in
                     ("audit", "uses", "deletions", "law_history", "handoffs") if path.with_name(name+".json").is_file()}
        checksums = {name: digest(p) for name, p in auxiliary.items()}
        stamp = totals.get("receipt_evidence")
        if stamp is not None:
            keys = ("uses", "deletions", "law_history", "handoffs")
            require(set(keys) <= checksums.keys(), "missing sealed receipt")
            parts = [["steps.json", hashes[0]], *[[k+".json", checksums[k]] for k in keys]]
            require(stamp == fingerprint(parts), "changed independent receipt file")
        if totals.get("trusted_source") == "archived_dispatch_only":
            data = json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
            require(sha256(data).hexdigest() == totals["commitments"], "different archived reader commitments")
        elif path.with_name("audit.json").is_file():
            audit = json.loads(path.with_name("audit.json").read_bytes())
            require(audit["game"] == game and audit["commitment_sha256"] == totals["commitments"],
                    "detached game commitments")
        else:
            require(preview, "sealed audit required outside diagnostics")
        require(len(rows) == totals["actions"] and len({r["event"] for r in rows}) == len(rows) and
                all(r["step"] == i for i, r in enumerate(rows, 1)), "missing, repeated or reordered step")
        require(len(totals["windows"]) == (len(rows)+4)//5, "wrong window coverage")
        accumulated = Counter()
        for i, w in enumerate(totals["windows"]):
            first, last = 5*i+1, min(5*i+5, len(rows))
            require((w["first"], w["last"], w["checked"], w["tail"]) ==
                    (first, last, last-first+1, last-first < 4), "missing actions in audit window")
            actual = Counter()
            for row in rows[first-1:last]:
                actual.update((row.get("generated_reads") or {}).get("counts", {}))
            require(actual == Counter(w.get("generated_reads", {})), "lost window evidence")
            accumulated.update(actual)
            where = dict(game=game, first=first, last=last)
            ledger.observe(where, "监控时机", "执行调度")
            if w.get("phases_ns"):
                ledger.observe(where, "资源代价")
        require("generated_reads" not in totals or accumulated == Counter(totals["generated_reads"]),
                "detached generated-reader totals")
        known = set()
        for row in rows:
            read = row.get("generated_reads") or {}
            for item in read.get("impacts", ()):
                origins = set(item.get("lag_origin") or ())
                require({item["source"], item["conflict"]} | origins <= known, "future or absent source")
            for notice in read.get("feedback", {}).get("received", ()):
                require(notice["source"] in known, "feedback without a prior actual use")
            ledger.consume(game, row)
            known.add(row["event"])
        if "uses" in auxiliary or "deletions" in auxiliary or any(row.get("payments") for row in rows):
            require({"uses", "deletions", "law_history", "handoffs"} <= auxiliary.keys(),
                    "missing paid object history")
            ledger.evidence.objects(game, rows, *(json.loads(auxiliary[name].read_bytes())
                                    for name in ("uses", "deletions", "law_history", "handoffs")))
        if guards is not None:
            guards.attach(ledger, totals, hashes[1], rows)
        if recurrences is not None:
            recurrences.attach(ledger, game, rows)
        if observations is not None:
            observations.attach(ledger, totals, rows)
        require(hashes == [digest(path), digest(summary)] and
                checksums == {name: digest(p) for name, p in auxiliary.items()},
                "audit source changed while scanning")
        files.append(dict(game=game, actions=len(rows), path=str(path.relative_to(directory)),
                          steps=hashes[0], summary=hashes[1], commitments=totals.get("commitments"),
                          partial=totals["partial"], auxiliary=checksums, receipt_evidence=stamp,
                          source=totals.get("trusted_source", "reviewed_decisions" if stamp else
                                            "verified_audit_only" if "audit" in auxiliary else "diagnostic")))
    require(files, "missing sealed per-game steps")
    return ledger, files


def grade_counts(rows):
    counts = Counter(r["status"] for r in rows)
    return {grade: counts[grade] for grade in GRADES}


def report(ledger, reference, layers, modes):
    names = reference["names"]

    def missing_edge(a, b, *, feedback):
        # A missing retrospective assertion is not a zero-opportunity trial.
        # Only an observed, scoped probe can establish a missing trigger.
        missing = {k: ledger.evidence.absent(k) for k in (a, b) if k not in ledger.dimensions}
        if any(r["status"] == "unverified" for r in missing.values()):
            return detail("unverified", "unmeasured_endpoint")
        if missing:
            return dict(detail("no_opportunity", "measured_zero_opportunities"), endpoints=list(missing))
        return detail("unverified", "unlinked_feedback" if feedback else "no_isolated_effect")

    def relations(table, expected):
        return [dict(source=a, target=b, **(table.get((a, b)) or
                     missing_edge(a, b, feedback=table is ledger.feedback))) for a, b in sorted(expected)]

    dimensions = [dict(index=i, name=name, view=reference["membership"][i], purpose=reference["goals"][i],
                       **(ledger.dimensions.get(name) or ledger.evidence.absent(name)))
                  for i, name in sorted(names.items())]
    dependencies = relations(ledger.dependencies, reference["dependencies"])
    feedback = relations(ledger.feedback, reference["feedback"])
    stages = [dict(layer=name, **(ledger.layers.get(name) or detail("unverified", "unmeasured_layer")))
              for name in layers]
    families = dict(dimensions=dimensions, dependencies=dependencies, feedback=feedback, layers=stages)
    unresolved = {k: Counter(v["reason"] for v in values if v["status"] == "unverified")
                  for k, values in families.items()}
    views = [dict(index=i, name=name, dimensions=grade_counts([r for r in dimensions if r["view"] == i]),
                  unresolved=sum(r["status"] == "unverified" and r["view"] == i for r in dimensions))
             for i, name in sorted(reference["views"].items())]
    categories = [dict(index=k, dimensions=grade_counts([r for r in dimensions if r["index"] in ids]),
                       unresolved=sum(r["status"] == "unverified" and r["index"] in ids for r in dimensions))
                  for k, ids in sorted(reference["tools"].items())]
    unexpected = dict(dimensions=[dict(name=k, **ledger.dimensions[k])
                                  for k in sorted(set(ledger.dimensions)-set(names.values()))],
                      layers=[dict(layer=k, **ledger.layers[k]) for k in sorted(set(ledger.layers)-set(layers))],
                      dependencies=relations(ledger.dependencies, set(ledger.dependencies)-reference["dependencies"]),
                      feedback=relations(ledger.feedback, set(ledger.feedback)-reference["feedback"]),
                      concrete_programs=list(ledger.classes.values()), projections=ledger.collisions,
                      paid_constructions=ledger.evidence.reader_examples,
                      prior_program_exhaustion="unverified", new_math_primitive="unverified")
    root = Path(__file__).resolve().parents[1]
    references = ["julia/TddESCat/src/RevisionPrograms.jl", "tests/julia/v22_generated_methods.jl",
                  "julia/TddESCat/src/RevisionPublication.jl", "tests/julia/v22_revision_publication.jl"]
    recursion = dict(modes=modes, status="requires_independent_method_regression",
                     references={p: digest(root/p) if (root/p).is_file() else None for p in references})
    return dict(grades=dict(equivalent="在给定用途和实测支持上独立复得删项影响或完整反馈",
                            partial="有具体发生，尚缺完整的删除、替代或后续再用见证",
                            uncovered="已有检验机会，证据未能成立或存在替代",
                            no_opportunity="专项探针已运行，实测范围内相关触发次数为零"),
                unresolved=dict(meaning="暂不入四栏，缺少专项取证、无法归因或未形成可查闭环",
                                counts={k: sum(v.values()) for k, v in unresolved.items()},
                                reasons=unresolved, observations=ledger.evidence.unresolved),
                outcome_history=ledger.evidence.outcome_history,
                probes=dict(receipts=ledger.evidence.module_rows, checked=ledger.evidence.probes,
                            triggered=ledger.evidence.opportunities),
                counts=dict(dimensions=grade_counts(dimensions), dependencies=grade_counts(dependencies),
                            feedback=grade_counts(feedback), layers=grade_counts(stages)),
                dimensions=dimensions, dependencies=dependencies, feedback=feedback, views=views,
                layers=stages, groups=categories, recursion=recursion, outside=unexpected,
                observed=dict(ledger.totals, notices=len(ledger.notices), revisions=len(ledger.revisions),
                              completed=len(ledger.completed)))


def review(directory, reference, layers, *, preview=False, guards=None, guard_sha256=None,
           signals=None, signal_sha256=None, later=None, later_sha256=None,
           recurrences=None, recurrence_sha256=None, observations=None, observation_sha256=None):
    require((observations is None) == (observation_sha256 is None), "missing sealed observation study")
    if observations is not None:
        from scripts.v22_observation_blind import SealedObservations
        observations = SealedObservations(observations, observation_sha256)
    require((guards is None) == (guard_sha256 is None), "guard receipt directory and frozen digest required together")
    require((signals is None) == (signal_sha256 is None) and (guards is not None or signals is None) and
            (signals is not None or later is later_sha256 is None), "missing original erasures or signal evidence")
    if guards is not None:
        from scripts.v22_guard_blind import SealedGuards
        guards = SealedGuards(guards, guard_sha256)
        if signals is not None:
            from scripts.v22_guard_signal import SealedSignals
            guards.signals = SealedSignals(signals, signal_sha256, guards, later=later, later_sha256=later_sha256)
    require((recurrences is None) == (recurrence_sha256 is None) and
            (guards is not None or recurrences is None), "missing member study or original guards")
    if recurrences is not None:
        from scripts.v22_recurrence_blind import SealedRecurrences
        recurrences = SealedRecurrences(recurrences, recurrence_sha256, guards)
    ledger, files = trajectories(directory, preview=preview, guards=guards, recurrences=recurrences,
                                 observations=observations)
    followups = observations.finish() if observations is not None else None
    guard_rows = guards.finish() if guards is not None else None
    bindings = recurrences.finish() if recurrences is not None else None
    # Load the human checklist only after all measured traces have been reduced.
    source = {str(p): digest(p) for p in (reference, layers)}
    table = parse_table(reference.read_text(encoding="utf-8"))
    levels, schemes = parse_layers(layers.read_text(encoding="utf-8"))
    result = report(ledger, table, levels, schemes)
    if followups is not None:
        result["observation_trials"] = followups
    if guard_rows is not None:
        result["guard_observations"] = guard_rows
    if bindings is not None:
        result["member_observations"] = bindings
    require(all(v == digest(Path(p)) for p, v in source.items()), "reference changed while scanning")
    return dict(audits=files, reference=source, preview=preview,
                complete_capture=not preview and all(not f["partial"] for f in files),
                **result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--layers", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--preview", action="store_true", help="允许未完前缀，仅供诊断")
    parser.add_argument("--guards", type=Path, help="已独立重放的逐条件删项与成员复访")
    parser.add_argument("--guard-sha256", help="在本次盲验前已经封存的删项汇总 SHA-256")
    parser.add_argument("--signals", type=Path, help="逐项屏蔽一次旧结果的独立复算目录")
    parser.add_argument("--signal-sha256", help="已封存的屏蔽试验汇总 SHA-256")
    parser.add_argument("--later", type=Path, help="首次登记后的下一次实际调用以及联合删除结果")
    parser.add_argument("--later-sha256", help="已封存的下一次调用材料 SHA-256")
    parser.add_argument("--recurrences", type=Path, help="原成员首次跨情境签发和缺帧复访")
    parser.add_argument("--recurrence-sha256", help="核对原签发后封存的成员复访汇总 SHA-256")
    parser.add_argument("--observations", type=Path, help="缺帧复读的签发、结算与单通知撤回汇总")
    parser.add_argument("--observation-sha256", help="独立复核后外部签封的复读汇总 SHA-256")
    args = parser.parse_args()
    output = review(args.directory.resolve(strict=True), args.reference.resolve(strict=True),
                    args.layers.resolve(strict=True), preview=args.preview, guards=args.guards,
                    guard_sha256=args.guard_sha256, signals=args.signals, signal_sha256=args.signal_sha256,
                    later=args.later, later_sha256=args.later_sha256,
                    recurrences=args.recurrences, recurrence_sha256=args.recurrence_sha256,
                    observations=args.observations, observation_sha256=args.observation_sha256)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(output, handle, ensure_ascii=False, indent=2, sort_keys=True)
    print(json.dumps(dict(**output["counts"], unresolved=output["unresolved"]["counts"]), ensure_ascii=False))
