"""Receipt-level closure for V22 clocks, numeric and directional facts, and reopened readers."""
from collections import Counter, defaultdict
import json

import numpy as np

from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import read_public_file
from scripts.v22_health import History, edits, identity, rate, require
from scripts.v22_operational import action
from scripts.v22_reading_roles import review_roles
from scripts.v22_step_readings import layers

# Each ratio has one physical population. Never pool programmes, pixels and dispatches.
MEASURES = {
    "08": ("clock_phase", "delay_due", "lag_signature", "command_signature"),
    "11": ("numeric_exact", "boundary_hit", "numeric_read"),
    "12": ("direction_agree", "direction_unsafe", "direction_members"),
    "16": ("omission_open", "omission_first_read", "omission_removed", "omission_answer"),
    "17": ("deletion_witness", "families_agree", "families_effect"),
    "19": ("conflict_reopen", "dimension_separates", "dimension_stale"),
}
TASK_RATES = {task: {"rd_"+name: ("rd_"+name+"_hits", "rd_"+name+"_trials") for name in names}
              for task, names in MEASURES.items()}
READING_RATES = {name: fields for group in TASK_RATES.values() for name, fields in group.items()}
NEGATIVE = {"direction_unsafe", "dimension_stale"}


def metrics(counts, definitions=READING_RATES):
    out = {}
    for name, (num, den) in definitions.items():
        n, d = counts.get(num, 0), counts.get(den, 0)
        require(type(n) is type(d) is int and 0 <= n <= d, "invalid reading population "+name)
        out[name] = rate(n, d)
    return out


def first_difference(ticket, before, after):
    """Earliest surviving difference per site; a transient wrong layer is recorded separately."""
    truth = edits(before, after)
    if len(truth) < 2 or not ticket:
        return None
    changes, _ = layers(ticket, before)
    order = ("local", "generated", "members", "registered", "final")
    maps = {name: {p[:2]: p[3] for p in changes[name]} for name in order}
    actual = {p[:2]: p[3] for p in truth}
    totals, first = Counter(), {}
    for site in sorted(set(actual).union(*maps.values())):
        want = actual.get(site)
        wrong = [maps[k].get(site) != want for k in order]
        start = 0
        for i, is_wrong in enumerate(wrong):
            if not is_wrong:
                start = i+1
        if any(wrong[:start]):
            totals["corrected"] += 1
        if start == len(order):
            continue
        layer = order[start]
        got = maps[layer].get(site)
        kind = "omitted" if got is None else "extra" if want is None else "wrong_value"
        totals[layer] += 1
        first.setdefault(layer, dict(site=list(site), kind=kind, expected=got, actual=want,
                                     final=maps["final"].get(site)))
    return dict(actual=len(actual), layers=dict(totals), first=first, causal_authority=False)


class ReadingSources:
    """Intern repeated inverse queries. Keep the exact job, members, proof and supplier recoverable."""

    def __init__(self):
        self.hashes, self.evidence = {}, {}
        self.pool = dict(version=1, hashes=[], evidence=[])

    def _id(self, key):
        if key not in self.hashes:
            self.hashes[key] = len(self.hashes)
            self.pool["hashes"].append(key)
        return self.hashes[key]

    def pack(self, reading):
        body = dict(reading)
        evidence = dict(body.pop("evidence"))
        version = body.pop("version")
        definition = evidence.pop("definition")
        refs = [self._id(body.pop("problem")), self._id(version), self._id(definition)]
        # A supplier can be absent, explicitly null, or a distinct paid issuance.
        supplier = self._id(evidence.pop("supplier")) if "supplier" in evidence else None
        key = identity(evidence)
        if key not in self.evidence:
            self.evidence[key] = len(self.evidence)
            self.pool["evidence"].append(evidence)
        refs.append(self.evidence[key])
        if supplier is not None:
            refs.append(supplier)
        return dict(body, source=refs)


