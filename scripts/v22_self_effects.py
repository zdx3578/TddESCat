"""Task 65. Audit prospective self-assessments against independent receipts.

Diagnostic forecasts can only influence subsequent diagnostic rules. A correct
alarm does not establish that the underlying prediction or action was fixed.
"""
from collections import Counter, defaultdict
from functools import lru_cache
import json

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v21_generator_ledger import logical_ledger, read_state
from scripts.v21_generator_lineage import active_lineage
from scripts.v22_health import History, identity, rate, require
from scripts import v22_self_witnesses as witnesses


from scripts.v22_effect_metrics import SELF as TASK_RATES

KEYS = ("step", "event", "before", "sequence", "segment", "command", "action", "decision",
        "response", "boundary", "group", "check", "checkpoint")
TESTS = ("wrong_write", "missed_change", "ordered_path", "bound_members", "empty_expansion")


def rates(counts):
    result = {}
    for key, (hit, trial) in TASK_RATES["65"].items():
        n, d = counts[hit], counts[trial]
        require(type(n) is type(d) is int and 0 <= n <= d, "65 invalid population "+key)
        result[key] = rate(n, d)
    return result


def scope(row, decision):
    domain = decision.get("operational_domain")
    work = None
    if domain is not None:
        tested = domain["counts"].get("tested_members", 0)
        require(type(tested) is int and tested >= 0, "65 member expansion")
        work = dict(tested=tested, offered=len(domain["offers"]), probes=len(domain["probes"]))
    return dict(version=1, before=row["before"], command=row["command"], level=row["level"],
                action=row["action"][0], work=work)


def measurements(prior, current, decision, row, work, verified):
    """Use the already independently replayed ordered path. Read pixels for the
    endpoint and operational promises, including internal holds, directly."""
    import numpy as np
    from scripts.v22_health import edits
    if row["boundary"] != "continuous":
        return {}
    ticket = decision["adjacent_effect"]
    before, after = (np.asarray(r["frame"][-1]) for r in (prior, current))
    truth = edits(before, after)
    planned = {tuple(r[1:]) for r in ticket["forecast"]["edits"] if r[0] == 0}
    actual = {}
    if planned:
        actual["wrong_write"] = not planned <= truth
    if truth:
        actual["missed_change"] = not truth <= planned
    ordered = verified["order"]["status"]
    if ordered in ("passed", "failed"):
        actual["ordered_path"] = ordered == "failed"
    claims = [c for c in (ticket.get("operational") or {}).get("claims", ()) if c["kind"] == "operational"]
    if claims:
        actual["bound_members"] = any(int(after[y, x]) != value for c in claims for x, y, _, value in c["targets"])
    if work and work["tested"]:
        actual["empty_expansion"] = not (work["offered"] or work["probes"])
    return actual


def fit(game, window, through, segment, level, parent, samples):
    """Independently reconstruct the observed partition and distinct origins."""
    groups, domain, sources = set(), defaultdict(dict), []
    for row in samples:
        readings = row["actual"]
        if not readings:
            continue
        sources.append(row["event"])
        group = row["group"]
        groups.add(group)
        for task, failure in readings.items():
            key = row["action"][0], task
            require(task in TESTS and type(failure) is bool, "65 invalid outcome")
            domain[key][group] = max(failure, domain[key].get(group, False))
    rules = []
    for (command, label), evidence in sorted(domain.items()):
        observed = sorted(evidence)
        failed = sorted(g for g, value in evidence.items() if value)
        advantage = 2*len(failed) - len(observed)
        identifier = identity([1, game, window, segment, level, parent, command, label, observed, failed])
        rules.append(dict(id=identifier, action=command, task=label, groups=observed, failed=failed,
                          warn=advantage > 0 if advantage else None))
    return dict(version=1, window=window, segment=segment, level=level, generator=parent, through=through,
                sources=sources, groups=sorted(groups), rules=rules)


