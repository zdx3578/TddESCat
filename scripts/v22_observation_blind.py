"""Rebuild observed availability effects before opening the blind reference.

Read a sealed counterfactual ledger together with its original action stream.
Report local erasures, re-solving and later payment separately. A receipt
never changes the answer at an earlier event or constitutes a control vote.
"""
from collections import Counter
import gzip
import json

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_guard_blind import stamp, validate_pair
from scripts.v22_observation_order import conditions, masked, triggered, usage
from scripts.v22_operational import digest, require
from scripts.v22_phase_availability import identified, renewal


class Effects:
    def __init__(self, game, witness):
        self.game = game
        self.witness = witness
        self.branches = None
        self.masks = {}
        self.seen = set()
        self.counts, self.examples, self.payments = Counter(), {}, []
        self.clear()

    def clear(self):
        self.pending, self.failed, self.roots = {}, {}, {}

    def retain(self, topic, where, **body):
        self.examples.setdefault(topic, dict(game=self.game, **where, **body))

    def register(self, request, sample, seal):
        r = request
        require(sample is not None and r["source"] == r["loss"] == sample.event and r["origin"] == seal
                and type(r["phase"]) is type(r["prior"]) is int
                and r["generation"] == 1 and r["parent"] is None and r["failure"] is None
                and r["command"] == sample.command and 0 < len(sample.windows) < r["phase"]
                and r["sites"] and r["sites"] == sorted(set(r["sites"]))
                and all(0 < i <= len(sample.prior) and sample.prior[i-1] == r["prior"] for i in r["sites"])
                and r["issuer"] == digest([r["sites"], r["phase"], r["prior"], r["value"]])
                and identified("notice", **{k: v for k, v in r.items() if k != "id"}) == r
                and r["id"] not in self.pending, "missing, repeated or detached original observation")
        self.pending[r["id"]] = r
        self.roots[r["id"]] = r["id"]
        self.counts["missing"] += 1

    def issue(self, prefix, offer):
        self.masks.clear()
        if offer is None:
            return []
        require(offer["version"] == 1 and offer["control"] is False and offer["trials"] and
                identified("issue", **{k: v for k, v in offer.items() if k != "id"}) == offer,
                "unbound observation approval")
        known = {s.event for s in prefix.samples}
        programs = []
        self.counts["issued"] += 1
        for p in offer["programs"]:
            detail = None
            self.counts["programs"] += 1
            if p["status"] == "known":
                detail = conditions(prefix, p)
                self.counts.update(known=1, palette=detail["palette"], eligible=detail["eligible"])
                family = detail["family"]
                self.counts.update(clauses=len(family["clauses"]), opposed=int(family["reversed"] != p["key"]),
                                   substitutes=sum(bool(x) for x in family["substitutes"].values()))
                if detail["square"]:
                    square = detail["square"]
                    validate_pair(square, known)
                    self.counts["square"] += 1
                    self.counts["strict"] += int(square["strict"])
                    self.counts["complete"] += int(square["strict"] and not square["omitted"])
                for cut in detail["cuts"]:
                    self.counts.update(cuts=1, pivots=cut["rebuild"]["pivots"])
                    self.counts["port_"+cut["state"]] += 1
                    self.counts["cut_"+cut["rebuild"]["effect"]] += 1
            programs.append((p, detail))
        links = []
        for trial in offer["trials"]:
            request = self.pending.get(trial["notice"])
            require(request and request["loss"] in known and request["source"] in known
                    and request["phase"] == trial["phase"] and prefix.command == request["command"]
                    and all(prefix.current[i-1] == request["prior"] for i in request["sites"]),
                    "missing or inapplicable observation origin")
            dispatched = trial["program"]
            require(0 <= dispatched <= len(programs), "invalid observation reader")
            p, detail = programs[dispatched-1] if dispatched else (None, None)
            if detail:
                require(p["phase"] == request["phase"] and
                        trial["mode"] == ("read" if p["value"] else "defer"), "wrong observation permission")
            else:
                require(trial["mode"] not in ("read", "defer"), "unpaid observation authorization")
            if request["parent"] and detail:
                key = p["id"], request["loss"]
                if key not in self.masks:
                    self.masks[key] = masked(prefix, p, request["loss"])
                    self.counts["masked_programs"] += 1
                    self.counts["masked_pivots"] += self.masks[key]["pivots"]
            links.append((offer["id"], trial, request, p, detail))
        self.counts["attempts"] += len(links)
        return links

    def erasures(self, item, detail, request):
        size = len(request["sites"])
        for cut in detail["cuts"]:
            action = cut["rebuild"]["effect"]
            self.counts["slots_"+action] += size
            if action != "same":
                if item["predicted"]:
                    original = "received" if item["measured"] else "unnecessary"
                else:
                    original = "missed" if item["measured"] else "avoided"
                self.counts[action+"_"+original] += size
            if cut["state"] == "required" and action == "lost" and item["status"] == "supported":
                self.retain("necessary", item, cut=cut, sites=request["sites"])
                if cut["test"][0]:
                    self.retain("lag", item, cut=cut, sites=request["sites"])
        square = detail["square"]
        if square and square["strict"] and not square["omitted"] and item["status"] == "supported":
            self.retain("order", item, square=square, cuts=detail["cuts"])

    def pay(self, where, prefix, request, program, detail, sample, use):
        current = usage(prefix, program, request, sample, use)
        current.update(where, origin=request["origin"], phase=request["phase"], use=use["id"],
                       agreed=use["agreed"], disagreed=use["disagreed"], missed=use["missed"])
        self.counts["paid"] += 1
        self.counts["broken"] += int(current["order"]["broken"])
        self.counts["history_collision"] += int(current["order"]["collision"] is not None)
        self.counts["received"] += current["amount"]
        self.erasures(current, detail, request)
        if current["order"]["broken"]:
            self.retain("broken", current)
        if current["status"] == "refuted":
            self.failed[request["id"]] = current
        root = self.roots[request["id"]]
        if request["parent"]:
            prior = self.failed[request["parent"]]
            link = triggered(prefix, prior, current)
            self.counts["retry"] += 1
            link["without_payment"] = self.masks[program["id"], request["loss"]]
            label_change = link["without_payment"]["effect"]
            self.counts["masked_"+label_change] += 1
            self.counts["masked_"+label_change+"_"+current["status"]] += 1
            self.counts["history_support"] += int(link["reactivated"])
            if link["new_key"]:
                self.counts["changed_key"] += 1
            if link["changed"]:
                self.counts["changed_answer"] += 1
            if link["difference"]:
                self.counts["split"] += 1
                self.counts["split_"+link["status"]] += 1
                self.counts["split_received"] += current["amount"]
                self.retain("split", current, link=link, previous=prior)
                if link["same_image"]:
                    self.counts["split_lag"] += 1
                    self.counts["split_lag_received"] += current["amount"]
                    self.counts["split_lag_recovered"] += int(link["status"] == "supported")
                    if link["status"] == "supported":
                        self.retain("split_lag", current, link=link, previous=prior)
                if link["new_key"] and link["changed"] and link["status"] == "supported":
                    self.retain("corrected", current, link=link, previous=prior)
                    self.counts["corrected"] += 1
            label = "descendant_change"
        else:
            link = None
            label = "first_change"
        if self.branches is not None:
            require(root in self.branches, "missing single-notice branch")
            other = self.branches[root]["offers"]
            changed = [k for k in request["sites"] if other.get((request["phase"], k)) is not current["predicted"]]
            effect = dict(removed=root, changed=changed, total=len(request["sites"]),
                          missing=sum((request["phase"], k) not in other for k in changed))
            current["counterfactual"] = effect
            name = "first" if request["generation"] == 1 else "later"
            self.counts[name+"_affected"] += int(bool(changed))
            self.counts[name+"_slots"] += len(changed)
            if changed == request["sites"]:
                self.counts[name+"_all"] += 1
                self.counts[name+"_received"] += current["amount"]
                self.counts[name+"_deferred"] += 0 if current["predicted"] else len(changed)
                if current["status"] == "supported":
                    self.retain(name+"_changed", current, link=link, sites=request["sites"])
                    if link and link["difference"] and link["changed"] and link["new_key"]:
                        self.retain("paid_revision", current, link=link, previous=prior, sites=request["sites"])
                        self.counts["paid_revision"] += 1
                        self.counts["paid_revision_slots"] += current["amount"]
                        if link["reactivated"] and link["without_payment"]["effect"] != "same":
                            self.counts["isolated"] += 1
                            self.counts["isolated_reads"] += current["amount"]
                            self.counts["isolated_disagreed"] += current["disagreed"]
                            self.counts["isolated_deferred"] += 0 if current["predicted"] else len(changed)
                            self.retain("isolated", current, link=link, previous=prior, sites=request["sites"])
        observed = self.witness.get(label)
        if observed and observed["notice"] == root and observed["event"] == where["event"]:
            changes = observed["changes"]
            if changes.get("withheld_"+use["mode"], 0) >= len(request["sites"]):
                self.seen.add(label)
                self.retain(label, current, branch=observed, sites=request["sites"], link=link)
        self.payments.append(digest([current, detail, link]))

    def settle(self, where, prefix, pre, result, sample):
        require(result is not None and len(pre) == len(result["uses"]), "missing observation return")
        children, withdrawn = [], []
        for (issuer, trial, request, p, detail), use in zip(pre, result["uses"], strict=True):
            require(request["id"] in self.pending and request["id"] == use["notice"] and
                    use["event"] == where["event"] and use["issue"] == issuer and use["mode"] == trial["mode"]
                    and identified("use", **{k: v for k, v in use.items() if k != "id"}) == use,
                    "altered observation use")
            self.pending.pop(request["id"])
            if sample is None or not detail:
                require(use["status"] == ("boundary" if sample is None else trial["mode"])
                        and use["present"] is use["colours"] is None, "borrowed inactive observation")
                continue
            measured = request["phase"] <= len(sample.windows)
            colours = None
            if measured and p["value"]:
                colours = [int(sample.windows[request["phase"]-1][i-1]) for i in request["sites"]]
            require(use["present"] is measured and use["colours"] == colours, "forged observable values")
            self.pay(where, prefix, request, p, detail, sample, use)
            if use["status"] == "refuted":
                child = renewal(request, sample.event, p["id"])
                self.roots[child["id"]] = self.roots[request["id"]]
                self.pending[child["id"]] = child
                children.append(child)
                if p["id"] not in withdrawn:
                    withdrawn.append(p["id"])
        require(withdrawn == result["retired"] and result["received"][:len(children)] == children,
                "unjustified or missing revision")
        for request in result["received"][len(children):]:
            self.register(request, sample, where["seal"])
        require(result["dropped"] == ([] if sample else list(self.pending)), "unbound boundary drop")
        if sample is None:
            self.clear()
        require(len(self.pending) == result["waiting"], "lost observation notice")


