"""Join sealed original observations, paid guard alternatives and later whole-member trials."""
from collections import Counter, defaultdict
import gzip
import json

from scripts.v22_guard_blind import stamp
from scripts.v22_operational import digest, require


def compare_words(old, new):
    """Only compare phases definitely present in both ordered observations."""
    require(old[0][1] == new[0][1] and old[-1][2] == new[-1][2], "different terminal projection")
    a = b = old[0][1]
    left, right = ({t: v for t, _, v in w} for w in (old, new))
    for t in sorted(left.keys() | right.keys()):
        if t > min(old[-1][0], new[-1][0]):
            break
        a, b = left.get(t, a), right.get(t, b)
        if a != b:
            return [t, a, b]
    return None


def verify_terminal(plan, answer, groups):
    old = plan["source"]
    sites = old["sites"]
    values, roles = plan["predicted"], plan["roles"]
    require(len(sites) == len(values) == len(roles) and all(
        (v is None and k is None) or (v is not None and k in groups)
        for k, v in zip(roles, values, strict=True)), "foreign or detached reader")
    for item in plan["external"]:
        lag, site, value = item["test"]
        require(not lag and site > 0 and site not in sites and item["role"] in roles and item["observed"] != value,
                "not an outside condition")
        proof, = [cut for cut in groups[item["role"]]["cuts"] if cut["key"] == 1 and cut["test"] == item["test"]]
        require(all(proof[k] == item[k] for k in ("observed", "loss", "status")), "different binding alternative")
    bound = plan["source_bound"]
    require(answer["source_bound"] == bound and (not bound or all(v == old["word"][-1][2] for v in values)),
            "different source role")
    if answer["terminal"] == "boundary":
        require(answer == dict(terminal="boundary", process="boundary", source_bound=bound), "paid a boundary")
        return
    actual = answer["actual"]
    by_id, wrong = defaultdict(list), []
    for site, role, predicted, paid in zip(sites, roles, values, actual, strict=True):
        if role is None:
            continue
        by_id[role].append((site, predicted, paid))
        if paid != predicted:
            wrong.append(site)
    count = sum(map(len, by_id.values()))
    full = count == len(sites)
    for key, pairs in by_id.items():
        g = groups[key]
        same = sum(v == y for _, v, y in pairs)
        require(0 < len(pairs) <= g["n"] and len({v for _, v, _ in pairs}) == 1 and
                same <= g["paid"]["correct"] and len(pairs)-same <= g["paid"]["wrong"], "changed paid membership")
        if len(pairs) == g["n"]:
            require(key == digest([[i for i, _, _ in pairs], 0, old["word"][0][1], pairs[0][1]]),
                    "different complete reader")
    uniform = len(sites)-max(Counter(actual).values())
    require(answer["terminal"] == ("none" if not count else "partial" if not full else
                "refuted" if wrong else "supported") and answer["issued"] == count and
            answer["wrong"] == (len(wrong) if full else None) and answer["signed_errors"] == len(wrong) and
            answer["uniform"] == uniform and answer["beats_uniform"] == (full and len(wrong) < uniform) and
            answer["omit"] == (wrong[0] if full and len(wrong) == 1 else None), "incorrect member contrasts")
    if exchange := answer["swap"]:
        i, j = (sites.index(k) for k in exchange["sites"])
        require(full and actual[i] != actual[j] and exchange["actual"] == exchange["expected"] ==
                [actual[i], actual[j]] == [values[i], values[j]] and exchange["swapped"] == [actual[j], actual[i]]
                and roles[i] != roles[j], "unearned role exchange")


