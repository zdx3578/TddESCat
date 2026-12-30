"""逐令重建 GeneratedValue.current_value 的分母和同用途比较机会。

输入是已通过 v22_receipts 的单局完整 ledger.rows。公开原件补足未入选的
原候选、比较次数和当时可读域。资格只描述已封存的原候选和实际替代者。
未列出的落选候选不作推断。缺原件仍保留已核对回执的全部尝试。
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import read_public_file
from scripts.v22_generated_value import dominates, score
from scripts.v22_operational import action, digest, require


KINDS = ("experiment", "prepare")


def _order(public, row, route):
    """用同一笔派发的摘要及付款封条约束补读，损坏的原件必须拒绝。"""
    command = row["command"]
    require(re.fullmatch(r"c[0-9]+", command), "invalid public decision name")

    def raw(folder):
        return read_public_file(public, Path(folder)/(command+".json"))[0]

    blob = raw("decisions")
    require(sha256(blob).hexdigest() == row["decision"], "changed value decision")
    decision = json.loads(blob)
    require(decision["command_id"] == command and decision["before_ref"] == row["before"]
            and action(decision["action"]) == tuple(row["action"]), "detached value decision")
    issue = decision.get("generated_route")
    require((route is None) == (issue is None), "missing generated route")
    if issue is None:
        return None
    require(issue["version"] == route["version"] == 5 and issue["before"] == route["before"]
            and issue["selected"] == route["selected"] and issue["served"] is route["served"],
            "changed value order")
    value, payment = issue["valuation"], route["valuation"]
    stamp = digest({k: v for k, v in value.items() if k != "seal"})
    reads = decision["generated_reads"]["reads"]
    require(value["seal"] == payment["source"] == stamp and value["version"] == 1
            and value["before"] == row["before"] and value["authority"] is False
            and type(value["compared"]) is int and value["compared"] >= 0
            and reads and reads[-1] == row["before"] and row["event"] not in reads
            and len(set(reads)) == len(reads) and issue["reads"] == sorted(reads),
            "changed value commitment or read domain")
    chosen = value["alternative"] or value["prior"]
    offer = issue["offer"]
    require(bool(value["alternative"]) == route["priced_redirect"] and (chosen is None) == (offer is None)
            and (not chosen or all(chosen[k] == offer[k] for k in ("kind", "command", "scope")))
            and (offer or {}).get("kind") == route["kind"]
            and (offer or {}).get("command") == route["offered"]
            and (not route["withdrawn"] or route["withdrawn"] == offer["proof"]),
            "changed value owner")
    if decision.get("paid_check_version") == 1:
        seal = json.loads(raw("learning/paid-checks"))
        check = raw("checks")
        expected = dict(version=1, command=command, event=row["event"], before=row["before"],
                        decision=row["decision"], check=sha256(check).hexdigest())
        require(all(seal[k] == v for k, v in expected.items()), "broken value payment seal")
        original = json.loads(check)["generated_route"]
        require(all(digest(original[k]) == digest(route[k]) for k in
                    ("event", "before", "selected", "served", "boundary", "valuation", "withdrawn")),
                "changed value receipt")
    return value, reads, issue["rebind"]


def _history(records, attempts, domain):
    if not records or len(records) != attempts:
        return None
    events = list(dict.fromkeys(r[k] for r in records for k in ("before", "opened", "event")))
    if not set(events) <= domain:
        return None
    axes = list(zip(*map(score, records), strict=True))
    return dict(n=attempts, events=events, lower=list(map(min, axes)), upper=list(map(max, axes)))


def _later(case, start, missing):
    if start is None:
        return None
    later = [r for r in case["queries"] if r["step"] > start["step"]]
    if any(r["compared"] for r in later):
        return "compared"
    if any(r["status"] == "eligible" for r in later):
        return "eligible"
    if any(i >= start["step"] for i in missing):
        return "unknown"
    return "blocked" if later else "no_opportunity"


class _Period:
    """单个连续作用域。不同上下文共享尝试数，分别保留付款。"""

    def __init__(self, report, anchor):
        self.report = report
        self.anchor = anchor
        self.scopes = defaultdict(list)
        self.paid = defaultdict(list)
        self.cases = {}
        self.by_scope = defaultdict(list)
        self.live = {}
        self.missing = []
        self.ordinal = 0

    def case(self, key):
        if key not in self.cases:
            self.by_scope[key[0]].append(key)
            self.cases[key] = dict(scope=key[0], context=key[1], queries=[], gaps=[],
                                   first_mismatch=None, first_blocked=None, first_unpriced=None)
        return self.cases[key]

    def gap(self, key, at):
        case = self.case(key)
        attempts, paid = len(self.scopes[key[0]]), len(self.paid[key])
        require(paid <= attempts, "more prices than attempts")
        gaps = case["gaps"]
        current = gaps[-1] if gaps and "end" not in gaps[-1] else None
        if attempts == paid:
            if current:
                current.update(end="balanced", balanced=at, length=at["step"]-current["step"])
        elif not current:
            gap = dict(at, attempts=attempts, paid=paid)
            gaps.append(gap)
            if case["first_mismatch"] is None:
                case["first_mismatch"] = gap.copy()

    def withdraw(self, at, kind, opened, proof=None):
        # 后继提交和撤证可在同一笔完成。按原开启事件归属，不能按当前动作猜。
        owner = next((a for a in reversed(self.report["attempts"]) if a["event"] == opened), None)
        require(owner is not None, "withdrawn value without opening")
        self.report["withdrawals"].append(dict(at, kind=kind, opened=opened, proof=proof,
                                               scope=owner["scope"], context=owner["context"]))

    def query(self, order, at):
        value, reads, rebind = order
        prior, other = value["prior"], value["alternative"]
        if rebind["status"] == "withdrawn":
            self.withdraw(at, "rebind", rebind["event"])
        if other:
            require(prior and prior["kind"] in KINDS and prior["command"] != other["command"]
                    and all(prior[k] == other[k] for k in ("kind", "context", "attempts"))
                    and value["compared"] > 0 and other["history"] and prior["history"]
                    and dominates(other["history"], prior["history"]), "unearned value replacement")
        require(not value["compared"] or prior and prior["kind"] in KINDS and prior["history"],
                "comparison without value history")
        self.report["counts"]["compared"] += value["compared"]
        for role, descriptor in (("prior", prior), ("alternative", other)):
            if descriptor is None or descriptor["kind"] not in KINDS:
                continue
            scope, context = descriptor["scope"], descriptor["context"]
            key = scope, context
            case = self.case(key)
            attempts = self.scopes[scope]
            paid = self.paid[key]
            history = _history(paid, len(attempts), set(reads))
            require(descriptor["attempts"] == len(attempts) and digest(descriptor["history"]) == digest(history),
                    "changed value attempts or history")
            if not attempts:
                status = "untried"
            elif history:
                status = "eligible"
            elif len(paid) == len(attempts):
                status = "source_outside"
            elif any(a["context"] != context for a in attempts):
                status = "other_context"
            elif any(a["status"] == "unpriced" for a in attempts):
                status = "unpriced"
            else:
                status = "pending"
            query = dict(at, role=role, attempts=len(attempts), paid=len(paid), status=status,
                         compared=value["compared"] if role == "prior" else 1)
            case["queries"].append(query)
            self.gap(key, at)
            if attempts and not history and case["first_blocked"] is None:
                case["first_blocked"] = query

    def settle(self, route, order, at):
        receipt = route["valuation"]
        event = at["event"]
        self.ordinal += 1
        require(receipt["ordinal"] == self.ordinal and receipt["version"] == 1
                and receipt["event"] == event and receipt["boundary"] == route["boundary"],
                "discontinuous value receipt")
        if order:
            self.query(order, at)
        else:
            self.missing.append(at["step"])
        touched = set()
        start = receipt["opened"]
        issued = route["served"] and route["kind"] in KINDS
        require((start is not None) == (issued and route["boundary"] == "continuous"),
                "missing or unissued value opening")
        if issued:
            # 切边当步的未计价记录没有 opened 对象，仍有原令的范围和上下文。
            source = (order[0]["alternative"] or order[0]["prior"]) if order else start
            if source is None:
                source, = (q for q in receipt["unpriced"] if q["opened"] == event)
            scope, context = source["scope"], source.get("context")
            require(source["command"] == route["offered"] == route["selected"]
                    and (not start or start["opened"] == event and start["before"] == route["before"]
                         and start["scope"] == scope and start["context"] == context
                         and start["kind"] == route["kind"] and start["ordinal"] == self.ordinal),
                    "incorrect value opening")
            attempt = dict(at, kind=route["kind"], command=source["command"], scope=scope, context=context,
                           before=route["before"], status="pending")
            self.scopes[scope].append(attempt)
            self.live[event] = attempt
            self.report["attempts"].append(attempt)
            self.case((scope, context))
            touched.add(scope)
        for state, records in (("completed", receipt["completed"]), ("unpriced", receipt["unpriced"])):
            for item in records:
                attempt = self.live.pop(item["opened"], None)
                require(attempt and item["scope"] == attempt["scope"] and item["command"] == attempt["command"],
                        "foreign opening or already closed value")
                key = attempt["scope"], attempt["context"]
                attempt.update(status=state, closed=at)
                if state == "completed":
                    require(item["event"] == event and item["opened"] != event
                            and item["delay"] == at["step"]-attempt["step"]
                            and all(attempt[k] == item[k] for k in ("kind", "context", "before")),
                            "detached completed value receipt")
                    self.paid[key].append(item)
                else:
                    attempt["reason"] = item["reason"]
                    case = self.case(key)
                    if case["first_unpriced"] is None:
                        case["first_unpriced"] = dict(at, opened=item["opened"], reason=item["reason"])
                touched.add(key[0])
        if route["withdrawn"]:
            opened = route["opened"] if route["kind"] == "continue" else event
            self.withdraw(at, "proof", opened, route["withdrawn"])
        for scope in touched:
            for key in self.by_scope[scope]:
                self.gap(key, at)

    def close(self, step, reason):
        for attempt in self.live.values():
            attempt["censored_by"] = reason
        for key, case in self.cases.items():
            gaps = case["gaps"]
            if gaps and "end" not in gaps[-1]:
                gaps[-1].update(end=reason, length=step-gaps[-1]["step"]+1)
            # 确认未计价后，同一分母内每次新发令至多增加一份付款。
            # 失配只能在该连续段被截断，不能靠下一次成功抹消。
            first = case["first_unpriced"]
            blocked = sum(r["status"] not in ("untried", "eligible") for r in case["queries"])
            case.update(anchor=self.anchor, end=reason, last=step, attempts=len(self.scopes[key[0]]),
                        unpriced_length=step-first["step"]+1 if first else 0, blocked_queries=blocked,
                        paid=len(self.paid[key]), longest_unrecovered=max((g["length"] for g in gaps), default=0),
                        first_eligible=next((r for r in case["queries"] if r["status"] == "eligible"), None),
                        first_comparison=next((r for r in case["queries"] if r["compared"]), None),
                        after_mismatch=_later(case, case["first_mismatch"], self.missing),
                        after_unpriced=_later(case, case["first_unpriced"], self.missing))
            self.report["cases"].append(case)


def windows(report):
    """开启和结算分别归入实际发生的窗口，尾窗不补齐。"""
    n = report["counts"]["actions"]
    result = [dict(first=i+1,last=min(i+5,n),tail=i+5>n,counts=Counter(),queries=Counter())
              for i in range(0,n,5)]

    def window(event):
        step = event["step"]
        require(type(step) is int and 1 <= step <= n, "value evidence outside trajectory")
        return result[(step-1)//5]

    for attempt in report["attempts"]:
        window(attempt)["counts"]["opened"] += 1
        if attempt["status"] != "pending":
            require(attempt["closed"]["step"] >= attempt["step"], "premature value settlement")
            window(attempt["closed"])["counts"][attempt["status"]] += 1
    for case in report["cases"]:
        for query in case["queries"]:
            window(query)["queries"][query["status"]] += 1
    for group,key in (("withdrawals","withdrawn"),("boundaries","boundaries"),("missing","missing")):
        for record in report[group]:
            window(record)["counts"][key] += 1
    pending = 0
    for period in result:
        counts = period["counts"]
        pending += counts["opened"]-counts["unpriced"]-counts["completed"]
        require(pending >= 0, "settlement without a prior opening")
        period["pending_at_close"] = pending
    require(report["counts"]["pending"] == pending and
            sum(sum(w["queries"].values()) for w in result) == report["counts"]["descriptors"],
            "incomplete value windows")
    return result


def analyze(rows, public=None):
    """每个 gap.length 是结算后仍欠价的连续动作数。平账当步不再累加。

    首次欠价、首次确认为未计价、首次实际被挡的读数分列。缺证不冒充
    没有同用途机会。若给出的原件和账本相冲突，直接抛出 ValueError。
    """
    report = dict(version=1, counts=Counter(compared=0), attempts=[], cases=[], withdrawals=[],
                  boundaries=[], missing=[])
    counts = report["counts"]
    book = previous = None
    events = set()
    for i, row in enumerate(rows, 1):
        event = row["event"]
        require(i == row["step"] and event not in events and event != row["before"],
                "repeated or skipped value occurrence")
        events.add(event)
        at = dict(step=i, event=event)
        route = row.get("generated_route")
        order = None
        if route and route.get("version") != 5:
            report["missing"].append(dict(at, reason="unsupported_protocol"))
            route = None
        elif public is not None:
            try:
                order = _order(public, row, route)
            except FileNotFoundError as exc:
                report["missing"].append(dict(at, reason="missing_public_file", file=exc.filename))
        elif route:
            report["missing"].append(dict(at, reason="no_public_source"))
        anchor = order[1][0] if order else None
        reason = None
        if previous:
            if row["segment"] != previous["segment"]:
                require(row["segment"] > previous["segment"], "reversed value segment")
                reason = "reset"
            else:
                require(row["before"] == previous["event"], "broken value prefix")
        if not reason:
            if not route:
                reason = row["boundary"] if row["boundary"] != "continuous" else "outside_route"
            elif book and book.anchor and anchor and anchor != book.anchor:
                reason = "changed_anchor"
            elif book and not (book.anchor and anchor) and route["valuation"]["ordinal"] == 1:
                reason = "unknown_anchor"
        if reason:
            if book:
                book.close(i-1, reason)
                book = None
            report["boundaries"].append(dict(at, reason=reason))
        previous = row
        if not route:
            continue
        counts["reviewed"] += 1
        require(route["event"] == event and route["before"] == row["before"]
                and route["selected"] == list(row["action"]) and route["boundary"] == row["boundary"],
                "wrong value receipt occurrence")
        if not book:
            book = _Period(report, anchor)
        elif book.anchor is None:
            book.anchor = anchor
        book.settle(route, order, at)
        if row["boundary"] != "continuous":
            book.close(i, row["boundary"])
            book = None
            report["boundaries"].append(dict(at, reason=row["boundary"]))
    if book:
        book.close(previous["step"], "end")
    for name in ("first_mismatch", "first_unpriced", "first_blocked"):
        report[name] = min((dict(case[name], scope=case["scope"], context=case["context"])
                            for case in report["cases"] if case[name]), key=lambda x: x["step"], default=None)
    counts.update(descriptors=sum(len(c["queries"]) for c in report["cases"]),
                  blocked_queries=sum(c["blocked_queries"] for c in report["cases"]),
                  actions=len(events), attempts=len(report["attempts"]), withdrawn=len(report["withdrawals"]),
                  boundaries=len(report["boundaries"]), missing=len(report["missing"]))
    for status in ("pending", "completed", "unpriced"):
        counts[status] = sum(a["status"] == status for a in report["attempts"])
    report["status"] = ("unknown" if counts["missing"] and not any(c["queries"] for c in report["cases"])
                        else "partial" if counts["missing"] else "checked" if counts["reviewed"]
                        else "no_opportunity")
    report["activity"] = ("attempted" if counts["attempts"] else "unknown" if counts["missing"]
                          else "not_served" if counts["descriptors"] else "no_offer")
    report["counts"] = dict(counts)
    report["windows"] = windows(report)
    return report