def application(base, epoch, ref, model, status):
    if status != "read":
        return dict(base, epoch=epoch, record=ref, status=status, generator=None, excluded=[], rules=[])
    rules = [dict(task=r["task"], rule=r["id"], warn=r["warn"])
             for r in model["rules"] if r["action"] == base["action"]]
    return dict(base, epoch=epoch, record=ref, status=status, generator=model["generator"],
                excluded=model["groups"], rules=rules)


def grade(used, group, actual):
    calls = {r["task"]: r["warn"] for r in used["rules"]}
    rows = []
    for task in TESTS:
        if task not in actual:
            continue
        failed, flagged = actual[task], calls.get(task)
        if used["status"] != "read" or group is None or group in used["excluded"]:
            outcome = "unscored"
        elif failed:
            outcome = "hit" if flagged else "miss"
        elif flagged is True:
            outcome = "false_alarm"
        else:
            outcome = "clear" if flagged is False else "unpredicted"
        rows.append(dict(task=task, failed=failed, outcome=outcome))
    return dict(version=1, record=used["record"], group=group, rows=rows)


def training_slice(steps, end, width, invalid):
    current = steps[end-1]
    offset = current["sequence"] - end
    return [s for s in steps[end-width:end] if s["sequence"]-s["step"] == offset
            and s["level"] == s["next_level"] == current["next_level"]
            and s["verdict"] in ("L", "R", "F") and s["group"] is not None
            and s["event"] not in invalid and s["group"] not in invalid]


def available(row, model, previous, invalid, generator):
    if previous.get("open_count"):
        return "pending"
    if not previous.get("head"):
        return "untrained"
    if model is None:
        return "unavailable"
    if row["level"] != model["level"] or row["sequence"]-row["step"] != model["segment"]:
        return "changed_scope"
    if model["version"] == 2 and not 0 < row["step"]-model["through"] <= 5:
        return "expired"
    if generator != model["generator"]:
        return "changed_generator"
    if not invalid.isdisjoint(model["sources"]) or not invalid.isdisjoint(model["groups"]):
        return "withdrawn"
    return "read"


def verify_window(game, current, steps, width):
    block = current["publication"]
    end = current["step"]
    require(end >= width and end % width == 0 and not current["open_count"] and
            current["head"] == block["record"], "65 open or premature publication")
    samples = training_slice(steps, end, width, set(block["invalid"]))
    expected = fit(game, block["window"], end, current["sequence"]-end, current["next_level"],
                   block["parent"], samples)
    if "profile" in current:
        expected = witnesses.publication(expected, samples, game, set(block["invalid"]))
    require(identity(expected) == identity(block["model"]), "65 altered fit or parent")
    return expected