def iter_readings(report, event):
    """Losslessly expand a task event. Inline records are also understood."""
    pool = report.get("sources")
    for row in event["readings"]:
        if "source" not in row:
            yield row
            continue
        require(pool and type(pool["version"]) is int and pool["version"] == 1
                and set(pool) == {"version", "hashes", "evidence"}, "unregistered reading references")
        expanded = dict(row)
        refs = expanded.pop("source")
        hashes = pool["hashes"]
        require(len(refs) in (4, 5) and all(type(i) is int and 0 <= i <
                len(pool["evidence"] if j == 3 else hashes) for j, i in enumerate(refs))
                and not expanded.keys() & {"problem", "version", "evidence"}, "invalid reading reference")
        detail = pool["evidence"][refs[3]]
        require(not detail.keys() & {"definition", "supplier"}, "ambiguous reading evidence")
        evidence = dict(detail, definition=hashes[refs[2]])
        if len(refs) == 5:
            evidence["supplier"] = hashes[refs[4]]
        yield dict(expanded, problem=hashes[refs[0]], version=hashes[refs[1]], evidence=evidence)


class ReadingEffects:
    """Keep references and unresolved obligations. Images stay in the existing public ledger."""

    def __init__(self, public, width):
        from scripts.v22_reading_windows import WindowReadings
        self.public, self.width = public, width
        self.session = json.loads(read_public_file(public, "learning/session.json")[0])
        self.groups = confirmation_groups(self.session)
        self.events = {}
        self.steps = []
        self.windows = WindowReadings(public, self.session, self.events)
        self.histories, self.problems = {}, {}
        self.trials = defaultdict(list)
        self.revisions = []
        self.segment = None
        self.protocol = None
        self.seen_gaps = set()
        self.first_reads = set()
        self.clashes = set()
        self.row = None

    def sample(self, name, key, result, reason, *, consumed=False, version=None, evidence=None,
               training=(), changed=False, required=True):
        task = next(k for k in MEASURES if name in MEASURES[k])
        require(result is None or type(result) is bool, "invalid reading verdict")
        problem = identity([self.row["segment"], task, name, key])
        hit = None if result is None else (not result if name in NEGATIVE else result)
        observation = dict(problem=problem, metric=name, result=result, reason=reason, consumed=consumed,
                           version=version, required=required)
        if evidence is not None:
            observation["evidence"] = evidence
        self.row["readings"][task].append(observation)
        if hit is None:
            return
        self.trials[problem].append(hit)
        prior = self.problems.get(problem)
        if prior and consumed and version and changed and prior["version"] != version:
            parent = prior["event"]
            sources = set(training)
            train_groups = {self.groups.get(ref) for ref in sources}
            current = self.groups.get(self.row["event"])
            if parent in sources and current and None not in train_groups and current not in train_groups:
                self._revision(task, problem, prior, version, current, hit)
        if not hit and (not prior or prior["state"] == "reused"):
            self.problems[problem] = dict(task=task, metric=name, event=self.row["event"], key=key,
                                          step=self.row["step"], version=version, reason=reason,
                                          evidence=evidence, state="open", segment=self.row["segment"])

    def _revision(self, task, problem, prior, version, group, hit):
        # The first clean test of this definition is admission, never its own reuse.
        admission = prior.get("admission")
        if admission and admission["version"] == version and admission["group"] != group:
            state = "reused" if hit else "reopened"
            self.revisions.append(dict(task=task, problem=problem, parent=prior["version"], failure=prior["event"],
                                       admission=admission, child=version, event=self.row["event"],
                                       group=group, state=state, hit=hit, runtime_admission=None))
            prior["state"] = state
            if not hit:
                prior.update(event=self.row["event"], version=version, step=self.row["step"], admission=None)
        elif hit and (not admission or admission["version"] != version):
            prior.update(state="admitted", admission=dict(event=self.row["event"], step=self.row["step"],
                                                          version=version, group=group, basis="independent_replay"))
        elif not hit and admission and admission["version"] == version:
            prior.update(state="open", admission=None)

    def _boundary(self):
        for issue in self.problems.values():
            if issue["state"] in ("open", "admitted", "reopened"):
                issue["state"] = "truncated"
        self.windows.boundary()
        self.seen_gaps.clear()
        self.first_reads.clear()

    def check(self, event, decision, check, prior, data, ledger):
        ref = event["event_id"]
        require(ref not in self.events and event["completion"] == "confirmed", "duplicate or unconfirmed reading event")
        self.events[ref] = event
        if not event["action"]["id"]:
            self._boundary()
            self.segment = None
            return
        actual = ledger.rows[-1]
        require(actual["event"] == ref and actual["before"] == event["before_ref"]
                and actual["step"] == len(self.steps)+1 and actual["command"] == event["command_ref"]
                and tuple(actual["action"]) == action(event["action"]) and decision["action"] == event["action"]
                and actual["decision"] == event["dispatch"]["decision_sha256"], "unbound reading effect")
        record_confirmation_group(self.groups, event, decision, check, lambda k: (self.events[k],))
        if self.segment is not None and self.segment != actual["segment"]:
            self._boundary()
        self.segment = actual["segment"]
        self.row = {k: actual[k] for k in ("event", "before", "step", "command", "decision", "segment", "boundary")}
        self.row.update(action=list(actual["action"]), response=event["response_blob"],
                        readings={k: [] for k in MEASURES}, group=self.groups.get(ref))
        self.steps.append(self.row)
        continuous = actual["boundary"] == "continuous"
        if continuous:
            self.row["difference"] = first_difference(decision.get("adjacent_effect"),
                                                      np.asarray(prior["frame"][-1]), np.asarray(data["frame"][-1]))
        self.windows.check(self, event, decision, check, prior, data)
        report = decision.get("operational_domain")
        if report:
            declared = "reading_review" in report
            if self.protocol is None:
                self.protocol = declared
            require(declared == self.protocol and ref not in report["events"], "changed role evidence version or future input")
            self._roles(report, ledger, decision, prior, data, continuous)
        for problem, votes in self.trials.items():
            history = self.histories.setdefault(problem, History(self.width))
            history.update(actual["step"], all(votes))
        self.trials.clear()
        if not continuous:
            self._boundary()

    def _roles(self, report, ledger, decision, prior, data, continuous):
        frame = prior["frame"][-1]
        claims = ((decision.get("adjacent_effect") or {}).get("operational") or {}).get("claims", ())
        paid = {c["supplier"]: c for c in claims if c["kind"] == "operational"}
        for work in review_roles(report, ledger.history, frame, prior["available_actions"]):
            job, table, p = work["job"], work["table"], work["program"]
            shape = job["pattern"]
            domain = identity([shape, job["origins"]])
            slot = work["slot"]
            stamp = table["version"] if p else identity([domain, table["atoms"], table["family"]])
            version = identity([domain, table["family"], table["reader"]])
            sources = [r for r, _ in table["atoms"]]
            declared = work["declared"]
            for key, pair in table["initial"].items():
                root = identity([self.segment, domain, key, [table["atoms"][i-1] for i in pair]])
                if root in self.clashes:
                    continue
                self.clashes.add(root)
                resolved = [i for i, f in enumerate(table["inputs"]) if (f["command"], f["radius"]) == key]
                unresolved = any(table["values"][i] is None for i in resolved)
                witness = dict(job=slot, rows=pair, atoms=[table["atoms"][i-1] for i in pair], status=table["status"],
                               unresolved=unresolved, definition=stamp)
                observed = bool(p) or declared
                witness["blocked_pairs"] = list(table["blocked"].values())
                self.sample("conflict_reopen", [domain, key], True if observed else None,
                            "isolated" if unresolved and observed else "refined" if observed else "legacy_missing_fit",
                            consumed=observed, version=version, evidence=witness)
            if table["status"] != "fitted":
                continue
            for j, (family, tests) in enumerate(zip(table["family"], table["cuts"], strict=True)):
                for name, cut in zip(family, tests, strict=True):
                    supplied = bool(p and (j == 0 or p.get("scope_deletions"))) or (
                        declared and j > 0 and None not in table["values"])
                    self.sample("deletion_witness", [domain, family, name], bool(any(cut)) if supplied else None,
                                "known" if cut[0] else "scope_boundary", consumed=supplied, version=version,
                                evidence=dict(job=slot, family=j+1, axis=name, rows=cut, definition=stamp,
                                              producer_witness=supplied))
            for query in work["queries"]:
                cmd, origin, offer = query["command"], query["origin"], query["offer"]
                qid = [domain, origin, cmd]
                evidence = dict(job=slot, origin=origin, command=cmd, definition=stamp,
                                offsets=query["offsets"], missing=query["missing"], conflict=query["disputed"],
                                missing_policy=query["missing_policy"], policy_conflict=query["disputed_policy"])
                if offer:
                    evidence.update(slot=offer.get("slot"), supplier=offer.get("supplier"))
                claim = paid.pop(offer.get("supplier"), None) if offer else None
                readable = query["answer"] is not None
                reason = ("conflict" if query["disputed"] or query["disputed_policy"] else "missing") if not readable else (
                    "issued" if claim else "no_offer" if not offer else "joint_rejected" if "slot" not in offer else
                    "capacity" if not offer["admitted"] else "unselected")
                self.sample("families_agree", qid, not (query["missing"] or query["disputed"]),
                            reason, consumed=bool(offer), version=version, evidence=evidence)
                if cmd[0] == 6:
                    self.sample("direction_agree", qid, readable, reason, consumed=bool(offer), version=version,
                                evidence=evidence)
                    if not readable:
                        self.sample("direction_unsafe", qid, bool(offer), reason, version=version, evidence=evidence)
                if not claim:
                    continue
                require(readable and p is not None and claim["slot"] == offer["slot"] and offer["admitted"]
                        and tuple(self.row["action"]) == cmd and identity(claim["targets"]) == offer["target"],
                        "changed role member or unpaid command")
                mismatch = None
                if continuous:
                    for x, y, _, target in claim["targets"]:
                        seen = data["frame"][-1][y][x]
                        if target != seen:
                            mismatch = [x, y, target, seen]
                            break
                hit = mismatch is None if continuous else None
                usage = dict(evidence, first_wrong=mismatch, members=len(claim["targets"]))
                key = cmd[0], query["radius"]
                for metric in ("families_effect", "direction_members") if cmd[0] == 6 else ("families_effect",):
                    self.sample(metric, qid, hit, "member_error" if mismatch else "issued", consumed=True,
                                version=version, evidence=usage, training=sources, changed=key in table["initial"])
                if key in table["initial"]:
                    stale = not set(sources).issubset(report["events"]) or p["version"] != stamp
                    self.sample("dimension_stale", qid, stale, "current_sources", consumed=True, version=version,
                                evidence=usage)
                    before = {self.groups.get(ref) for ref in sources}
                    current = self.row["group"]
                    independent = current is not None and None not in before and current not in before
                    self.sample("dimension_separates", [domain, key], hit if independent else None,
                                "new_group" if independent else "unverified_group", consumed=True, version=version,
                                evidence=usage, training=sources, changed=True)
        require(not paid, "issued role lacks a verified input, program or inverse")

    def finish(self, summary):
        require(summary["actions"] == len(self.steps), "lost reading event")
        tasks, counts, sources = {}, Counter(), ReadingSources()
        for task, names in MEASURES.items():
            events, group = [], Counter()
            for row in self.steps:
                readings = row["readings"][task]
                if not readings:
                    continue
                body = {k: v for k, v in row.items() if k not in ("readings", "difference")}
                events.append(dict(body, readings=readings))
                for result in readings:
                    name = result["metric"]
                    require(name in names, "foreign reading metric")
                    group["rd_"+task+"_opportunities"] += int(result["required"])
                    group["rd_"+task+"_consumed"] += int(result["consumed"])
                    if result["result"] is None:
                        group["rd_"+task+"_unknown"] += 1
                    else:
                        group["rd_"+name+"_hits"] += int(result["result"])
                        group["rd_"+name+"_trials"] += 1
            problems = []
            for key, item in self.problems.items():
                if item["task"] == task:
                    problems.append(dict(item, problem=key, windows=self.histories[key].read(),
                                         age=len(self.steps)-item["step"]))
            bad = next((dict(event=e["event"], step=e["step"], **r) for e in events for r in e["readings"]
                        if r["result"] is not None and r["result"] == (r["metric"] in NEGATIVE)), None)
            if task in ("12", "17"):
                for event in events:
                    event["readings_digest"] = identity(event["readings"])
                    event["readings"] = [sources.pack(r) for r in event["readings"]]
            tasks[task] = dict(counts=dict(group), rates=metrics(group, TASK_RATES[task]), events=events,
                               problems=problems, first_error=bad,
                               revisions=[x for x in self.revisions if x["task"] == task],
                               pending=self.windows.pending(task), last_checked=len(self.steps))
            counts.update(group)
        result = dict(version=1, game=summary["game"], actions=len(self.steps), last_prefix=summary["last_prefix"],
                      tasks=tasks, counts=dict(counts), rates=metrics(counts), role_evidence=self.protocol,
                      differences=[dict(event=r["event"], step=r["step"], **r["difference"])
                                   for r in self.steps if r.get("difference")],
                      sources=sources.pool, control_gain=None)
        result["digest"] = identity(result)
        return json.loads(json.dumps(result, allow_nan=False))