def walk(entry, rows, trace):
    """Construct each ablation from earlier windows, then open the next true receipt."""
    from tests.bench.v22_generated_reads import SOURCE, check_binding, classify, receipt_of
    from tests.bench.v22_observation_trials import Study
    game = entry["game"]
    study = Study()
    require(stamp(trace) == entry["trace"], "substituted native payment")
    path, = SOURCE.glob(game+"-*.jsonl.gz")
    require(stamp(path) == entry["source"] and digest(rows) == entry["commitments"] and
            len(rows) == entry["actions"], "changed historical membership")
    count = 0
    observed = Effects(game, entry["witness"])
    samples = []
    with gzip.open(path) as raw, gzip.open(trace) as native:
        for line in raw:
            packet = json.loads(line)
            if packet["kind"] == "reset":
                before, prior = receipt_of(packet, next(raw))
                observed.clear()
                study.cut("reset")
                samples.clear()
                continue
            if packet["kind"] != "dispatch":
                continue
            row = rows[count]
            count += 1
            command = packet["value"]["action"]
            require(packet["number"] == row["step"] == count and command == row["action"] and before == row["before"],
                    "changed command or order")
            read = row.get("generated_reads")
            phase = (read or {}).get("phase_availability")
            frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
            issued = json.loads(next(native))
            plan = issued["issue"]
            require(issued["command"] == command and issued["number"] == count and
                    (plan is None) == (read is None), "substituted native issue")
            if plan is None:
                require(command[0] == 7, "missing earlier authority")
                study.counts["excluded"] += 1
                study.cut("reset")
            else:
                require(plan["seal"] == read["seal"] and plan.get("phase_availability") == (phase or {}).get("issue"),
                        "foreign phase permission")
                prefix = Prefix(samples, frame, command)
                cases = study.issue(count, prefix, plan)
                if phase:
                    pre = observed.issue(prefix, phase["issue"])
                    observed.branches = study.forks.frozen
            study.probes(plan, issued["probe"], "issue", prefix=prefix if plan is not None else None)
            result = json.loads(next(native))
            event, reply = check_binding(packet, issued, result, before, next(raw))
            boundary = classify(prior, result["event"], reply)
            require(row["event"] == event and row["boundary"] == boundary, "changed receipt")
            sample = None
            if boundary == "continuous":
                frames = [np.asarray(f, dtype=np.uint8).ravel() for f in reply["frame"]]
                sample = original(dict(event_id=event, before_ref=before), command, frame.ravel(), frames)
                samples.append(sample)
            else:
                samples.clear()
            study.probes(plan, result["probe"], "payment", receipt=result["result"])
            if plan is not None:
                receipt = result["result"]
                require(receipt.get("phase_availability") == (phase or {}).get("settlement"),
                        "foreign observation payment")
                study.settle(count, event, sample, plan, receipt, cases)
            if phase:
                where = dict(step=count, event=event, seal=read["seal"], before=before, command=command)
                observed.settle(where, prefix, pre, phase["settlement"], sample)
            elif not sample:
                observed.clear()
            require(study.waiting == list(observed.pending.values()), "different downstream recipients")
            before, prior = event, reply
        require(not native.read(1), "extra signed payments")
    report = study.report()
    require(stamp(trace) == entry["trace"] and digest(report) == digest({k: entry[k] for k in report}),
            "changed historical probes, branches or charges")
    require(count == len(rows) and stamp(path) == entry["source"], "incomplete observation order")
    amounts, checked = observed.counts, Counter(entry["counts"])
    require(amounts["missing"] == checked["first_notices"] and amounts["attempts"] ==
            checked["first_returned"]+checked["retry_returned"] and amounts["programs"] == checked["programs"]
            and amounts["cuts"] == checked["guards"] and amounts["received"] == sum(
                checked[name+s] for name in ("first", "retry") for s in ("_agreed", "_disagreed"))
            and amounts["paid"] == sum(checked[name+s] for name in ("first", "retry")
                                        for s in ("_status_supported", "_status_refuted")),
            "unmatched payment or missing erasure")
    return observed


