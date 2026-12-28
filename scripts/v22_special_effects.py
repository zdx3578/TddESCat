"""Reconcile specialist answers against paid V22 events. Never starts a solver or grants control."""
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
import math

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v22_health import History, identity, rate, require
from scripts.v22_operational import action
from scripts.v22_special_audit import literals, preimages, risk_test, role
from scripts.v22_special_calibration import ResponseReader, origin, response_measure, response_scores
from scripts.v22_special_circuit import circuit, score
from scripts.v22_special_cost import Pricing
from tests.bench.v14_computation_process import response_context


from scripts.v22_effect_metrics import SPECIAL as TASK_RATES


def rates(task, counts):
    result = {}
    for key, (hit, trial) in TASK_RATES[task].items():
        h, n = counts.get(hit, 0), counts.get(trial, 0)
        require(type(h) is type(n) is int and 0 <= h <= n, "special denominator "+key)
        result[key] = rate(h, n)
    return result


def paired(rows):
    comparisons = [r for r in rows if r.get("gain") is not None]
    risks = [r for r in rows if r.get("paid") and r.get("eligible") and r.get("admitted")
             and r.get("actual") is not None]
    result = response_scores(rows)
    if comparisons:
        result["brier"] = dict(events=len(comparisons),
            **{key: math.fsum(r[key] for r in comparisons)/len(comparisons)
               for key in ("brier", "baseline_brier", "gain")})
    independent = [r for r in risks if r.get("risk_origin") == "separate"]
    for key, cases in (("risk", risks), ("independent_risk", independent)):
        if cases:
            forecast = sum(Fraction(*r["risk"]) for r in cases)/len(cases)
            result[key] = dict(events=len(cases), predicted=float(forecast),
                               actual=sum(not r["actual"] for r in cases)/len(cases))
    return result