def summarize(game, steps, width):
    """Replay same-event payments and then follow corrections in chronological order."""
    counts, reasons = Counter(), Counter()
    problems, revisions, timeline = [], {}, []
    active = {}
    events = {}
    histories, scoped, latest = {}, defaultdict(Counter), {}
    first = None
    used_groups = set()
    modern = bool(steps and "profile" in steps[0])
    origins, comparison = {}, witnesses.Comparison()
    for index, row in enumerate(steps, 1):
        ref, code = row["event"], row["action"][0]
        require(row["step"] == index and ref not in events, "65 repeated receipt")
        events[ref] = row
        require(("profile" in row) == modern and not (modern and row.get("legacy")), "65 mixed protocols")
        if row.get("legacy"):
            reasons["predates_forecast"] += 1
            continue
        view = row["used"]
        prior = row["prior"]
        model = active.get(prior["head"])
        status = ("interleaved" if row["isolated"] else
                  available(row, model, prior, set(row["withdrawn"]), row["generator"]))
        expected = application(dict(version=1, before=row["before"], command=row["command"], level=row["level"],
                                    action=code, work=row["work"]),
                               None if row["isolated"] else prior["checkpoint"],
                               None if row["isolated"] else prior["head"], model, status)
        if modern:
            expected = witnesses.application(expected, row["profile"], model, row["generator"], origins,
                                             set(row["withdrawn"]))
            origins[ref] = row["group"]
        require(identity(view) == identity(expected), "65 forecast not bound to committed parent")
        settlement = grade(view, row["group"], row["actual"])
        if modern:
            settlement = witnesses.assessment(settlement, view, row["actual"], ref, row["part_confirmed"])
        require(identity(settlement) == identity(row["assessment"]), "65 changed feedback")
        if status != "read":
            reasons[status] += 1
        else:
            require(model["through"] < index and ref not in model["sources"], "65 in-sample diagnosis")
            counts.update(reads=1)
        rules = {r["task"]: r for r in view["rules"]}
        for label, rule in rules.items():
            if label not in row["actual"]:
                reasons["no_applicable_result/"+label] += 1
        for result in settlement["rows"]:
            task, outcome, failure = result["task"], result["outcome"], result["failed"]
            rule = rules.get(task)
            domain = (row["sequence"]-index, row["level"], view["generator"], code, task)
            once = (view["record"], domain, row["group"])
            if outcome == "unscored" or once in used_groups:
                reasons[("not_independent" if outcome == "unscored" else "repeated_group")+"/"+task] += 1
                continue
            used_groups.add(once)
            if modern:
                comparison.add(row, result, model)
            applied = rule is not None and rule["warn"] is not None
            correct = outcome in ("hit", "clear")
            missed = outcome == "miss"
            false = outcome == "false_alarm"
            for c in (counts, scoped[task]):
                c.update(opportunities=1, answers=int(applied), correct=int(correct), due=1, settled=1,
                         alarms=int(outcome in ("hit", "false_alarm")), failures=int(failure),
                         true_alarm=int(outcome == "hit"), false_alarm=int(false), missed=int(missed),
                         errors=int(missed or false), empty=int(failure and task == "empty_expansion"),
                         flagged_empty=int(task == "empty_expansion" and outcome == "hit"))
            key = identity(domain)
            item = dict(event=ref, step=index, task=task, action=code, outcome=outcome, group=row["group"],
                        rule=rule["rule"] if rule else None, scope=key, parent=view["generator"])
            if applied or failure:
                history = histories.setdefault(key, History(width))
                snapshot = history.update(index, correct)
                if snapshot["trend"] == "worsening_twice":
                    timeline.append(dict(item, windows=snapshot["ranges_latest_first"]))
            if false or missed:
                first = first or item
                problems.append(item)
                latest[ref, task] = item
            if applied and rule["rule"] in revisions:
                revision = revisions[rule["rule"]]
                require(revision["scope"] == key and revision["effective_after"] < index and
                        row["group"] not in revision["excluded"], "65 invalid revision reuse")
                if "first_use" not in revision:
                    revision["first_use"] = item
                    revision["state"] = "verified" if correct else "failed"
                    counts.update(reusable=1, reused=1, improved=int(correct))
                elif not correct and revision["state"] == "verified":
                    revision.update(state="reopened", reopened=item)
        if row["publication"] is not None:
            fresh = verify_window(game, row, steps, width)
            require(row["head"] not in active, "65 duplicate forecast")
            active[row["head"]] = fresh
            for rule in fresh["rules"]:
                if rule["warn"] is None:
                    continue
                key = identity((fresh["segment"], fresh["level"], fresh["generator"], rule["action"], rule["task"]))
                parents = [latest[e, rule["task"]] for e in fresh["sources"] if (e, rule["task"]) in latest]
                parents = [r for r in parents if r["scope"] == key and r["outcome"] ==
                           ("miss" if rule["warn"] else "false_alarm")]
                if parents:
                    require(rule["id"] not in revisions, "65 duplicate revision")
                    revisions[rule["id"]] = dict(scope=key, parents=parents, excluded=fresh["groups"],
                                                 effective_after=index, state="awaiting_independent_use")
                    counts.update(revisions=1, addressed=len(parents))
    require(counts["failures"] == counts["true_alarm"]+counts["missed"] and
            counts["alarms"] == counts["true_alarm"]+counts["false_alarm"], "65 incomplete error matrix")
    extra = dict(counterfactual=comparison.report()) if modern else {}
    return dict(counts=dict(counts), rates=rates(counts), events=problems, first_error=first, **extra,
                per_task={k: dict(v) for k, v in scoped.items()}, pending=dict(reasons),
                revisions=revisions, trends={k: h.read() for k, h in histories.items()}, alerts=timeline,
                control_gain=None, object_repair=None)