def align(ledger, examples):
    """A feedback edge requires a physically changed service at a new actual occurrence."""
    for topic, data in examples.items():
        if topic not in ("first_changed", "necessary", "lag", "order", "isolated", "broken", "split_lag"):
            continue
        record = {k: data[k] for k in ("game", "step", "event", "role", "source", "program", "notice",
                                       "seal", "phase", "status", "use", "amount", "predicted", "measured")}
        record["proof"] = digest(data)
        if topic in ("first_changed", "isolated"):
            effect = data["counterfactual"]
            require(effect["changed"] == data["sites"] and effect["total"] == len(data["sites"])
                    and data["status"] == "supported", "unpaid or substituted change")
            record.update(removed=effect["removed"], members=effect["total"], loss=effect["missing"])
            ledger.observe(record, "缺帧后的复读资格", "可观察性", "消费用途", "问题生成",
                           "停止与恢复", "决策影响", "独立对照", status="equivalent")
            for a, b in (("消费用途", "问题生成"), ("判断状态", "问题生成"),
                         ("问题生成", "构造问题"), ("停止与恢复", "决策影响"),
                         ("停止与恢复", "实际结果"), ("决策影响", "独立对照"),
                         ("缺帧后的复读资格", "实际结果")):
                ledger.edge((a, b), "equivalent", record)
            for a, b in (("可观察性", "问题生成"), ("可观察性", "消费用途"),
                         ("判断状态", "问题生成"), ("停止与恢复", "问题生成"),
                         ("可观察性", "缺帧后的复读资格")):
                ledger.edge((a, b), "equivalent", record, feedback=True)
            ledger.collisions.setdefault("renewed_observation", record)
        if topic == "isolated":
            old, link = data["previous"], data["link"]
            require(link["reactivated"] and link["without_payment"]["effect"] != "same"
                    and link["changed"] and link["new_key"] and link["difference"] and old["status"] == "refuted"
                    and data["lost"] == old["program"] and data["parent"] == old["notice"]
                    and old["step"] < data["step"] and old["event"] == link["pair"][1],
                    "repair with no corresponding paid loss")
            revised = dict(record, failed=old["event"], earlier=old["program"], difference=link["difference"])
            ledger.observe(revised, "修订对象", "反馈闭合", "学习规则", status="equivalent")
            for a, b in (("实际结果", "修订对象"), ("实际结果", "学习规则"), ("判断状态", "学习规则"),
                         ("修订对象", "学习规则"), ("知识维护", "反馈闭合"),
                         ("实现状态", "反馈闭合"), ("改善归因", "反馈闭合")):
                ledger.edge((a, b), "equivalent", revised)
            for a, b in (("修订对象", "学习规则"), ("学习规则", "抽象粗细"),
                         ("判断状态", "问题生成"), ("修订对象", "问题生成")):
                ledger.edge((a, b), "equivalent", revised, feedback=True)
            ledger.collisions.setdefault("paid_observation_repair", revised)
        if topic == "order":
            ledger.observe(record, "抽象粗细", "关系结构", status="equivalent")
        if topic in ("necessary", "lag"):
            cut = data["cut"]
            require(cut["state"] == "required" and cut["rebuild"]["effect"] == "lost",
                    "substitutable observation guard")
            rule = dict(record, omitted=cut["test"], witness=cut["witness"])
            ledger.observe(rule, "数据依赖", "属性生成", status="equivalent")
            ledger.edge(("证据来源", "自我预报"), "partial", rule)
            if topic == "lag":
                ledger.edge(("时序与相位", "属性生成"), "equivalent", rule)
                ledger.observe(rule, "信息时点", status="equivalent")
                ledger.observe(rule, "状态记忆")
        if topic == "split_lag":
            ledger.collisions.setdefault("observation_history_split", record)
        if topic == "broken":
            ledger.collisions.setdefault("observation_factor_lost", record)