def reading_batch(rows):
    counts = Counter()
    for row in rows:
        report = row["health"]["reading_effects"]
        require(report["game"] == row["game"] and report["last_prefix"] == row["receipts"]["last_prefix"]
                and report["actions"] == row["health"]["actions"] and report["version"] == 1
                and report["control_gain"] is None and report["tasks"].keys() == MEASURES.keys(),
                "foreign reading review or unsupported control")
        require(report.get("digest") == identity({k: v for k, v in report.items() if k != "digest"}),
                "changed reading review")
        merged, used, headers = Counter(), ReadingSources(), {}
        for task in MEASURES:
            item = report["tasks"][task]
            recovered = Counter()
            seen, last, first_error = set(), 0, None
            require(item["last_checked"] == report["actions"], "incomplete reading task")
            for event in item["events"]:
                require(event["event"] not in seen and last < event["step"] <= report["actions"],
                        "duplicate reading event")
                seen.add(event["event"])
                last = event["step"]
                header = {k: v for k, v in event.items() if k not in ("readings", "readings_digest")}
                require(headers.setdefault(last, header) == header, "different reading receipt")
                expanded = list(iter_readings(report, event))
                if task in ("12", "17") and "sources" in report:
                    require(identity(expanded) == event["readings_digest"], "changed expanded evidence")
                for raw, r in zip(event["readings"], expanded, strict=True):
                    if task in ("12", "17") and "sources" in report:
                        require(used.pack(r) == raw, "changed reading source order or binding")
                    else:
                        require(raw == r, "unexpected reading reference")
                    name = r["metric"]
                    require(name in MEASURES[task] and type(r["required"]) is type(r["consumed"]) is bool
                            and (r["result"] is None or type(r["result"]) is bool), "changed reading condition")
                    if first_error is None and r["result"] is not None and r["result"] == (name in NEGATIVE):
                        first_error = dict(event=event["event"], step=last, **r)
                    recovered["rd_"+task+"_opportunities"] += int(r["required"])
                    recovered["rd_"+task+"_consumed"] += int(r["consumed"])
                    if r["result"] is None:
                        recovered["rd_"+task+"_unknown"] += 1
                    else:
                        recovered["rd_"+name+"_trials"] += 1
                        recovered["rd_"+name+"_hits"] += int(r["result"])
            require(identity(first_error) == identity(item["first_error"]), "changed first reading error")
            require(dict(recovered) == item["counts"] and metrics(recovered, TASK_RATES[task]) == item["rates"],
                    "changed reading denominators")
            merged.update(recovered)
        require(dict(merged) == report["counts"] and metrics(merged) == report["rates"], "unmatched reading totals")
        if "sources" in report:
            require(identity(used.pool) == identity(report["sources"]), "unused or duplicated reading evidence")
        counts.update(merged)
    return dict(counts=dict(counts), rates=metrics(counts), control_gain=None)