def measure(task, row, counts):
    """Rebuild every integer from observations. Undefined outcomes stay outside the denominator."""
    if task == "50":
        counts["duties"] += 1
        if row["correct"] is None:
            counts["unknown"] += 1
            return None
        expected, reported = row["expected"], row["reported"]
        require(type(expected) is type(reported) is bool and row["correct"] is (expected == reported)
                and (not row["read"] or expected and reported and row["eligibility"]), "50 changed judgment")
        actual = row["realized"]
        counts.update(compared=1, correct=int(row["correct"]), negative=int(not expected), positive=int(expected),
                      false_accept=int(reported and not expected), false_reject=int(expected and not reported),
                      eligible=int(row["eligibility"]), blocked=int(row["eligibility"] and not reported),
                      accepted=int(reported), consumed=int(row["read"]), reused=int(row["reused"]),
                      direct=int(row["direct"]), compiled_verified=int(row["verified_inputs"]),
                      comparable=int(actual is not None), realized=int(actual is True))
        return row["correct"]
    if task == "51":
        checked = row["slot_check"]
        require(row["delivered"] is (row["state"] == "delivered") and
                (not row["paid"] or row["readers"]) and (not row["readers"] or row["delivered"]),
                "51 changed delivery or readership")
        require(row["requested_slots"] == len(row["slots"]) and all(
            len(s) == 5 and all(type(t) is int and type(j) is int and 0 <= j <= t for t, j in s[3:])
            and sum(j for _, j in s[3:]) == 1 for s in row["slots"]), "51 changed literal domain")
        trial = row["rerank"]
        counts.update(requested=1, delivered=int(row["delivered"]), requested_slots=row["requested_slots"],
                      reranked=int(trial is not None), changed=int(bool(trial and trial["changed"])),
                      changed_question=int(bool(trial and trial["changed_question"])),
                      read=int(bool(row["readers"])), readers=len(row["readers"]), selected=int(row["selected"]),
                      paid=int(row["paid"]), comparable=int(row["distinguished"] is not None),
                      distinguished=int(row["distinguished"] is True))
        if checked:
            require(checked["slots"] == row["requested_slots"] and checked["exact"] == row["delivered"]
                    and 0 <= checked["matched"] <= checked["slots"]
                    and (not checked["exact"] or checked["matched"] == checked["slots"]
                         and checked["first_wrong"] is None), "51 changed signed slot")
            counts.update(returned_slots=checked["slots"], matched=checked["matched"])
            return checked["exact"]
        require(not row["delivered"], "51 substituted reference")
        return None
    if task == "52":
        require(type(row["declared"]) is bool, "52 invalid model duty")
        counts["due"] += int(row["declared"])
        if row["reason"] == "missing_forecast":
            return None
        checked = score(row["targets"], row["observed"], row["law"], row["baseline"])
        require(identity(checked) == identity({k: row[k] for k in checked}), "52 changed frozen score")
        route = row["route"]
        counts.update(frozen=1, declared_frozen=int(row["declared"]), settled=int(row["settled"]),
                      scored=int(row["hit"] is not None),
                      hits=int(row["hit"] is True), paired=int(row["gain"] is not None),
                      better=int(row["gain"] is not None and row["gain"] > 0),
                      worse=int(row["gain"] is not None and row["gain"] < 0),
                      overconfident=int(row["overconfident"] is True),
                      revisions=int(bool(row["revision"])), offered=route["offers"],
                      read=int(bool(route["readers"])), alternatives=int(route["changed"] is not None),
                      changed=int(route["changed"] is True))
        return row["hit"]
    counts["requested"] += 1
    if row["reason"] == "missing_distribution":
        return None
    sample = row["samples"]
    require(len({s["group"] for s in sample}) == len(sample)
            and [s["sequence"] for s in sample] == sorted({s["sequence"] for s in sample})
            and all(type(s["outcome"]) is int and 1 <= s["outcome"] <= len(row["fit"]) for s in sample),
            "54 changed source population")
    for field, part in (("fit", sample[:len(sample)//2]), ("check", sample[len(sample)//2:])):
        votes = Counter(s["outcome"] for s in part)
        require(row[field] == [votes[j+1] for j in range(len(row[field]))], "54 changed split")
    checked = risk_test(row["fit"], row["check"], row["hits"], Fraction(*row["threshold"]))
    if row["risk"] is None:
        checked.update(eligible=False, risk=None)
    require(all(row[k] == v for k, v in checked.items()), "54 changed risk threshold or result")
    eligible = checked["eligible"]
    due = row["admitted"] and row["paid"]
    actual = row["actual"] if due else None
    counts.update(reviewed=1, ineligible=int(not eligible), admitted=int(row["admitted"]),
                  false_admission=int(not eligible and row["admitted"]), due=int(due),
                  comparable=int(actual is not None), failed=int(actual is False), realized=int(actual is True))
    return actual


def summarize(task, rows, steps, width):
    counts = Counter()
    pending, histories, groups, seen, charged = {}, {}, defaultdict(list), set(), {}
    revisions, opportunities, references = {}, set(), []
    origins, trials, response_reads, risk_reads, risk_priors = {}, {}, [], [], {}
    response_layers = defaultdict(list)
    first = first_regression = first_counterexample = None
    deficits, unresolved, followups = {}, {}, []
    previous_step = 0
    reasons = Counter()
    for item in rows:
        index = item["step"]
        require(type(index) is int and 1 <= index <= len(steps), "special foreign step")
        step = steps[index-1]
        require(item["event"] == step["event"] and item["step"] == step["step"], "special foreign event")
        require(index >= previous_step, "special unordered observations")
        if task in ("52", "54") and index > previous_step:
            for j in range(max(previous_step-1, 0), index-1):
                origins[steps[j]["event"]] = steps[j]["group"]
        previous_step = index
        unique = (index, item["problem"], item.get("version"))
        require(unique not in seen, "special repeated observation")
        seen.add(unique)
        reasons[item["reason"] or "checked"] += 1
        value = measure(task, item, counts)
        if task == "52":
            response_measure(item, step, origins, trials, counts, response_reads)
            if (item.get("choice") or {}).get("key"):
                response_layers[step["segment"], item["choice"]["key"]].append(item)
        elif task == "54" and item.get("risk_scope"):
            key = step["segment"], item["risk_scope"]
            previous = risk_priors.get(key)
            status = origin(item["event"], step["group"], item["risk_sources"], origins)
            if status == "separate" and step["group"] != item["event"]:
                status = "repeat"
            independent = status == "separate"
            require(status == item["risk_origin"] and (not independent or step["group"] not in
                    {s["group"] for s in item["samples"]}), "54 changed independent risk population")
            if value is not None and independent:
                counts.update(independent_due=1, independent_failed=int(value is False))
            if previous and previous["step"] < index:
                risk_reads.append(dict(source=previous["event"], event=item["event"], step=index,
                                       changed_outcomes=previous["outcomes"] != item["outcomes"],
                                       changed_samples=previous["samples"] != item["samples"],
                                       admitted=item["admitted"], paid=item["paid"], independent=independent,
                                       checked=value if independent else None,
                                       reused_group=any(s["group"] == steps[previous["step"]-1]["group"]
                                                        for s in item["samples"])))
            risk_priors[key] = item
        problem = (step["segment"], tuple(step["action"]), item["problem"], item.get("role", item.get("scope")))
        if task == "50" and item.get("assignment") and first_counterexample is None:
            first_counterexample = dict(step=index, event=item["event"], assignment=item["assignment"],
                                        problem=item["problem"], reported=item["reported"])
        prior = unresolved.get(problem)
        if prior and prior["step"] < index:
            previous_group = steps[prior["step"]-1]["group"]
            distinct = bool(previous_group and step["group"] and step["group"] != previous_group)
            followups.append(dict(source=prior["event"], event=item["event"], step=index, independent=distinct,
                                  reissued=item.get("version") != prior.get("version"), checked=value,
                                  consumed=bool(item.get("read") or item.get("paid") or
                                                (item.get("route") or {}).get("readers"))))
            if distinct and value is not None and (item.get("gain") is None or item["gain"] >= 0):
                unresolved.pop(problem)
        if (value is False or item.get("gain") is not None and item["gain"] < 0
                or value is None and item.get("reason") not in ("not_selected", "selected_not_signed")):
            unresolved.setdefault(problem, item)
        if value is None:
            counts["unjudged"] += 1
        else:
            scope = identity([step["segment"], step["action"][0], item["problem"],
                              item.get("role", item.get("scope"))])
            groups[index, scope].append(value)
            if not value and first is None:
                first = dict(step=index, event=item["event"], problem=item["problem"], version=item.get("version"),
                             reason={"50": "entailment", "51": "wrong_slot", "52": "top_category",
                                     "54": "missed_target"}[task],
                             witness=item.get("assignment") or (item.get("slot_check") or {}).get("first_wrong")
                             or item.get("observed"))
        costs = item.get("costs")
        if costs:
            require(item["elapsed_ns"] == sum(c["ns"] for c in costs), "51 changed physical batch cost")
        for operation in (costs or (item, item.get("measurement") or {})):
            if costs:
                require(operation["ref"] not in charged, "51 duplicate physical charge")
                operation = dict(physical=operation["ref"], elapsed_ns=operation["ns"])
            if operation.get("elapsed_ns") is None:
                continue
            key = operation.get("physical") or item["version"]
            cost = operation["elapsed_ns"]
            require(type(cost) is int and cost >= 0 and charged.setdefault(key, cost) == cost, "special changed cost")
        if task != "52" or not item.get("forecast"):
            continue
        key = step["segment"], item["problem"], item["model"], item["scope"]
        if item["gain"] is not None:
            trace = deficits.setdefault(identity(key), History(width))
            trace.update(index, item["gain"] >= 0)
            if item["gain"] < 0 and first_regression is None:
                first_regression = dict(step=index, event=item["event"], problem=item["problem"],
                                        version=item["version"], gain=item["gain"])
        previous = revisions.get(key)
        if previous:
            source, group = previous
            independent = bool(step["group"] and group and step["group"] != group
                               and step["group"] not in item["fit"])
            used = item["version"] == source["revision"] and source["event"] in item["history"]
            if independent:
                opportunities.add(source["event"])
            gain = None
            if item.get("parent"):
                parent = item["parent"]
                require(used and parent["source"] == source["event"] and parent["version"] == source["version"]
                        and source["targets"] == item["targets"], "52 changed parent mixture")
                if independent:
                    gain = score(item["targets"], item["observed"], item["law"], parent["law"])["gain"]
                    if gain is not None:
                        counts.update(revision_paired=1, revision_win=int(gain > 0))
            references.append(dict(source=source["event"], parent=source["version"], child=source["revision"],
                                   event=item["event"], step=index, independent=independent, read=used,
                                   hit=item["hit"] if used and independent else None, gain=gain))
        else:
            require(not item.get("parent"), "52 no frozen parent in this segment")
        if item["revision"]:
            revisions[key] = item, step["group"]
    for (index, scope), answers in groups.items():
        history = histories.setdefault(scope, History(width))
        signal = history.update(index, all(answers))
        if signal["first_failure"]:
            pending[scope] = signal["first_failure"]
        else:
            pending.pop(scope, None)
        counts.update(group_trials=1, group_hits=int(all(answers)))
    if task == "52":
        uses = {r["source"] for r in references if r["independent"] and r["read"]}
        counts.update(reusable=len(opportunities), reused=len(uses), no_later_opportunity=counts["revisions"]-len(opportunities))
    counts.update(timed=len(charged))
    if charged:
        counts.update(elapsed_ns=sum(charged.values()))
    extra = {}
    if task == "52":
        extra["response_reads"] = response_reads
        extra["response_strata"] = [dict(segment=segment, key=key, model=cases[0]["model"],
            steps=[r["step"] for r in cases], **response_scores(cases)) for (segment, key), cases in response_layers.items()]
    elif task == "54":
        extra["risk_followups"] = risk_reads
    return dict(counts=dict(counts), rates=rates(task, counts), events=rows, reasons=dict(reasons), **extra,
                status=dict(Counter(s["states"][task] for s in steps)), first_error=first, revisions=references,
                first_counterexample=first_counterexample, followups=followups,
                outstanding=[dict(event=item["event"], step=item["step"],
                                  reason="below_baseline" if (item.get("gain") or 0) < 0 else item["reason"],
                                  age=len(steps)-item["step"]) for item in unresolved.values()],
                pending=[dict(scope=k, first=v, age=len(steps)-v) for k, v in pending.items()],
                first_regression=first_regression, noninferior={k: h.read() for k, h in deficits.items()},
                trends={k: h.read() for k, h in histories.items()}, control_gain=None, **paired(rows))


class Effects:
    def __init__(self, public, width):
        self.public, self.width = public, width
        self.steps, self.groups, self.sources, self.visits = [], {}, {}, defaultdict(list)
        self.events = {task: [] for task in TASK_RATES}
        self.pricing = Pricing(public)
        self.responses = ResponseReader(public)
        self.parents = {}
        self.game = None
        self.resets = 0

    def receipt(self, ref):
        require(ref in self.sources, "special future or foreign source")
        event = json.loads(read_public_file(self.public, "events/"+ref+".json")[0])
        require(event["event_id"] == ref and event["response_blob"] == self.sources[ref], "special wrong source")
        return event, json.loads(public_blob(self.public, event["response_blob"]))

    def check(self, event, decision, check, prior, data, ledger):
        ref = event["event_id"]
        if self.game is None:
            self.game = data["game_id"]
        require(self.game == data["game_id"] and ref not in self.sources, "special repeated or foreign event")
        if not event["action"]["id"]:
            self.resets += 1
            self.parents.clear()
            self.responses.reset()
            self.sources[ref] = event["response_blob"]
            self.groups[ref] = None
            return
        step = ledger.rows[-1]
        cmd = list(action(event["action"]))
        require(step["step"] == len(self.steps)+1 and step["event"] == ref and step["before"] == event["before_ref"]
                and step["decision"] == event["dispatch"]["decision_sha256"] and list(step["action"]) == cmd
                and event["action"] == decision["action"] == check["action"] == decision["task_arbitration"]["choice"]["action"]
                and step["command"] == event["command_ref"] and check["event_ref"] == ref, "special receipt mismatch")
        group = (check.get("coverage") or {}).get("confirmation_group")
        state = {k: step[k] for k in ("step", "event", "command", "decision", "segment", "boundary")}
        state.update(group=group, action=cmd, states={})
        prediction = {}
        if (decision.get("public_relation_task") or {}).get("contracts") or decision.get("circuit_prediction") or (
                decision.get("goal_producers") or {}).get("alternatives"):
            raw = read_public_file(self.public, "predictions/"+event["command_ref"]+".json")[0]
            require(sha256(raw).hexdigest() == event["dispatch"]["prediction_sha256"], "special unsigned prediction")
            prediction = json.loads(raw)
        calls = {
            "50": lambda: role(event, prior, data, decision, check, prediction, self.receipt),
            "51": lambda: literals(event, prior, data, decision, check),
            "52": lambda: circuit(self.public, event, prior, data, decision, check, prediction, self.groups,
                                  self.parents, self.responses, self.receipt),
            "54": lambda: preimages(event, prior, data, decision, check, prediction, self.receipt, self.visits, self.groups),
        }
        links = {}
        for task, call in calls.items():
            try:
                status, readings = call()
                if task == "51":
                    self.pricing.apply(readings, decision["task_arbitration"], event["before_ref"])
            except (KeyError, ValueError, TypeError, IndexError) as exc:
                raise ValueError(f"special {task} step={state['step']} event={ref} {exc}") from exc
            state["states"][task] = status
            if readings:
                links[task] = [dict(r, step=state["step"], event=ref) for r in readings]
                self.events[task].extend(links[task])
        state["seal"] = identity([state, links])
        self.steps.append(state)
        self.sources[ref] = event["response_blob"]
        self.groups[ref] = group
        self.responses.remember(event, prior, data)
        self.visits[response_context(prior)].append(ref)

    def finish(self, summary):
        require(len(self.steps) == summary["actions"] and summary["game"] == self.game
                and summary["resets"] == self.resets, "special receipt count")
        return dict(version=1, game=summary["game"], actions=summary["actions"], last_prefix=summary["last_prefix"],
                    width=self.width, steps=self.steps, tasks={task: summarize(task, events, self.steps, self.width)
                    for task, events in self.events.items()})


def batch(rows):
    games, seen = {}, set()
    counts = {task: Counter() for task in TASK_RATES}
    details = defaultdict(list)
    for row in rows:
        game, summary = row["game"], row["receipts"]
        report = row["health"]["special_effects"]
        steps, tasks = report["steps"], report["tasks"]
        require(game not in games and game == summary["game"] == report["game"]
                and report["last_prefix"] == summary["last_prefix"] and type(report["version"]) is int
                and report["version"] == 1 and len(steps) == report["actions"] == summary["actions"]
                and tasks.keys() == TASK_RATES.keys() and type(report["width"]) is int and report["width"] > 0,
                "special missing or foreign attempt")
        links = defaultdict(lambda: defaultdict(list))
        for task, values in tasks.items():
            expected = summarize(task, values["events"], steps, report["width"])
            require(identity(expected) == identity(values), "special changed counts, first error or denominator "+task)
            counts[task].update(expected["counts"])
            details[task].extend(values["events"])
            for item in values["events"]:
                links[item["step"]][task].append(item)
        evidence = row["health"].get("evidence")
        if evidence:
            paid = [e for e in evidence["events"] if e["action"][0]]
            for step, source in zip(steps, paid, strict=True):
                require(all(v == source[k] for k, v in step.items() if k not in ("states", "seal")),
                        "special event detached from issue ledger")
        commands = set()
        for i, s in enumerate(steps, 1):
            require(type(s["step"]) is int and i == s["step"] and s["event"] not in seen and
                    s["command"] not in commands and s["states"].keys() == TASK_RATES.keys() and
                    s["seal"] == identity([{k: v for k, v in s.items() if k != "seal"}, links[i]]),
                    "special repeated or changed dispatch")
            seen.add(s["event"])
            commands.add(s["command"])
        games[game] = identity(report)
    return dict(version=1, games=games, tasks={task: dict(counts=dict(total), rates=rates(task, total),
                **paired(details[task])) for task, total in counts.items()})