class Effects:
    def __init__(self, game):
        self.game, self.examples, self.counts = game, {}, Counter()

    def keep(self, topic, where, plan, **details):
        self.counts[topic] += 1
        if topic not in self.examples:
            source = plan["source"]
            self.examples[topic] = dict(game=self.game, **where, before=plan["before"], seal=plan["seal"],
                                        source=source["event"], source_step=source["step"], source_seal=source["seal"],
                                        command=source["command"], claim=plan["claim"], size=len(source["sites"]),
                                        original=source["id"], **details)

    def terminal(self, where, plan, answer, groups, next_groups):
        verify_terminal(plan, answer, groups)
        old = plan["source"]
        if answer["terminal"] == "boundary":
            return
        if answer["swap"] and answer["beats_uniform"] and not answer["wrong"]:
            self.keep("exchange", where, plan, swap=answer["swap"], uniform=answer["uniform"])
        if answer["omit"] is not None:
            k = old["sites"].index(answer["omit"])
            self.keep("omission", where, plan, missing=answer["omit"], expected=plan["predicted"][k],
                      actual=answer["actual"][k], original_binding=plan["source_bound"])
        if not plan["source_bound"]:
            return
        if answer["process"] == "same":
            self.keep("same", where, plan, outside=plan["outside"])
            if old["word"][0][1] != old["word"][-1][2]:
                active = [t for t in plan["external"] if t["status"] == "required" and t["loss"] == "output"]
                if active:
                    self.keep("outside", where, plan, requirement=active[0], outside=plan["outside"])
        elif answer["process"] == "terminal_only" and answer["terminal"] == "supported":
            # A later operation that has no independently verified complete
            # original word is insufficient for this stronger comparison.
            active = set(old["sites"])
            for observed in next_groups:
                if active.isdisjoint(observed["sites"]):
                    continue
                require(observed["word"][-1][2] == old["word"][-1][2], "unequal terminal values")
                comparison = compare_words(old["word"], observed["word"])
                if not comparison:
                    continue
                phase, a, b = comparison
                port = next((q for q in plan["phases"] if q["t"] == phase and q["linked"] and
                             q["site"] in observed["sites"] and q["target"] == q["value"] == a), None)
                if port:
                    require(a != b and answer["phases"].get("linked.refuted"), "missing phase contradiction")
                    self.keep("endpoint", where, plan, other=observed["id"], port=port, compared=comparison,
                              start=old["word"][0][1], stop=old["word"][-1][2])
                    break

    def phase(self, where, plan, answer):
        source, result = plan["source"], answer["state"]
        require(source["windows"] < source["phase"] and source["event"] not in source["sources"],
                "positive credit on missing frame")
        if result in ("boundary", "unknown"):
            require("actual" not in answer, "invented later observation")
            return
        actual = answer["actual"]
        predicted = plan["predicted"]
        paid = [(a, b) for a, b in zip(actual, predicted, strict=True) if b is not None]
        errors = sum(a != b for a, b in paid)
        require(len(actual) == len(source["sites"]) and answer["errors"] == errors and
                result == ("no_answer" if not paid else "partial" if len(paid) < len(actual) else
                           "refuted" if errors else "supported"), "changed later phase")
        if plan["status"] == "same" and result in ("supported", "refuted"):
            require(set(plan["roles"]) == {source["id"]} and set(predicted) == {source["value"]},
                    "changed earlier phase identity")
            self.keep("missing_then_"+result, where, plan, phase=source["phase"], available=source["windows"],
                      expected=source["value"], actual=actual)

    def attach(self, ledger):
        for key, value in self.counts.items():
            ledger.totals["recurrence."+key] += value
        for key, sample in self.examples.items():
            ledger.collisions.setdefault("recurrence_"+key, sample)
        e = ledger.evidence
        if sample := self.examples.get("same"):
            ledger.observe(sample, "组成尺度", "角色绑定", "迁移与泛化")
            e.edge("适用范围", "角色绑定", sample)
        if sample := self.examples.get("outside"):
            # Removing the sole required external read destroys the complete
            # binding even though all members still have the same pre-colour.
            e.edge("适用范围", "角色绑定", sample, "equivalent")
            e.edge("关系结构", "角色绑定", sample, "equivalent")
            ledger.observe(sample, "适用范围", "角色绑定", status="equivalent")
        if sample := self.examples.get("omission"):
            ledger.observe(sample, "发生身份", "组成尺度", status="equivalent")
            e.edge("发生身份", "组成尺度", sample, "equivalent")
            e.edge("组成尺度", "关系结构", sample, "equivalent")
        if sample := self.examples.get("exchange"):
            ledger.observe(sample, "发生身份", "关系结构", "角色绑定", status="equivalent")
            e.edge("发生身份", "关系结构", sample, "equivalent")
            e.edge("关系结构", "角色绑定", sample, "equivalent")
            e.edge("角色绑定", "转移语义", sample, "equivalent")
        if sample := self.examples.get("endpoint"):
            ledger.observe(sample, "时序与相位", "采样与编码", "可观察性", status="equivalent")
            e.edge("可观察性", "采样与编码", sample, "equivalent")
            e.edge("采样与编码", "发生身份", sample, "equivalent")
        for key in ("missing_then_supported", "missing_then_refuted"):
            if sample := self.examples.get(key):
                ledger.observe(sample, "信息时点", "判断状态", "证据来源", "消费用途")
                e.edge("信息时点", "证据来源", sample)
                e.edge("证据来源", "判断状态", sample)
        # A repeated measurement establishes a new result. No feedback
        # credit is earned in the absence of an actual suppressed message.


def verify_source(item, row, *, phase):
    reads = row["generated_reads"]
    require(all(item[k] == row[k] for k in ("step", "before", "event")) and
            item["command"] == row["action"] and item["seal"] == reads["seal"] and
            item["sites"] == sorted(set(item["sites"])) and min(item["sites"]) >= 1,
            "misaligned original observation")
    if phase:
        require(item["id"] == digest([item[k] for k in ("sites", "phase", "prior", "value")])
                and item["windows"] < item["phase"], "unknown phase with an observed label")
    else:
        word = item["word"]
        require(len(item["sites"]) > 1 and word and all(t > 0 and a != b for t, a, b in word) and
                all(a[0] < b[0] and a[2] == b[1] for a, b in zip(word, word[1:])) and
                item["id"] == digest({k: v for k, v in item.items() if k != "id"}), "broken ordered operation")