class Effects:
    def __init__(self, public, width):
        self.public, self.width = public, width
        self.session = json.loads(read_public_file(public, "learning/session.json")[0])
        flag = self.session.get("self_forecast_version", 0)
        require(type(flag) is int and flag in (0, 1, 2) and
                (flag or "self_forecast_version" not in self.session or self.session["frozen"]) and
                (not flag or (not self.session["frozen"] and self.session["window_carry_version"] == 3
                              and self.session["generator_lineage_version"] == 1)), "65 invalid session")
        self.enabled = bool(flag)
        self.version = flag
        self.samples = []
        self.order = []
        self.result = None
        self.blob = lru_cache(maxsize=16)(lambda ref: public_blob(public, ref))

    def load(self, ref):
        return json.loads(self.blob(ref))

    def lineage(self, manifest):
        ledger, invalid, _ = read_state(manifest["graph"], self.blob, session=self.session, manifest=manifest)
        parent = active_lineage(logical_ledger(ledger), invalid, self.load)
        return parent["generator"]["definition"], invalid

    def check(self, event, decision, check, prior, data, ledger, *, verified=None):
        self.order.append(event["event_id"])
        if not event["action"]["id"]:
            return
        if not self.enabled:
            require("self_application" not in decision and "self_assessment" not in check,
                    "65 unregistered forecast")
            self.samples.append(dict(legacy=True))
            return
        row = ledger.rows[-1]
        used, assessment = decision["self_application"], check["self_assessment"]
        require(used["version"] == assessment["version"] == self.version, "65 changed session protocol")
        sample = dict(level=prior["levels_completed"], next_level=data["levels_completed"],
                      isolated="isolated_probe" in decision, used=used, assessment=assessment)
        work = scope(dict(row, level=sample["level"]), decision)["work"]
        actual = measurements(prior, data, decision, row, work, verified)
        if self.version == 2:
            profile = witnesses.frozen(decision)
            supported = witnesses.write_result(profile, decision, check, event["event_id"], prior, data,
                                               row["boundary"] == "continuous")
            sample.update(profile=profile, part_confirmed=supported)
        self.samples.append(dict(sample, work=work, actual=actual))

    def reconstruct(self, game, evidence):
        steps, previous, model, origins = [], None, None, {}
        for source in evidence:
            current = self.load(source["checkpoint"])
            ref = (current.get("self_diagnosis") or {}).get("record")
            require(current["event"] == source["event"] and current["sequence"] == source["sequence"],
                    "65 detached checkpoint")
            if source["action"][0]:
                i = len(steps)
                step = {k: source.get(k) for k in KEYS}
                step.update(self.samples[i], head=ref, open_count=source["open_count"], verdict=source.get("verdict"),
                            prior=previous, publication=None, generator=None, withdrawn=[])
                require(previous and previous["event"] == step["before"] and previous["sequence"]+1 == step["sequence"],
                        "65 stale predecessor")
                if (model or step.get("profile")) and not previous["open_count"] and not step["isolated"]:
                    before = self.load(previous["checkpoint"])
                    parent, invalid = self.lineage(before)
                    refs = witnesses.dependencies(step.get("profile", []), origins, model)
                    if model:
                        refs.update(model["sources"]+model["groups"])
                    step.update(generator=parent, withdrawn=sorted(invalid.intersection(refs)))
                origins[step["event"]] = step["group"]
                steps.append(step)
                if ref != previous["head"]:
                    require(ref, "65 dropped diagnosis")
                    body = self.load(ref)
                    require(body["previous_record"] == previous["head"] and body["game"] == game and
                            body["source_sequence"] == step["sequence"] and body["raw_cutoff"] == step["event"]
                            and body["end_step"] == step["step"], "65 switched diagnosis")
                    model = body.get("self_forecast")
                    eligible = (body["phase"] == "settled" and not body["final"] and not body["frozen"]
                                and not source["open_count"] and step["step"] % self.width == 0)
                    require((model is not None) == eligible, "65 lost or premature warning window")
                    if model is not None:
                        parent, invalid = self.lineage(current)
                        cases = steps[-self.width:]
                        require(body["start_step"] == cases[0]["step"] and len(cases) == self.width and
                                not body["cognition"]["open"] and len(body["interventions"]) == len(cases),
                                "65 partial source window")
                        for item, s in zip(body["interventions"], cases, strict=True):
                            require(all(item[k] == s[k] for k in ("event","command","sequence","before","check","verdict"))
                                    and item["action"]["id"] == s["action"][0], "65 source evidence")
                        refs = {s[k] for s in cases for k in ("event","group")}
                        for s in cases:
                            refs.update(witnesses.dependencies(s.get("profile", []), origins, None))
                        removed = sorted(refs & invalid)
                        step["publication"] = dict(window=body["id"], record=ref, model=model, parent=parent,
                                                   invalid=removed)
                        model = verify_window(game, step, steps, self.width)
            previous = {k:source[k] for k in ("sequence","event","checkpoint","open_count")}
            previous["head"] = ref
        return steps

    def finish(self, summary):
        if self.result is not None:
            return self.result
        evidence = self.evidence.events
        require(self.order == [e["event"] for e in evidence] and len(self.samples) == summary["actions"]
                and len(self.order)-len(self.samples) == summary["resets"], "65 lost an original event")
        if self.enabled:
            steps = self.reconstruct(summary["game"], evidence)
        else:
            steps = [dict({k:e.get(k) for k in KEYS}, legacy=True) for e in evidence if e["action"][0]]
        self.blob.cache_clear()
        table = summarize(summary["game"], steps, self.width)
        self.result = dict(version=1, game=summary["game"], steps=steps, width=self.width, enabled=self.enabled,
                           actions=len(steps), last_prefix=summary["last_prefix"], tasks={"65":table})
        if self.version == 2:
            self.result["forecast_version"] = 2
        return self.result


