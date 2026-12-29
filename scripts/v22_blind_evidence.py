"""Offline alignment of paid readers, decisions and separately checked uses.

None of these names, opportunities or witnesses is an input to a learner.
A shared time or an invocation by itself never earns a dependency.
"""

from collections import Counter, defaultdict
from hashlib import sha256
import json


def require(predicate, msg):
    if not predicate:
        raise ValueError("blind evidence: " + msg)


def fingerprint(value):
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(text.encode()).hexdigest()


def stream_shape(value):
    """Normalize tuple/list representations without building a second JSON body."""
    h = sha256()
    encoding = json.JSONEncoder(sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    for chunk in encoding.iterencode(value):
        h.update(chunk.encode())
    return h.hexdigest()


def payment_stamp(row, payment):
    ref = {k: row[k] for k in ("step", "event", "command", "action", "before", "decision", "prefix")}
    fields = ("event", "step", "action", "program", "origin", "group", "supplier", "question",
              "members", "goals", "observed", "positive", "negative", "source_atoms", "primary", "changed", "hit")
    return fingerprint([ref, [payment[k] for k in fields]])


def command_class(port):
    if port in ("click_x", "click_y", "offsets", "radius"):
        return "参照系"
    if port in ("command", "previous", "input"):
        return "动作落实"
    if port in ("phase", "window", "history", "order"):
        return "时序与相位"
    return "属性生成"


def detail(status, reason, sample=None):
    return dict(status=status, reason=reason, examples=0, by_grade={}, example=sample)


class PaidEvidence:
    def __init__(self, measurements):
        self.ledger = measurements
        self.events = defaultdict(set)
        self.latest = {}
        self.issued = set()
        self.programs = {}
        self.reader_examples = []
        self.served = {}
        self.failed = {}
        self.instructions = {}
        self.outcome_history = {}
        self.ordered = defaultdict(list)
        self.probes = Counter()
        self.opportunities = Counter()
        self.samples = {}
        self.module_rows = Counter()
        self.unresolved = Counter()

    def need(self, name, count, where):
        self.probes[name] += 1
        if count:
            self.opportunities[name] += 1
            self.samples.setdefault(name, where)

    def absent(self, name):
        if self.opportunities[name]:
            return detail("unverified", "no_verified_effect", self.samples[name])
        if self.probes[name]:
            return detail("no_opportunity", "measured_zero_opportunities")
        return detail("unverified", "missing_instrumentation")

    def edge(self, source, target, evidence, grade="partial", *, feedback=False):
        self.ledger.edge((source, target), grade, evidence, feedback=feedback)

    def record(self, label, where):
        self.ledger.collisions.setdefault(label, where)

    def consume(self, row, where):
        game, event, before = where["game"], where["event"], where["before"]
        past = self.events[game]
        require(event != before and event not in past, "reused event")
        past.add(before)
        for field, fn in (("capability", self.finite), ("generated_route", self.route),
                          ("generated_methods", self.methods), ("projection", self.projection)):
            value = row.get(field)
            if value is not None:
                self.module_rows[field] += 1
                fn(row, value, where)
        if row.get("generated_reads"):
            self.module_rows["generated_reads"] += 1
            self.generated(row["generated_reads"], where)
            counts = row["generated_reads"]["counts"]
            for name, key, other in (("状态记忆", "historical", "inseparable"), ("问题生成", "repairs", "omissions"),
                                     ("抽象粗细", "deletions", None), ("学习规则", "received", None),
                                     ("反馈闭合", "received", None), ("修订对象", "received", None)):
                if key in counts:
                    self.need(name, counts[key] or counts.get(other), where)
        if "comparisons" in row:
            for kind, without in row["comparisons"].items():
                if kind in ("ranking", "early"):
                    self.need("决策影响", True, where)
                if without is None:
                    self.unresolved["comparison_without_command"] += 1
                    continue
                comparison = dict(where, suppressed=kind, selected=row["action"], without=without)
                self.ledger.totals["command_comparisons"] += 1
                if kind not in ("ranking", "early"):
                    self.ledger.totals["secondary_comparisons"] += 1
                    continue
                if without != row["action"]:
                    self.ledger.totals["different_command"] += 1
                    cause = "优先与注意" if kind == "ranking" else "备选生成"
                    self.ledger.observe(comparison, "决策影响", status="equivalent")
                    self.edge(cause, "决策影响", comparison, "equivalent")
                    if kind == "early":
                        self.edge("备选生成", "动作落实", comparison, "equivalent")
                    self.record("different_command", comparison)
                else:
                    self.unresolved["same_command_after_removal"] += 1
        if "prediction" in row:
            actual = row["prediction"]
            contrast = row.get("contribution") or {}
            if actual.get("second_compositions"):
                fields = ("added_correct", "lost_correct", "added_wrong", "removed_wrong")
                require(all(actual[k] == len(contrast[k]) for k in fields), "changed composition comparison")
                example = dict(where, counts={k: actual[k] for k in fields},
                               witnesses={k: items[0] for k, items in contrast.items() if items})
                self.ledger.observe(example, "构造深度", "独立对照", "改善归因")
                if any(actual[k] for k in fields):
                    self.edge("实际结果", "独立对照", example)
                    self.edge("构造深度", "转移语义", example, "equivalent")
                    self.record("second_composition", example)
        past.add(event)

    def paid_windows(self, game, report):
        # Join only after signatures, the original prior image and *all* paid
        # member phases have been checked independently.
        cases = report["cases"]
        require(self.ordered[game] == [(c["step"], c["event"], c["claim"]) for c in cases],
                "missing or substituted ordered deployment")
        for case in cases:
            sample = dict(game=game, **case)
            self.ledger.observe(sample, "发生身份", "时序与相位", "参照系", "适用范围")
            self.edge("发生身份", "时序与相位", sample)
            if case["status"] != "supported":
                self.unresolved["ordered_"+case["status"]] += 1
                continue
            self.ledger.observe(sample, "转移语义", "迁移与泛化", "组成尺度")
            self.edge("适用范围", "迁移与泛化", sample)
            self.edge("适用范围", "转移语义", sample)
            # A member with unequal intermediate values but identical endpoints
            # certifies information loss under the endpoint projection only.
            if case["first_return"] is not None:
                self.ledger.observe(sample, "可观察性", "时序与相位", status="equivalent")
                self.edge("时序与相位", "转移语义", sample, "equivalent")
            if case["counts"]["additional_edits"]:
                self.record("additional_ordered_predictions", sample)
            self.ledger.totals.update({"ordered_"+k: v for k, v in case["counts"].items()})

    def generated(self, read, where):
        """Recover the actual conflict, refined program and distinct paid use."""
        from scripts.v22_generated_reads import read_factor

        game, event = where["game"], where["event"]
        history = self.events[game]
        if "region" in read:
            claim = read["region"]["issue"]
            self.ordered[game].append((where["step"], event, claim["id"]))
        for item in read.get("changes", ()):
            key = (game, item["id"])
            require(key not in self.programs and len(set(item["conflict"])) == 2 and
                    set(item["conflict"]) <= history, "duplicate or anticipatory reader")
            self.programs[key] = event
        for case in read.get("examples", ()):
            program, use = case["program"], case["use"]
            identity = "generated-read/"+fingerprint([program[k] for k in
                            ("conflict", "members", "old", "added", "values", "answers")])
            require(identity == program["id"] == use["id"] and self.programs.get((game, identity)) == case["issued"]
                    and set(program["conflict"]) <= set(program["sources"]) <= history
                    and len(case["old"]) == 2 and len(case["old"][0]) == len(program["old"])
                    and case["old"][0] == case["old"][1] and -1 not in case["old"][0]
                    and program["answers"][0] != program["answers"][1] and
                    program["values"][0] != program["values"][1] and
                    0 < program["removed"] <= program["total"], "unbound new program")
            require(use["members"] and set(map(tuple, use["members"])) <= set(map(tuple, program["members"]))
                    and use["phase"] == program["phase"] == 0 and use["status"] in ("supported", "refuted")
                    and (use["status"] == "supported") == (use["expected"] == use["actual"]),
                    "wrong reader outcome or binding")
            sample = dict(where, seal=read["seal"], program=identity, issued=case["issued"],
                          conflict=program["conflict"], answers=program["answers"], old=program["old"],
                          readings=program["values"], added=program["added"], old_readings=case["old"][0],
                          removed=program["removed"], total=program["total"], member=use["members"][0],
                          expected=use["expected"], actual=use["actual"], status=use["status"])
            self.edge("判断状态", "问题生成", sample)
            self.edge("问题生成", "构造问题", sample)
            self.edge("构造问题", "结构保持", sample)
            self.edge("结构保持", "证明义务", sample)
            self.edge("结构保持", "属性生成", sample, feedback=True)
            self.edge("语义解释", "属性生成", sample)
            self.edge("发生身份", "属性生成", sample)
            if program["old"]:
                self.edge("数据依赖", "构造深度", sample)
            lag, slot = program["added"]
            if lag:
                self.edge("转移语义", "状态记忆", sample)
                self.edge("状态记忆", "属性生成", sample, feedback=True)
            if slot > 0:
                self.record("derived_coordinate", sample)
            self.record("paid_conflict", sample)
            if case["issued"] != event:
                self.edge("知识维护", "索引与召回", sample)
                self.edge("索引与召回", "备选生成", sample)
                self.record("reader_reuse", sample)
            self.reader_examples.append(sample)
            self.ledger.totals["reader_role_examples"] += 1
        for pair in read.get("orders", ()):
            a, b = pair["readings"]
            require(len(pair["support"]) == len(set(pair["support"])) == len(a) == len(b) and
                    set(pair["support"]) <= history and len(pair["ports"]) == 2 and
                    pair["ports"][0] != pair["ports"][1] and
                    read_factor(a, b) == pair["forward"] and read_factor(b, a) == pair["reverse"],
                    "unverified refinement order")
            forward, reverse = pair["forward"], pair["reverse"]
            kinds = {forward["status"], reverse["status"]}
            if "partial" in kinds:
                self.unresolved["unknown_order_inputs"] += 1
                continue
            if "conflict" not in kinds:
                self.ledger.totals["observed_equivalent_orders"] += 1
                continue
            cases = []
            for comparison in (forward, reverse):
                if comparison["witness"] is not None:
                    indices = [i-1 for i in comparison["witness"]]
                    cases.append(dict(occurrences=[pair["support"][i] for i in indices],
                                      values=[[a[i], b[i]] for i in indices]))
            order = "incomparable" if len(cases) == 2 else "strict"
            example = dict(where, seal=read["seal"], order=order, support=len(a), ports=pair["ports"],
                           forward=forward["status"], reverse=reverse["status"], witnesses=cases)
            self.edge("抽象粗细", "结构保持", example, "equivalent")
            self.ledger.observe(example, "关系结构", "结构保持", status="equivalent")
            self.record(order+"_order", example)
            self.ledger.totals["observed_"+order+"_orders"] += 1

    def guard_observations(self, observations):
        """Use only observed, paid counterexamples tied to the same signed programs."""
        examples = observations["examples"]
        for k, v in observations["counts"].items():
            self.ledger.totals["erasure."+k] += v
        for key, value in examples.items():
            self.record("guard_"+key, value)
        for name, label in (("pixel", "属性生成"), ("command", "动作落实"), ("history", "状态记忆")):
            case = examples.get(name)
            if case is not None:
                self.edge(label, "转移语义", case, "equivalent")
                self.ledger.observe(case, "转移语义", status="equivalent")
        if item := examples.get("joint"):
            self.edge("抽象粗细", "结构保持", item, "equivalent")
            self.edge("关系结构", "转移语义", item, "equivalent")
        if item := examples.get("temporal"):
            self.edge("时序与相位", "组成尺度", item, "equivalent")
            self.edge("时序与相位", "转移语义", item, "equivalent")
            self.ledger.observe(item, "角色绑定", "转移语义", status="equivalent")
        if item := examples.get("partition"):
            # A single uniform answer provably cannot serve this component.
            # The finer, paid reading is bound to the earlier failed event.
            self.edge("角色绑定", "转移语义", item, "equivalent")
            self.edge("组成尺度", "关系结构", item, "equivalent")
            # Removing a guard does not itself withhold the earlier notice.
            self.edge("转移语义", "角色绑定", item, feedback=True)
            self.edge("组成尺度", "属性生成", item, feedback=True)
            self.ledger.observe(item, "角色绑定", "转移语义", "独立对照", status="equivalent")
        for name in ("uniform_gain", "split_gain"):
            if item := examples.get(name):
                self.edge("实际结果", "修订对象", item, "equivalent")
                self.edge("实际结果", "独立对照", item, "equivalent")
                self.edge("实际结果", "转移语义", item, feedback=True)
                self.edge("判断状态", "构造问题", item)
                self.ledger.observe(item, "相对新颖性", "学习规则", "改善归因", "反馈闭合")
                self.ledger.observe(item, "实际结果", status="equivalent")

    def guard_feedback(self, record):
        """Only the outcome-to-reader channel was cut. Membership was frozen."""
        for k, v in record["counts"].items():
            self.ledger.totals["withheld."+k] += v
        for kind, example in record["examples"].items():
            self.record(kind, example)
            self.edge("实际结果", "转移语义", example, "equivalent", feedback=True)
            self.edge("修订对象", "学习规则", example, "equivalent")
            self.edge("知识维护", "反馈闭合", example, "equivalent")
            self.ledger.observe(example, "反馈闭合", status="equivalent")
            if kind.endswith("_restored"):
                # Following fresh use the former cause has an independent
                # substitute. Revoking either alone no longer forces failure.
                self.edge("实际结果", "证据来源", example, "equivalent", feedback=True)
                self.edge("证据来源", "知识维护", example, "equivalent")

    def finite(self, row, item, where):
        event, game = where["event"], where["game"]
        require((item["event"], item["before"]) == (event, where["before"]) and
                set(item["sources"]) <= self.events[game], "late or foreign finite source")
        uses = item["uses"]
        self.need("主张强度", uses, where)
        self.need("消费用途", uses, where)
        self.need("签名与语法", uses, where)
        revision = item.get("revision")
        if revision and revision["status"] != "reused":
            self.latest[game, revision["definition"]] = dict(where, revision=revision)
            self.ledger.observe(where, "构造问题", "证据来源", "知识维护")
        if not uses:
            return
        used = {u["reader"]: u for u in uses}
        require(len(used) == len(uses) and {"relative", "joint"} <= set(used), "unbound finite consumers")
        for u in uses:
            require((game, u["id"]) not in self.issued and u["definition"] == item["definition"] and
                    1 <= u["slot"] <= len(item["needed"]) and item["needed"][u["slot"]-1] == u["reads"],
                    "unpaid or duplicated finite consumer")
            self.issued.add((game, u["id"]))
        example = dict(where, definition=item["definition"], support=item["sources"][:2],
                       alternatives=item["alternatives"], consumed=[u["id"] for u in uses])
        learned = self.latest.get((game, item["definition"]))
        if learned and learned["step"] < where["step"]:
            example["published"] = learned["event"]
            self.edge("证据来源", "知识维护", example)
            self.edge("知识维护", "消费用途", example)
            self.record("finite_reuse", example)
        self.ledger.observe(example, "签名与语法", "语义解释", "消费用途", "数据依赖", "主张强度")
        if item["status"] != "settled":
            self.unresolved["finite_"+item["status"]] += 1
            return
        one, two, picked = item["errors"]
        first, second, joint = item["outcomes"][:3]
        a, b = used["relative"]["reads"], used["joint"]["reads"]
        require(all(u["status"] == "supported" for u in (used["relative"], used["joint"])) and
                item["selected"] in (1, 2) and picked == (one, two)[item["selected"]-1] and
                one == second + joint and two == first + joint and
                min(first, second, joint) >= 0 and first + second + joint <= b and
                first + second <= a <= b == revision["positions"] and
                not any(item["missing"][:2]), "inconsistent finite observations")
        # At most a - first - second common errors could fit in the paid
        # comparison region. Every other common error requires more evidence.
        omitted = max(0, joint - (a-first-second))
        example.update(reads=[a, b], outcomes=[first, second, joint], missed_joint_lower_bound=omitted,
                       selected=item["selected"], errors=item["errors"])
        self.ledger.totals.update(finite_uses=len(uses), finite_relative=a, finite_joint=b,
                                  missed_joint_lower_bound=omitted, finite_changed=int(bool(item["changed"])),
                                  finite_selected_gain=two-picked)
        self.ledger.observe(example, "自我预报", "独立对照", "物理表示")
        if a < b:
            self.edge("消费用途", "数据依赖", example, "equivalent")
            self.edge("消费用途", "签名与语法", example, "equivalent")
            self.edge("签名与语法", "数据依赖", example, "equivalent")
            self.edge("数据依赖", "资源代价", example, "equivalent")
            self.ledger.observe(example, "消费用途", "数据依赖", status="equivalent")
            self.record("finite_domains", example)
        if omitted:
            self.ledger.observe(example, "可观察性", "语义解释", status="equivalent")
            self.edge("证据来源", "判断状态", example, "equivalent")
            self.edge("适用范围", "判断状态", example, "equivalent")
            self.edge("语义解释", "判断状态", example, "equivalent")
            self.record("finite_joint_loss", example)
        if item["changed"]:
            self.edge("判断状态", "自我预报", example)
            self.ledger.observe(example, "改善归因")
            self.record("finite_forecast_change", example)

    def route(self, row, item, where):
        event, game = where["event"], where["game"]
        require((item["event"], item["before"]) == (event, where["before"]) and
                item["selected"] == row["action"] and
                item["checks"] >= item["matched"] + item.get("unread", 0) >= 0,
                "detached route or check")
        self.need("干预与因果", item["experiments"], where)
        self.need("策略跨度", item["plans"], where)
        self.need("保护与风险", item["plans"] or item.get("damage"), where)
        self.need("决策影响", item["served"] or item["without"] is not None, where)
        self.need("不确定性与校准", item.get("experiments"), where)
        self.ledger.totals.update(route_damage=item.get("damage", 0), route_checks=item["checks"],
                                  route_changed=int(item["changed"]), route_unread=item.get("unread", 0),
                                  route_progress=item.get("progress", 0))
        trace = item.get("evidence") or {}
        summary = {k: item.get(k) for k in ("selected", "without", "kind", "checks", "matched", "unread",
                                            "damage", "outside", "error", "progress", "handoff", "withdrawn")}
        evidence = dict(where, **summary)
        offer = trace.get("proposal")
        if offer:
            require(offer.get("program") and set(offer["sources"]) <= self.events[game], "late program source")
            evidence["proposal"] = offer
            if offer["revisions"]:
                require(all((game, e) in self.failed and self.failed[game, e] != offer["proof"]
                            for e in offer["revisions"]), "undocumented revision")
                self.edge("判断状态", "知识维护", evidence)
                self.edge("资格判断", "证明义务", evidence, feedback=True)
                self.record("route_rebound", evidence)
            self.edge("证据来源", "判断状态", evidence)
            self.edge("证明义务", "备选生成", evidence)
            self.edge("证据来源", "干预与因果", evidence)
        answer = trace.get("answered")
        if answer:
            opening = self.served.get((game, answer["opened"]))
            finishing = self.served.get((game, answer["event"]))
            require(opening and finishing and opening["step"] < finishing["step"] < where["step"] and
                    opening["selected"] == answer["command"] and opening["handoff"] == "ready" and
                    finishing["selected"] == answer["caller"] and finishing["handoff"] == "executed" and
                    answer["program"] and answer["predecessor"], "unverified inverse image")
            settled = dict(evidence, answer=answer)
            self.edge("转移语义", "策略跨度", settled)
            self.edge("策略跨度", "资格判断", settled)
            self.edge("判断状态", "问题生成", settled, feedback=True)
            self.record("answered_route", settled)
        if item["served"]:
            self.served[game, event] = evidence
        if item["served"] and item["changed"] and item["without"] is not None:
            require(item["selected"] != item["without"], "unchanged route")
            self.ledger.observe(evidence, "决策影响", "动作落实", status="equivalent")
            self.edge("备选生成", "动作落实", evidence, "equivalent")
            self.edge("备选生成", "决策影响", evidence, "equivalent")
            self.edge("资格判断", "优先与注意", evidence)
            self.edge("动作落实", "实际结果", evidence)
            self.record("route_counterfactual", evidence)
        if item.get("handoff") in ("executed", "ready", "violated", "refuted", "expired"):
            self.edge("策略跨度", "资格判断", evidence)
            self.edge("动作落实", "资格判断", evidence)
            self.edge("资格判断", "保护与风险", evidence, feedback=True)
            self.record("route_handoff", evidence)
        if item.get("damage") or item.get("outside"):
            self.ledger.observe(evidence, "保护与风险", "实际结果")
            self.edge("实际结果", "转移语义", evidence, feedback=True)
        if item.get("withdrawn"):
            self.failed[game, event] = item["withdrawn"]
            self.ledger.observe(evidence, "知识维护", "修订对象")
            self.edge("实际结果", "修订对象", evidence)
            self.edge("判断状态", "证据来源", evidence, feedback=True)
            self.record("route_withdrawal", evidence)
        if item.get("reused") and not trace.get("reused"):
            self.unresolved["unlinked_route_reuse"] += item["reused"]
        for key in ("closed", "reused"):
            use = trace.get(key)
            if not use:
                continue
            opening = self.served.get((game, use["opened"]))
            require(use["event"] == event and opening and opening["kind"] == "experiment" and
                    opening.get("proposal", {}).get("program") == use["program"], "disconnected route reuse")
            if key == "reused":
                require(use["prior"] - use["actual"] == use["avoided"], "unbound earlier consequence")
                later = dict(evidence, reuse=use)
                self.edge("实际结果", "独立对照", later)
                self.edge("实际结果", "转移语义", later, feedback=True)
                if use["old"] != use["current"]:
                    self.edge("判断状态", "知识维护", later)
                    self.record("revised_route", later)

    def methods(self, row, counts, where):
        for dimension, key in (("学习规则", "repairs"), ("方法谱系", "published"),
                               ("反思阶次", "revised"), ("相对新颖性", "unseen"),
                               ("迁移与泛化", "new_role"), ("修订对象", "conflicts")):
            if key in counts:
                self.need(dimension, counts[key], where)
        if counts.get("obstructions"):
            self.ledger.observe(where, "问题生成", "判断状态", "停止与恢复")
        detail_rows = row.get("method_evidence")
        if not detail_rows:
            if counts.get("repairs") or counts.get("used"):
                self.unresolved["missing_method_witness"] += 1
            return
        event, game = where["event"], where["game"]
        require((detail_rows["event"], detail_rows["before"]) == (event, where["before"]),
                "detached method history")
        for name in ("conflicts", "repairs", "uses", "withdrawn", "publications", "obstructions", "reopened"):
            for piece in detail_rows.get(name, ()):
                require(piece["count"] > 0 and piece["outputs"] >= 0, "empty method group")
        require(sum(item["count"] for item in detail_rows.get("repairs", ())) == counts.get("repairs", 0),
                "wrong number of method repairs")
        for item in detail_rows.get("uses", ()):
            early = self.instructions.get((game, item["id"]))
            evidence = dict(where, program=item, generated_at=early)
            if item["status"] == "unknown":
                self.unresolved["unknown_method_result"] += item["outputs"]
                continue
            require((item["status"] == "supported") == (item["expected"] == item["actual"]),
                    "changed method result")
            if item["new_role"] or item["unseen"]:
                self.ledger.observe(evidence, "相对新颖性", "迁移与泛化")
                self.edge("相对新颖性", "方法谱系", evidence)
                self.edge("方法谱系", "迁移与泛化", evidence)
                self.record("method_transfer", evidence)
            if early:
                require(early["step"] < where["step"], "method used on own source")
                self.edge("方法谱系", "消费用途", evidence)
                if early["repair"].get("refutation"):
                    self.edge("学习规则", "属性生成", evidence, feedback=True)
                    self.edge("方法谱系", "反馈闭合", evidence)
                    self.ledger.observe(evidence, "反思阶次", "反馈闭合")
                    self.record("method_correction_use", evidence)
        for change in detail_rows.get("repairs", ()):
            example = dict(where, repair=change)
            self.instructions[game, change["id"]] = example
            if not change.get("changed"):
                self.unresolved["method_without_deletion_test"] += change["count"]
                continue
            require(change["masked"] == "indistinguishable" and len(set(change["witnesses"])) == 2 and
                    set(change["witnesses"]) <= set(change["events"]) <= self.events[game] | {event} and
                    len(change["answers"]) == len(change["projection"]) == 2 and
                    change["answers"][0] != change["answers"][1] and
                    change["projection"][0] != change["projection"][1] and
                    change["added_ports"] and
                    all(len(v) == len(change["added_ports"]) for v in change["projection"]),
                    "no method separation after removing new inputs")
            self.ledger.observe(example, "属性生成", "修订对象", "结构保持", status="equivalent")
            self.edge("属性生成", "抽象粗细", example, "equivalent")
            self.edge("结构保持", "修订对象", example, "equivalent")
            self.edge("修订对象", "学习规则", example, "equivalent")
            self.edge("实际结果", "修订对象", example)
            self.edge("修订对象", "学习规则", example, feedback=True)
            if change.get("method"):
                self.edge("学习规则", "方法谱系", example)
                self.edge("方法谱系", "属性生成", example)
            if change.get("refutation"):
                self.edge("方法谱系", "修订对象", example, feedback=True)
                self.record("method_repair", example)
        for public in detail_rows.get("publications", ()):
            item = dict(where, publication=public)
            if public["status"] == "published":
                self.edge("学习规则", "方法谱系", item)
                if public["parent"]:
                    self.edge("反思阶次", "方法谱系", item)
                self.record("method_publication", item)
        for closed in detail_rows.get("withdrawn", ()):
            if closed.get("closed"):
                self.edge("判断状态", "知识维护", dict(where, withdrawal=closed))

    def projection(self, row, projection, where):
        data = projection.get("evidence") or {}
        stat, result = data.get("summary", {}), data.get("outcome", {})
        summary = dict(where, status=projection.get("status"), summary=stat, outcome=result,
                       retired=data.get("retired"), retained=data.get("retained"))
        if stat:
            self.ledger.observe(summary, "容量口径", "索引与召回", "物理表示", "资源代价")
            if stat.get("prior_tests", 0) > stat.get("tested", 0) and result.get("avoided"):
                self.edge("物理表示", "资源代价", summary, "equivalent")
                self.edge("索引与召回", "资源代价", summary, "equivalent")
                self.record("projection_reuse", summary)
        if data.get("retired"):
            self.edge("适用范围", "知识维护", summary)
            self.edge("知识维护", "数据依赖", summary, feedback=True)
            self.record("projection_retirement", summary)
        if projection.get("previous_trials"):
            self.ledger.observe(summary, "备选生成", "优先与注意", "资格判断")
        translated = data.get("translations") or {}
        if translated.get("matched"):
            self.ledger.observe(dict(summary, translations=translated), "迁移与泛化", "参照系")

    def outcomes(self, game, rows, uses, proofs):
        """Record a later risk measurement without granting a control vote."""
        from scripts.v22_outcome_history import review
        require(game not in self.outcome_history, "duplicate response review")
        history = self.outcome_history[game] = review(rows, uses, proofs)
        self.module_rows["outcome_review"] += len(rows)
        for name, n in history["counts"].items():
            self.ledger.totals["outcome_"+name] += n
        priced = history["forecasts"]
        matches = [x for x in history["contrasts"] if x["status"] != "changed_design"]
        self.need("不确定性与校准", len(priced), dict(game=game))
        self.need("规律变化", len(matches), dict(game=game))
        # These are audit-only comparisons. Keep their authority separate
        # from a production reader which can trigger a revision or vote.
        for item in priced:
            example = dict(game=game, audit_only=True, **item)
            self.ledger.observe(example, "不确定性与校准")
            if item["plan"]["prior"] != item["plan"]["pooled"]:
                self.edge("转移语义", "不确定性与校准", example)
        for item in matches:
            if item["status"] == "unknown":
                self.unresolved["unknown_across_segments"] += 1
                continue
            example = dict(game=game, audit_only=True, **item)
            self.ledger.observe(example, "规律变化")
            self.edge("转移语义", "规律变化", example)

    def objects(self, game, rows, uses, proofs, laws, transfers):
        """Link every paid producer to its own deletion and later consumers."""
        from types import SimpleNamespace
        from scripts.v22_object_history import history_report, sufficient_readings
        from tests.bench.v22_object_closure import handoffs

        by_event = {r["event"]: r for r in rows}
        payments = defaultdict(list)
        seen = set()
        for use in uses:
            event = use["event"]
            row = by_event[event]
            key = use["fixed_target"]
            proof = proofs[key]
            require(key == fingerprint([use["program"], proof["support"]]) and
                    proof["version"] == use["program"] and proof["causal_authority"] is False and
                    proof["goal_size"] == len(use["members"]) and
                    proof["goal_offsets"] == fingerprint(use["members"]), "changed object or support")
            require(row["step"] == use["step"] and row["action"] == use["action"] and
                    all(by_event[ref]["step"] < row["step"] for ref in proof["support"]),
                    "late object evidence")
            payments[event].append(payment_stamp(row, use))
            families = sufficient_readings(use)
            cuts = proof.get("axis_deletions") if len(families) > 1 else [
                dict(axes=use["readings"], readings=proof["readings"])]
            require(cuts and [family["axes"] for family in cuts] == families and
                    all(cuts[0]["readings"][k] == proof["readings"][k] for k in families[0]),
                    "unbound reading family")
            where = dict(game=game, event=event, step=use["step"], before=row["before"], proof=key,
                         supplier=use["supplier"], program=use["program"], question=use["question"],
                         action=use["action"], origin=use["origin"], hit=use["hit"])
            self.module_rows["object_payments"] += 1
            self.ledger.observe(where, "角色绑定", "动作落实", "适用范围", "目标来源", "证明义务")
            self.edge("角色绑定", "动作落实", where)
            self.edge("角色绑定", "转移语义", where)
            self.edge("判断状态", "目标来源", where)
            self.edge("动作落实", "实际结果", where)
            if any(use.get("scope_guards", ())):
                guards = use["scope_guards"]
                for guard in guards:
                    i = families.index(guard["axes"])
                    item = cuts[i]["readings"][guard["name"]]
                    require(item["status"] == "unresolved" and item["unknown"] >= 2 and
                            len(set(guard["rows"])) == 3 and min(guard["rows"]) > 0 and
                            max(guard["rows"]) <= len(use["source_atoms"]), "invalid scope guard")
                scoped = dict(where, guard=guards[0])
                self.edge("适用范围", "判断状态", scoped)
                self.record("object_scope", scoped)
            # Distinct uses still pay separately. The same deletion study is
            # counted once per immutable set of source occurrences.
            if key in seen:
                continue
            seen.add(key)
            witnesses = proof["binding_witnesses"]
            self.ledger.totals.update(object_deletion_studies=1, object_binding_witnesses=len(witnesses))
            for w in witnesses:
                i = w["member"]-1
                require(0 <= i < len(use["members"]), "unbound member")
                x, y, c = use["members"][i]
                ref, (u, v) = w["atom"]
                require(ref in proof["support"] and [x+u, y+v] == w["site"] and
                        w["expected"] == c != w["actual"], "unproved binding restriction")
            if witnesses:
                binding = dict(where, member=witnesses[0], size=proof["goal_size"])
                self.edge("关系结构", "角色绑定", binding, "equivalent")
                self.edge("角色绑定", "转移语义", binding)
                self.record("object_binding", binding)
            atoms = {fingerprint(a) for a in use["source_atoms"]}
            require(all(a[0] in proof["support"] for a in use["source_atoms"]), "foreign atom")
            for axis in families[0]:
                distinctions = []
                for family in cuts:
                    if axis not in family["axes"]:
                        continue
                    cut = family["readings"][axis]
                    witness = cut["witness"]
                    require(cut["comparable"] + cut["unknown"] == len(use["source_atoms"]) and
                            bool(witness) == (cut["status"] == "separated"), "unbound separation")
                    if witness:
                        require(cut["comparable"] >= 2 and witness["left"] != witness["right"] and
                                {fingerprint(witness[k]) for k in ("left", "right")} <= atoms and
                                witness["left_answer"] != witness["right_answer"], "equal or foreign separation")
                        distinctions.append(witness)
                if not distinctions:
                    self.unresolved["object_axis_unmeasured"] += 1
                    continue
                sample = dict(where, axis=axis, families=families, removed=distinctions[0])
                if len(distinctions) != len(cuts):
                    self.ledger.totals["object_deletion_substituted"] += 1
                    self.record("object_substitution", sample)
                    continue
                self.ledger.totals["object_deletion_required"] += 1
                source = command_class(axis)
                self.edge(source, "转移语义", sample, "equivalent")
                self.edge("属性生成", "抽象粗细", sample, "equivalent")
                self.edge("证据来源", "判断状态", sample, "equivalent")
                if source == "参照系":
                    self.edge("参照系", "关系结构", sample)
                self.record("object_deletion", sample)
        require(set(proofs) == seen and all(payments[e] == r.get("payments", []) for e, r in by_event.items()),
                "missing payment, deletion or buyer")
        if laws is not None:
            require(stream_shape(history_report(uses)) == stream_shape(laws), "different issued laws")
            self.outcomes(game, rows, uses, proofs)
            self.ledger.totals.update(object_chain=laws["complete"], object_reissued=laws["reissued"])
        if transfers is None:
            return
        confirmed = handoffs(game, SimpleNamespace(rows=rows, uses=uses))
        require(stream_shape(confirmed) == stream_shape(transfers), "broken reuse path")
        for path in confirmed["paths"]:
            witness = path["reuse"]
            if not witness:
                if path["first_reader"]:
                    self.unresolved["unpaid_or_different_object"] += 1
                continue
            sample = dict(game=game, event=path["event"], step=path["step"], supplier=path["supplier"],
                          program=path["program"], verdict=path["verdict"], reuse=witness)
            self.ledger.totals["object_reuse"] += 1
            self.edge("实际结果", "证据来源", sample, feedback=True)
            self.edge("证据来源", "判断状态", sample)
            self.edge("知识维护", "反馈闭合", sample)
            if witness["difference"]:
                self.ledger.totals["object_paid_corrections"] += 1
                self.edge("实际结果", "修订对象", sample)
                self.edge("实际结果", "转移语义", sample, feedback=True)
                self.edge("判断状态", "证据来源", sample, feedback=True)
                self.edge("动作落实", "角色绑定", sample, feedback=True)
                self.ledger.observe(sample, "反馈闭合", "知识维护", "修订对象")
                self.record("object_correction", sample)