def join(impact, rows, observations, guards):
    """Every claim must refer back to a distinct earlier occurrence in the same episode."""
    preceding, live, totals = None, {}, Counter()
    for row in rows:
        if preceding != row["before"]:
            live.clear()
        old = json.loads(next(guards))
        request = json.loads(next(observations))["request"]
        paid = json.loads(next(observations))["payment"]
        g = row.get("generated_reads") or {}
        counts = g.get("counts", {})
        require(request["step"] == old["step"] == row["step"] and request["seal"] == old.get("seal") ==
                g.get("seal") and request["before"] == old["before"] == row["before"] and
                request["command"] == old["command"] == row["action"] and
                paid["request"] == digest(request) and paid["event"] == row["event"] == old["event"] and
                paid["boundary"] == row["boundary"] and len(paid["candidates"]) == counts.get("candidates", 0)
                and sum(len(r["sites"]) for r in paid["missing"]) == counts.get("unknown", 0),
                "different issue, response or observation count")
        groups = {r["id"]: r for r in old.get("groups", [])}
        where = dict(step=row["step"], event=row["event"])
        for name in ("objects", "phases"):
            for plan, answer in zip(request[name], paid[name], strict=True):
                source = plan["source"]
                key = (name, source["event"], source["id"])
                require(live.pop(key, None) == digest(source) and source["step"] < row["step"] and
                        source["command"] == row["action"] and plan["before"] == row["before"] and
                        plan["seal"] == request["seal"] and plan["claim"] ==
                        digest({k: v for k, v in plan.items() if k != "claim"}),
                        "repeated or unavailable source")
                totals[name] += 1
                if name == "objects":
                    outside, a, b = plan["outside"]
                    require(outside not in source["sites"] and a != b, "same context")
                    impact.terminal(where, plan, answer, groups, paid["candidates"])
                else:
                    impact.phase(where, plan, answer)
        for name, field in (("objects", "candidates"), ("phases", "missing")):
            for item in paid[field]:
                verify_source(item, row, phase=name == "phases")
                key = name, item["event"], item["id"]
                require(key not in live, "duplicate old use")
                live[key] = digest(item)
                totals[field] += 1
        if row["boundary"] not in ("continuous", "isolated_probe"):
            live.clear()
        preceding = row["event"]
    require(not observations.read(1) and not guards.read(1), "partial member review")
    return totals


class SealedRecurrences:
    def __init__(self, folder, expected, guards):
        require(guards and expected and stamp(folder/"summary.json") == expected, "unsealed member trial")
        self.folder, self.expected, self.guards = folder, expected, guards
        self.summary = summary = json.loads((folder/"summary.json").read_bytes())
        self.cases = {k: json.loads((folder/(k+".json")).read_bytes()) for k in summary["games"]}
        require(not summary["selected"] and len(summary["games"]) == len(self.cases) and
                self.cases.keys() == guards.cases.keys() and summary["case"] == guards.study["case"] and
                digest(list(self.cases.values())) == summary["raw"], "other member cohort")
        totals = defaultdict(Counter)
        for k, case in self.cases.items():
            raw = guards.cases[k]
            require(all(case[field] == raw[field] for field in (
                    "case", "game", "source", "issued", "schedule", "commitments")) and
                    case["guards"] == digest({key: raw[key] for key in ("counts", "effects", "objects")}) and
                    case["actions"] == raw["counts"]["actions"], "changed payment references")
            for field, cells in case["charges"].items():
                totals[field].update(cells)
            for field in ("objects", "phases"):
                totals[field].update(case[field])
        require(summary["counts"] == dict(totals) and sum(v["actions"] for v in self.cases.values()) ==
                summary["actions"], "changed member counts")
        self.results = {}

    def attach(self, ledger, game, rows):
        key = game.split("-")[0]
        require(key in self.guards.consumed and key not in self.results, "unbound or repeated guard inspection")
        case = self.cases[key]
        trace = self.folder/(key+".jsonl.gz")
        detail = self.guards.folder/(key+".jsonl.gz")
        expected = case["trace"], self.guards.cases[key]["trace"]
        require((stamp(trace), stamp(detail)) == expected, "changed member trace")
        effect = Effects(game)
        with gzip.open(trace, "rb") as stream, gzip.open(detail, "rb") as guards:
            totals = join(effect, rows, stream, guards)
        require((stamp(trace), stamp(detail)) == expected and
                totals["candidates"] == case["objects"].get("candidates", 0) and
                totals["objects"] == case["objects"].get("eligible", 0) and
                totals["missing"] == case["phases"].get("missing", 0) and
                totals["phases"] == case["phases"].get("returned", 0), "incomplete member evidence")
        effect.attach(ledger)
        self.results[key] = dict(counts=effect.counts, trace=case["trace"], examples=effect.examples)

    def finish(self):
        require(self.results.keys() == self.cases.keys() and stamp(self.folder/"summary.json") == self.expected,
                "missing member review")
        return dict(summary=self.expected, games=self.results, charges=self.summary["counts"])