def batch(rows):
    totals, seen = Counter(), set()
    for row in rows:
        game, health, summary = row["game"], row["health"], row["receipts"]
        section, evidence = health["self_effects"], health["evidence"]
        steps = section["steps"]
        version = section.get("forecast_version", int(section["enabled"]))
        require(type(version) is int and version in (0, 1, 2) and bool(version) == section["enabled"] and
                all(("profile" in s) == (version == 2) for s in steps), "65 changed batch protocol")
        require(game not in seen and game == section["game"] == summary["game"]
                and section["width"] == evidence["width"] and section["version"] == 1
                and section["last_prefix"] == summary["last_prefix"]
                and len(steps) == section["actions"] == summary["actions"], "65 mixed attempt")
        seen.add(game)
        previous, index = None, 0
        for source in evidence["events"]:
            if source["action"][0]:
                step = steps[index]
                require(all(step[k] == source.get(k) for k in KEYS) and
                        section["enabled"] is (not step.get("legacy", False)), "65 changed payment")
                if section["enabled"]:
                    require(all(previous[k] == step["prior"][k] for k in ("event","sequence","checkpoint","open_count"))
                            and step["open_count"] == source["open_count"] and step["verdict"] == source.get("verdict")
                            and (not previous["action"][0] or step["prior"]["head"] == steps[index-1]["head"]),
                            "65 changed prior window")
                index += 1
            previous = source
        table = summarize(game, steps, section["width"])
        require(identity(table) == identity(section["tasks"]["65"]), "65 altered errors or revision")
        totals.update(table["counts"])
    return dict(tasks={"65": dict(counts=dict(totals), rates=rates(totals))}, control_gain=None)