class SealedObservations:
    """Externally anchored trials on one complete historical cohort, never on new games."""
    def __init__(self, directory, expected):
        from tests.bench.v22_observation_trials import STAMP, combine, specification
        from scripts.v22_phase_contract import availability_at
        self.directory = directory
        self.summary = directory/"summary.json"
        self.expected = expected
        require(stamp(self.summary) == expected, "changed observation study stamp")
        report = json.loads(self.summary.read_bytes())
        intent = directory/"intent.json"
        require(intent.is_file() and report.get("intent") == stamp(intent), "missing observation manifest")
        cfg = json.loads(intent.read_bytes())
        require(cfg["registration"] == STAMP and not cfg["formal"] and not cfg["control"] and
                cfg["producer"] == report["producer"] and availability_at(report["producer"]) and
                cfg["measured"] == stamp(directory.parent/"counts.json"), "unbound observation study")
        _, scope = specification()
        games = [json.loads((directory/(row["game"]+".json")).read_bytes()) for row in scope]
        require(digest(games) == report["reports"] and sum(r["actions"] for r in games) == report["actions"] and
                all(digest(report[k]) == digest(v) for k, v in combine(games).items()), "changed observation cohort")
        for row, case in zip(scope, games, strict=True):
            require((row["game"], row["source"], row["trace"], row["events"]) ==
                    (case["game"], case["source"], case["first"], case["actions"]),
                    "foreign or substituted observation study")
        self.cases = {r["game"]: r for r in games}
        self.checked, self.totals = {}, Counter()

    def attach(self, ledger, totals, rows):
        game = totals["game"]
        require(game in self.cases and game not in self.checked, "missing or duplicate observation group")
        entry = self.cases[game]
        require(totals.get("trusted_source") == "archived_dispatch_only" and
                totals["archive"] == entry["source"] and totals["commitments"] == entry["commitments"]
                and totals["trace"] == entry["trace"], "different observation history")
        path, = self.directory.parent.glob("events-"+game+"-*.jsonl.gz")
        measured = walk(entry, rows, path)
        c = measured.counts
        probes = Counter(entry["counts"])
        require(c["attempts"] == probes["probe_removed"] and c["paid"] == probes["probe_paid"]
                and probes["probe_edges"] == 6*c["paid"], "missing observation proof challenge")
        align(ledger, measured.examples)
        self.totals.update(c)
        self.checked[game] = dict(counts=c, examples=measured.examples, chain=digest(measured.payments),
                                  trials=entry["timeline"], source=entry["source"], trace=entry["trace"])

    def finish(self):
        require(self.checked.keys() == self.cases.keys() and stamp(self.summary) == self.expected,
                "changed or incomplete observation groups")
        return dict(sha256=self.expected, counts=self.totals, games=self.checked)
