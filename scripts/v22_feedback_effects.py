"""Reconcile pending questions, window instructions and later physical consumers.

Inputs are one independently audited launch and its immutable public originals.
A completed attempt, an observed answer and a repaired original are distinct.
"""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_effect_alternatives import (
    confirmation_groups, outside_confirmation_sources, record_confirmation_group,
)
from scripts.v14_public_diagnosis_audit import (
    ConstructionSources, check_history_sources, checked_computation_consumptions,
    checked_construction_attempts, checked_history_admissions, checked_request_routing,
    checked_window_history_consumer, checked_window_history_wait, history_review_event, history_review_receipt,
)
from scripts.v14_public_prefix import (
    checked_payment_index, checked_payment_seal, confirmed_public_response, continuous_history, ordered_event_paths,
    expand_effect_question_lists, public_blob, read_public_file,
)
from scripts.v14_public_windows import history_contract
from scripts.v21_dispatch_contract import raw_measurement
from scripts.v21_dispatch_inventory import checked_inventory
from scripts.v21_process_audit import pixels
from scripts.v21_projection import ProjectionAudit, public_state
from scripts.v22_effect_metrics import FEEDBACK as TASK_RATES
from scripts.v22_health import History, identity, rate, require
from scripts.v22_window_effects import command, first_publication_use, publication_key, routes
from tddesc_tools.window_observer import window_identity
from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking
from tests.bench.v14_computation_process import history_question_verifier


VERSION = 1


def _stamp(row, step):
    return dict(step=step, event=row["event"], before=row["before"], command=row["command"],
                action=command(row["action"]), segment=row["sequence"] - step)


def _scope(prior):
    frame = prior["frame"][-1]
    return [prior["game_id"], prior["levels_completed"], [len(frame), len(frame[0])]]


def _rates(task, counts):
    result = {}
    for name, (n, d) in TASK_RATES[task].items():
        require(0 <= counts[n] <= counts[d], f"invalid feedback population {task}/{name}")
        result[name] = rate(counts[n], counts[d])
    return result


def _task(task, counts, events):
    """Alias rows share one step signal. Separate scopes never repair one another."""
    first, groups = None, defaultdict(dict)
    events.sort(key=lambda r: (r["step"], r["kind"], r.get("problem", ""), r.get("attempt") or ""))
    for r in events:
        hit = r.get("hit")
        if hit is None:
            continue
        if not hit and first is None:
            first = r
        scope = (r["segment"], r["action"][0], r["kind"], r["scope"])
        steps = groups[scope]
        steps[r["step"]] = steps.get(r["step"], True) and hit
    history = []
    for (segment, action, kind, scope), steps in sorted(groups.items()):
        trend = History(5)
        for step, ok in steps.items():
            trend.update(step, ok)
        history.append(dict(segment=segment, action=action, kind=kind, scope=scope, **trend.read()))
    return dict(events=events, rates=_rates(task, counts), first_failure=first, history=history)


def _dispatch_inventory(public, session, decision, event, prior):
    """A legal action can serve either mode. Bind the probe to its pre-action registration."""
    raw = read_public_file(public, Path("predictions") / (event["command_ref"] + ".json"))[0]
    require(sha256(raw).hexdigest() == event["dispatch"]["prediction_sha256"], "changed feedback prediction")
    isolated = raw_measurement(session, decision, json.loads(raw)) and "isolated_probe" in decision
    return checked_inventory(decision, event, prior, isolated=isolated)


class _Originals:
    """Read a single chain in issue order, including intervening public RESETs."""
    def __init__(self, public):
        self.public = public
        self.session = json.loads(read_public_file(public, "learning/session.json")[0])
        self.groups = confirmation_groups(self.session)
        self.receipt = lru_cache(maxsize=8)(self._receipt)
        self.history = history_question_verifier(public, self.receipt)
        self.previous = None
        self.commands = set()

    def _receipt(self, ref):
        e = history_review_event(self.public, ref)
        cmd = json.loads(read_public_file(self.public, Path("commands") / (e["command_ref"] + ".json"))[0])
        return e, confirmed_public_response(self.public, e, cmd)

    def read(self, r, step):
        e, response = self.receipt(r["event"])
        before, prior = self.receipt(r["before"])
        require(e["before_ref"] == r["before"] and e["command_ref"] == r["command"]
                and e["action"] == r["action"] and e["action"]["id"] in range(1, 8)
                and e["sequence"] == r["sequence"] == before["sequence"] + 1
                and e["response_blob"] == r["response"] and r["command"] not in self.commands,
                f"detached feedback receipt at {r['event']}")
        while before["event_id"] != self.previous:
            require(before["action"] == {"id": 0}, "feedback skipped a physical command")
            if before["before_ref"] is None:
                require(self.previous is None, "foreign attempt in feedback")
                break
            predecessor, _ = self.receipt(before["before_ref"])
            require(predecessor["sequence"] + 1 == before["sequence"], "missing feedback predecessor")
            before = predecessor
        self.previous = r["event"]
        self.commands.add(r["command"])
        name = r["command"] + ".json"
        raw = read_public_file(self.public, Path("decisions") / name)[0]
        data = read_public_file(self.public, Path("checks") / name)[0]
        decision, check = json.loads(raw), json.loads(data)
        signed = sha256(raw).hexdigest()
        require(signed == e["dispatch"]["decision_sha256"] and sha256(data).hexdigest() == r["check"]
                and r["event"] == check["event_ref"] and r["action"] == decision["action"] == check["action"]
                and r["before"] == decision["before_ref"] and r["command"] == decision["command_id"]
                and r.get("history_wait") == check.get("window_history_wait")
                and r.get("construction_feedback") == check.get("window_construction_feedback")
                and r.get("construction_uses", []) == (check.get("public_relation_feedback") or {}).get("construction_uses", [])
                and r.get("scoped_settlement") == check.get("scoped_settlement"),
                f"feedback changed original decision or check at {r['event']}")
        checked_payment_seal(self.public, self.session, decision, e, signed, r["check"])
        record_confirmation_group(self.groups, e, decision, check, self.receipt)
        if self.session.get("dispatch_inventory_version") == 1:
            _dispatch_inventory(self.public, self.session, decision, e, prior)
        # A large query vector is stored by digest in the signed decision but
        # paid in order in the receipt. Expand only these vectors after verifying
        # the original decision bytes, never the entire declaration portfolio.
        if "effect_question_storage" in decision:
            decision = expand_effect_question_lists(self.public, decision)
        return _stamp(r, step), e, prior, response, decision, check


def _history_payment(originals, event, decision, check, contracts, answers):
    selected = (decision.get("history_prediction") or {}).get("prospective_dispatch")
    if not selected:
        return None
    key = selected["question"]
    require(key in answers, "prospective history lost its service")
    verified = originals.history(contracts[key], decision, check, event)
    require(verified == (answers[key]["status"], answers[key]["reason"]),
            "history service differs from the original prospective test")
    return history_contract(decision, check, {key: verified})


def _audience(stamp, decision, check):
    paid = check["question_settlement"]
    arb = decision["task_arbitration"]
    answers = {r["question"]: r for r in paid["questions"]}
    frozen = {r["question"]: r for r in decision["question_contracts"]}
    require(decision["pending_before"] == paid["before"] and paid["event"] == stamp["event"]
            and len(answers) == len(paid["questions"]) == len(frozen) == len(decision["question_contracts"])
            and answers.keys() == frozen.keys() == set(arb["served"]) and len(arb["served"]) == len(answers)
            and len(set(paid["before"])) == len(paid["before"]) and len(set(paid["after"])) == len(paid["after"]),
            "feedback dropped or repeated an original service")
    for key, answer in answers.items():
        ticket = frozen[key]
        require(answer["attempted"] is True and answer["event"] == stamp["event"]
                and answer["before_ref"] == stamp["before"] and answer["action"] == decision["action"]
                and all(ticket[k] == answer[k] for k in ("source", "action", "before_ref", "queries"))
                and answer["status"] in {"pending", "resolved"}, "feedback switched the original reader")
    return frozen, answers


def _top(arb):
    """Independently replay the agenda, including ties after all legal priorities."""
    ranked = set(arb.get("ranking_ready", arb["ready"]))
    offers = [p for p in arb["candidates"] if p["ready"]]
    _, _, votes = frozen_offer_ranking(offers, ranked, arb["service_index"], priority=frozen_history_priority(arb),
                                      compatible=arb.get("service_vote_version") == 1, arbitration=arb, check_report=True)
    keys = sorted(votes)
    return {keys[i-1] for i in arb["native_agenda"]["ties"]}


class _Pending:
    def __init__(self, counts, events, problems):
        self.count, self.attention = counts["30"], counts["67"]
        self.events, self.rounds, self.problems = events["30"], events["67"], problems
        self.open = {}
        self.after = set()
        self.segment = None

    def step(self, stamp, prior, decision, check, answers, history):
        arb = decision["task_arbitration"]
        paid = check["question_settlement"]
        require(set(paid["before"]) == self.after, "pending work lost between public receipts")
        if self.segment != stamp["segment"]:
            for problem in self.open.values():
                problem["state"] = "reset"
            self.open.clear()
            self.segment = stamp["segment"]
        self.after = set(paid["after"])
        recovered = {x["question"] for x in paid.get("recovered", ())}
        retired = {x["question"] for x in arb.get("retired_controls", ())}
        remaining = set(paid["before"]) - retired - recovered
        for key, answer in answers.items():
            if answer["status"] == "pending":
                remaining.add(key)
            else:
                remaining.discard(key)
        require(self.after == remaining, "unaccounted pending work in feedback")
        offers = defaultdict(list)
        if self.open:
            for item in arb["candidates"]:
                if item["question"] in self.open and item["ready"] and item["action"]["id"] in prior["available_actions"]:
                    offers[item["question"]].append(item)
        eligible = set(arb.get("ranking_ready", arb["ready"]))
        domain = _scope(prior)
        comparable = set()
        for key, problem in list(self.open.items()):
            if key in recovered | retired:
                problem["state"] = "recovered" if key in recovered else "retired"
                del self.open[key]
                continue
            same = problem["domain"] == domain
            possible = bool(same and key in offers)
            served = key in answers
            ranked = possible and key in eligible
            if possible and not problem["ready"]:
                self.count["wake_due"] += 1
                problem["awakened"] = False
            problem["ready"] = possible
            if possible and (ranked or served) and not problem["awakened"]:
                self.count["awakened"] += 1
                problem["awakened"] = True
            if ranked:
                comparable.add(key)
            if not served:
                reason = ("different_domain" if not same else "condition_unmet" if not possible else
                          "priority_suppressed" if not ranked else "not_selected")
                self.count[reason] += 1
                if possible:
                    self.count["waiting_opportunities"] += 1
                    problem["waiting_opportunities"] += 1
                if possible or reason != problem.get("reason"):
                    self.events.append(dict(stamp, kind="waiting", problem=problem["id"], reason=reason,
                                            opportunity=possible, ranked=ranked))
                problem["reason"] = reason
                continue
            answer = answers[key]
            require(possible and answer["source"] == problem["source"] and
                    any(o["source"] == answer["source"] and o["action"] == answer["action"] for o in offers[key]),
                    "pending question crossed its domain or source")
            ended = answer["status"] == "resolved"
            self.count.update(reissued=1, service_ended=int(ended))
            problem["attempts"].append(stamp["event"])
            hit, reason = None, answer["reason"]
            if ticket := problem.get("ticket"):
                require(history and history["ticket"] == ticket and history["question"] == key
                        and history["confirmed"] == problem["attempts"]
                        and history["expected_steps"] == problem["expected_steps"],
                        "history retry changed original ticket, coverage or prefix")
                reason = history["status"]
                if reason in {"matched", "mismatched"}:
                    require(ended, "completed history test retained a pending service")
                    hit = reason == "matched"
            elif answer["status"] == "pending":
                reason = "still_pending"
            # Only a separately checked answer to the original question can close it.
            problem["state"] = "closed" if hit else "unresolved"
            problem["reason"] = reason
            self.count["closed" if hit else "failed" if hit is False else "unresolved_replies"] += 1
            self.count["unresolved_after_service"] += int(ended and not hit)
            if hit is False:
                problem.setdefault("first_failure", stamp["event"])
            self.events.append(dict(stamp, kind="reissue", problem=problem["id"], scope=problem["scope"],
                                    attempt=stamp["command"], opportunity=True, consumed=True, hit=hit, reason=reason,
                                    settlement=answer["status"], settlement_reason=answer["reason"]))
            if key not in self.after:
                del self.open[key]
        if comparable and "native_agenda" in arb:
            top = _top(arb)
            candidates = {key for key in comparable if any(tuple(command(o["action"])) in top for o in offers[key])}
            if candidates:
                served = candidates & answers.keys() if tuple(stamp["action"]) in top else set()
                self.attention.update(eligible_rounds=1, top_served=int(bool(served)), due_missed=int(not served))
                self.rounds.append(dict(stamp, kind="pending_service", scope=identity(domain),
                                        top=sorted(candidates), served=sorted(served), hit=bool(served)))
            else:
                self.attention["other_priority"] += 1
        for key in sorted(self.after & answers.keys() - self.open.keys()):
            answer = answers[key]
            problem = dict(id=identity(["pending", stamp["event"], key]), owner="service", question=key,
                           source=answer["source"], domain=domain, scope=identity([domain, key]),
                           start=stamp["step"], origin=stamp["event"], attempts=[stamp["event"]],
                           state="pending", reason=answer["reason"], waiting_opportunities=0, ready=False)
            if history and history["question"] == key:
                problem.update(ticket=history["ticket"], expected_steps=history["expected_steps"])
            self.problems.append(problem)
            self.open[key] = problem
            self.count["opened"] += 1
            self.events.append(dict(stamp, kind="opened", problem=problem["id"], reason=answer["reason"]))


class _Projections:
    """A prior transition may inform revisits only through that target's own test."""
    def __init__(self, counts, events):
        self.audit = ProjectionAudit()
        self.counts, self.events = counts["69"], events["69"]
        self.segment = 0
        self.last = None

    def step(self, stamp, event, prior, response, decision):
        if stamp["before"] != self.last:
            self.segment += 1
        ticket = decision.get("adjacent_effect")
        arb = decision["task_arbitration"]
        frames = tuple(map(pixels, response["frame"])) if continuous_history(event, prior, response) else ()
        slot = (prior["game_id"], prior["levels_completed"], len(prior["frame"][-1][0]), pixels(prior["frame"][-1]),
                tuple(sorted(set(prior["available_actions"]))), tuple(stamp["action"]))
        if (ticket or {}).get("version", 0) >= 54:
            self.audit.verify(arb, ticket, event, prior, slot, self.segment)
            self.counts["endpoint_checks"] += len(arb["endpoint_projections"])
            if proof := arb.get("revisits"):
                self.compare(stamp, slot, prior, response, frames, proof)
        self.last = stamp["event"] if frames else None
        if frames:
            self.audit.observe(slot, prior, response, self.segment, frames, stamp["event"])

    def compare(self, stamp, slot, prior, response, frames, proof):
        edges = self.audit.edges[slot[:-1], public_state(prior)]
        rows = defaultdict(list)
        for edge in edges:
            rows[edge[0]].append(edge)
        resolved = set(map(tuple, proof["resolved"]))
        for key, group in sorted(rows.items()):
            # The endpoint can agree while ordered frames or the next legal menu disagree.
            effects = {(edge[1], edge[2]) for edge in group}
            equivalent = len(effects) == 1
            endpoint_only = len({edge[2][0] for edge in group}) == 1 and not equivalent
            segments = {edge[3] for edge in group}
            authorized = equivalent and (self.segment in segments or len(segments) > 1)
            used = key in resolved
            require(used == authorized, "revisit borrowed endpoint permission or lost target authorization")
            self.counts.update(comparable=1, equivalent=int(equivalent), endpoint_only=int(endpoint_only),
                               uses=int(used), authorized=int(used and authorized), withheld=int(not authorized),
                               unauthorized=int(used and not authorized))
            hit = None
            if authorized and key == slot[-1] and frames:
                hit = (frames, (frames[-1], public_state(response))) in effects
                self.counts.update(checked=1, delivered=int(hit))
            cohort = identity([slot[0], slot[1], slot[2], sha256(slot[3]).hexdigest(), public_state(prior), key])
            self.events.append(dict(stamp, kind="revisit", scope=cohort, target=list(key), consumed=used,
                                    reader="revisit", issued=key == slot[-1],
                                    sources=[e[4] for e in group], equivalent=equivalent, endpoint_only=endpoint_only,
                                    authorized=authorized, hit=hit))


def _construction_gate(tasks, gate, domain, selected):
    """Rebuild the six dispatch predicates without consulting the subsequent slice."""
    require(gate["version"] == 1 and len(gate["evidence"]) == len(tasks), "incomplete construction gate")
    slots, available, blocked = {}, [], {}
    for i, (request, cell) in enumerate(zip(tasks, gate["evidence"], strict=True), 1):
        key = request["id"]
        slot = (request["question"], request["catalog"], identity(request["scope"]), "continuation" in request)
        require(cell["id"] == key, "construction gate changed the priority order")
        if slot in slots:
            require(cell == dict(id=key, alias=slots[slot]), "construction alias stole a source")
            blocked[key] = "shared_queue_slot"
            continue
        if cell.get("live") is False:
            require(cell == dict(id=key, live=False) and request["source"].get("version") == 3,
                    "stale source entered the comparison")
            blocked[key] = "source_inactive"
            continue
        slots[slot] = i
        present = cell["present"]
        require(cell.get("live") is True and type(cell["current"]) is type(cell["queued"]) is bool
                and (cell["current"] or "continuation" in request and request["source"].get("version") != 3),
                "missing source or queue state")
        tests = (("inactive_retry", cell["current"]), ("different_domain", domain == request["scope"]),
                 ("missing_task", present is not None), ("stale_catalog", present and present["catalog"] == request["catalog"]),
                 ("stale_task_domain", present and present["scope"] == domain), ("not_queued", cell["queued"]))
        reason = next((name for name, ok in tests if not ok), None)
        if reason:
            blocked[key] = reason
        else:
            available.append(key)
    expected = available[0] if available else None
    require(gate["selected"] == expected == (selected and selected["id"]), "unserved first available construction")
    return available, blocked


def _maximal(available, requests, basis, groups):
    """Strictly more independent groups and superset of residual domains, within a use."""
    cohorts = defaultdict(list)
    maximal = set(available)
    for key in available:
        req = requests[key]
        facts = basis.get(key, {})
        if any(values is None or groups.get(e) is None for e, values in facts.items()):
            continue
        support = {groups[e] for e, values in facts.items() if values}
        domains = {tuple(q) for values in facts.values() for q in values}
        if support:
            cohorts[identity(req["scope"]), req["source"]["kind"]].append((len(support), key, domains))
    for candidates in cohorts.values():
        retained = []
        for count, key, domains in sorted(candidates, reverse=True):
            if any(n > count and d >= domains for n, d in retained):
                maximal.remove(key)
            else:
                retained.append((count, domains))
    return sorted(maximal)


def _difference(item, request, decision):
    """A computation selected after the receipt cannot change this command."""
    changed = item["effect"] == "command"
    moved = item["effect"] == "computation"
    candidates = False
    if changed:
        arb = decision["task_arbitration"]
        review = arb["window_history_review"]
        # The earlier replay recovered both ballots. Removing the request
        # restores the original set of prioritized prospective starts.
        starts = set(arb["history_starts"])
        voters = set(arb.get("ranking_ready", arb["ready"]))
        selected = voters - starts if review.get("deferred") else voters
        require(review["original"]["question"] in starts and review["selected"]["question"] in selected,
                "history comparison switched candidate pools")
        candidates = starts != selected
        question = review["original"]["question"] != review["selected"]["question"]
        require(review["request"] == request and review["selected"]["action"] == decision["action"],
                "history control did not issue its selected command")
    else:
        # Reordering existing jobs leaves the live action questions and candidates intact.
        question = False
    return dict(queue_changed=moved, candidate_changed=candidates, question_changed=question, command_changed=changed,
                alternative_gain=None, first_use=None)


def _construction_outcome(request, use, decision, check, groups, source, stamp):
    """Return a verdict only for a later, separately paid read of this exact issue."""
    cause = request["source"]
    original = cause.get("id")
    revision = cause.get("revision")
    training = use.get("training", ())
    linked = set(use.get("applications", ()))
    if not use["independent"] or not training or not linked:
        return None
    if not outside_confirmation_sources(groups, stamp["event"], source | {r["event"] for r in training}):
        return None
    if stamp["before"] in source or any(r["before"] == stamp["before"] or r["group"] != groups.get(r["event"])
                                       or r["cutoff"] >= use["cutoff"] for r in training):
        return None
    if revision is None and (not original or use["problem"] != original):
        return None
    edges = [e for e in decision["scoped_uses"]["constructed"] if e["id"] in linked
             and all(e[k] == use[k] for k in ("question", "proof", "definition", "query"))]
    matches = []
    for edge in edges:
        if revision and any(revision[k] != edge[k] for k in ("scope", "purpose", "reader", "question")):
            continue
        if not revision and edge["purpose"] != use["purpose"]:
            continue
        fact_id = "scoped-fact/" + identity([stamp["event"], edge["id"]])
        facts = [r for r in check["scoped_settlement"]["facts"] if r["id"] == fact_id]
        require(len(facts) == 1 and facts[0]["event"] == stamp["event"]
                and facts[0]["group"] == groups.get(stamp["event"]) == use["group"]
                and all(facts[0][k] == edge[k] for k in ("scope", "purpose", "reader", "question", "proof")),
                "construction reuse lost its scoped payment")
        fact = facts[0]
        if fact["eligible"] and fact["outcome"] in ("supported", "refuted"):
            matches.append(fact)
    if not matches or use["status"] not in ("supported", "refuted"):
        return None
    return (all(f["outcome"] == use["status"] == "supported" for f in matches), matches)


class _Windows:
    def __init__(self, originals, controls, counts, events, problems, require_gate):
        self.originals, self.require_gate = originals, require_gate
        self.counts, self.events, self.problems = counts, events, problems
        self.carry = originals.session.get("window_carry_version", 0)
        self.changes = {x["request"]: x for x in controls["changes"]}
        self.active, self.traces, self.retired = {}, {}, set()
        self.basis, self.waiting = {} if self.carry else None, {}
        self.sources = ConstructionSources()
        self.requests, self.issues, self.attempts, self.published = {}, {}, {}, {}
        self.admissions = {}
        self.confirmed = set()

    def submit(self, request, stamp):
        key, owner = request["id"], request["owner"]
        if key in self.requests:
            require(self.requests[key] == request and key not in self.retired, "retired request was resubmitted")
            return
        retry = request.get("continuation")
        if retry:
            problem = self.issues[retry["parent"]]
            require(problem["attempts"][0]["id"] == retry["root"], "retry switched its original problem")
            self.counts["30"]["window_reopened"] += 1
        else:
            problem = dict(id=key, owner=owner, start=stamp["step"], origin=stamp["event"],
                           question=request.get("question"), attempts=[], state="pending", waiting_opportunities=0)
            self.problems.append(problem)
        self.requests[key] = request
        self.issues[key] = problem
        attempt = dict(id=key, submitted_at=stamp["step"], segment=stamp["segment"], first_opportunity=None,
                       disposition=None, reply=None, resolved=None, revision=None, independent_reuses=[])
        if retry:
            attempt.update(parent=retry["parent"], trigger=retry["trigger"], reason=retry["reason"])
        self.attempts[key] = attempt
        problem["attempts"].append(attempt)
        problem["state"] = "pending"
        self.events["77"].append(dict(stamp, kind="submitted", problem=problem["id"], attempt=key, owner=owner))

    def dispose(self, stamp, key, status, *, window=False):
        attempt = self.attempts[key]
        attempt.setdefault("first_disposition", dict(step=stamp["step"], event=stamp["event"],
                                                     status=status, window=window))
        attempt["disposition"] = status

    def eligible(self, stamp, key, disposition=None):
        attempt = self.attempts[key]
        if attempt["first_opportunity"] is None:
            attempt["first_opportunity"] = stamp["step"]
            self.events["77"].append(dict(stamp, kind="first_opportunity", problem=self.issues[key]["id"],
                                          attempt=key, disposition=disposition))
        if disposition:
            self.dispose(stamp, key, disposition)
        if disposition == "deferred_by_priority":
            self.issues[key]["waiting_opportunities"] += 1

    def scheduling(self, stamp, prior, decision, check):
        arb = decision["task_arbitration"]
        gate = decision.get("window_construction_gate")
        selected = decision.get("window_construction_request")
        tasks = [r for r in self.active.values() if r["owner"] == "construction"
                 and r["source"].get("segment", stamp["segment"]) == stamp["segment"]]
        if gate is not None:
            require(tasks, "construction gate without an outstanding request")
            available, blocked = _construction_gate(tasks, gate, _scope(prior), selected)
            top = _maximal(available, self.active, self.basis or {}, self.originals.groups)
            for key in available:
                self.eligible(stamp, key, "selected" if selected and selected["id"] == key else "deferred_by_priority")
            for key, reason in blocked.items():
                self.issues[key]["reason"] = reason
            self.counts["67"].update(blocked=len(blocked), available=len(available))
            self.events["67"].append(dict(stamp, kind="construction", scope=identity(_scope(prior)), top=top,
                                          available=available, blocked=blocked, selected=gate["selected"]))
        elif tasks and stamp["action"][0] != 7:
            require(not self.require_gate, "missing pre-dispatch construction comparison")
            self.counts["67"]["missing_gate"] += 1
        if selected:
            require(selected in tasks and selected["scope"] == _scope(prior), "construction crossed a public boundary")
            if self.carry == 3:
                self.sources.verify(selected)
        waiting = arb.get("window_history_wait")
        review = arb.get("window_history_review")
        require(waiting == check.get("window_history_wait"), "history wait differs from dispatch")
        historical = [r for r in self.active.values() if r["owner"] == "history"]
        if historical and stamp["action"][0] != 7:
            before, _ = self.originals.receipt(stamp["before"])
            context, receipt, _ = history_review_receipt(self.originals.public, before)
            candidate = next((r for r in historical if (r["context"], r["receipt"]) == (context, receipt)), None)
            addressed = waiting or (review and review["request"])
            require((candidate and candidate["id"]) == (addressed and addressed["id"]),
                    "matching history request lost its first disposition")
            if candidate:
                frozen_history_priority(arb)
                action = dict(event=stamp["event"], step=stamp["step"], audit=dict(
                    window_history_review=review, window_history_wait=waiting,
                    window_history_feedback=check.get("window_history_feedback"),
                    arbitration=dict(choice=arb["choice"], ranking_verified=True)))
                checked_window_history_consumer(self.originals.public, action, self.active)
                checked_window_history_wait(self.originals.public, action, self.active)
                if waiting:
                    key = waiting["id"]
                    self.dispose(stamp, key, waiting["reason"])
                    self.counts["67"]["history_blocked"] += 1
                    self.events["77"].append(dict(stamp, kind="waiting", problem=self.issues[key]["id"],
                                                  attempt=key, reason=waiting["reason"], opportunity=False))
        for owner, asked in (("construction", selected), ("history", review and review["request"])):
            receipt = check.get(f"window_{owner}_feedback")
            require((asked is None) == (receipt is None), "unsettled feedback request")
            if not asked:
                continue
            key = asked["id"]
            require(self.active.pop(key, None) == asked and key not in self.confirmed, "repeated feedback attempt")
            item = self.changes.get(key)
            require(item and item["event"] == stamp["event"] and item["status"] == receipt["status"]
                    and item["owner"] == owner, "feedback lost its original comparison")
            self.confirmed.add(key)
            self.consume(stamp, asked, item, decision)
        if gate is not None and available:
            status = check["window_construction_feedback"]["status"]
            served = gate["selected"] in top and status in _SLICES
            lost = status not in _SLICES
            self.events["67"][-1].update(hit=served, blocked_after_dispatch=lost, status=status)
            self.counts["67"].update(eligible_rounds=1, top_served=int(served), due_missed=int(not served),
                                    blocked_after_dispatch=int(lost), waiting_opportunities=len(available)-int(not lost))

    def consume(self, stamp, request, item, decision):
        key = request["id"]
        problem, attempt = self.issues[key], self.attempts[key]
        self.eligible(stamp, key, item["status"])
        effect = _difference(item, request, decision)
        record = dict(stamp, kind="control", problem=problem["id"], attempt=key, consumed=True,
                      owner=request["owner"], outcome=item["status"], original=item["original"],
                      selected=item["selected"], proof=item["proof"], **effect)
        self.events["68"].append(record)
        count = self.counts["68"]
        count.update(consumed=1, candidate_compared=1, question_compared=1)
        for flag in ("queue_changed", "candidate_changed", "question_changed", "command_changed"):
            count[flag] += int(effect[flag])
        problem["state"] = "awaiting_result"
        if effect["command_changed"]:
            count["awaiting_intervention"] += 1
            record["actual"] = item["outcome"]
            if stamp["before"] not in item["sources"] and outside_confirmation_sources(
                    self.originals.groups, stamp["event"], item["sources"]):
                attempt["reply"] = stamp["event"]
            return
        publication = item.get("publication")
        if not publication or publication["status"] != "first_publication":
            problem["reason"] = item["status"] if not publication else publication["status"]
            return
        problem.pop("reason", None)
        count["first_publications"] += 1
        attempt["revision"] = dict(definition=publication["definition"], proof=publication["proof"],
                                   event=stamp["event"], parent=request["source"].get("revision"))
        record["first_use"] = (publication.get("first_use") or {}).get("event")
        self.published[publication_key(publication)] = (request, item, stamp, record)

    def read(self, stamp, prior, decision, check, row):
        uses = (check.get("public_relation_feedback") or {}).get("construction_uses", ())
        by_attempt = defaultdict(list)
        settlement = check.get("scoped_settlement") or {}
        cut = settlement.get("withdraw") or ()
        cuts = {cut} if isinstance(cut, str) else set(cut)
        for fact in sorted(cuts):
            for key in self.admissions.pop(fact, ()):
                attempt = self.attempts[key]
                if "withdrawn_at" in attempt:
                    continue
                attempt["withdrawn_at"] = stamp["event"]
                attempt["resolved"] = None
                if not problem_superseded(self.issues[key], key):
                    self.issues[key]["state"] = "withdrawn"
                self.counts["77"]["withdrawn"] += 1
        for use in uses:
            event = self.published.get(publication_key(use))
            if not event:
                continue
            request, item, origin, record = event
            if origin["step"] >= stamp["step"] or stamp["segment"] != origin["segment"] or _scope(prior) != request["scope"]:
                continue
            key = request["id"]
            attempt = self.attempts[key]
            if "withdrawn_at" in attempt or attempt["resolved"] is False or problem_superseded(self.issues[key], key):
                self.counts["77"]["inactive_version"] += 1
                continue
            if key not in by_attempt and attempt.get("first_use"):
                first_publication_use(self.originals.public, row, use, item["publication"])
            if not attempt.get("first_use"):
                require(record["first_use"] == stamp["event"], "construction skipped its first signed use")
                attempt["first_use"] = stamp["event"]
                self.counts["68"]["publication_used"] += 1
            status = _construction_outcome(request, use, decision, check, self.originals.groups,
                                           set(item["sources"]) | {origin["event"]}, stamp)
            by_attempt[key].append(status)
        for key, results in by_attempt.items():
            if any(x is None for x in results):
                self.counts["77"]["unverified_uses"] += 1
                continue
            hit = all(result[0] for result in results)
            facts = [fact for result in results for fact in result[1]]
            if any(f["id"] in cuts for f in facts):
                self.counts["77"]["withdrawn_uses"] += 1
                continue
            problem, attempt = self.issues[key], self.attempts[key]
            attempt["reply"] = attempt["reply"] or stamp["event"]
            admission = attempt.get("admission")
            scopes = sorted({identity([f["scope"], f["purpose"], f["reader"]]) for f in facts})
            if hit and admission is None:
                attempt["admission"] = dict(event=stamp["event"], before=stamp["before"], scopes=scopes,
                                             group=facts[0]["group"], facts=sorted(f["id"] for f in facts))
                for fact in attempt["admission"]["facts"]:
                    self.admissions.setdefault(fact, set()).add(key)
                problem["state"] = "awaiting_independent_reuse"
                self.counts["77"]["admitted"] += 1
                continue
            if admission and (admission["group"] == facts[0]["group"] or scopes != admission["scopes"]
                              or stamp["before"] in (admission["event"], admission["before"])):
                self.counts["77"]["dependent_or_other_scope"] += 1
                continue
            attempt["resolved"] = hit
            if admission:
                attempt["independent_reuses"].append(dict(event=stamp["event"], hit=hit))
            if not hit:
                problem.setdefault("first_failure", stamp["event"])
            problem["state"] = "resolved" if hit else "unresolved"
            result = dict(stamp, kind="independent_reuse" if admission else "validation", scope=problem["id"],
                          attempt=key, problem=problem["id"], hit=hit)
            self.events["77"].append(result)
            self.events["68"].append(dict(result))

    def close(self, body, stamp):
        due = {r["id"]: r for r in body["previous_consumptions"]}
        require(len(due) == len(body["previous_consumptions"]), "duplicate window payment")
        require(due.keys() <= self.requests.keys() - self.retired, "unknown or retired window payment")
        original = {**self.active, **{k: self.requests[k] for k in due}}
        checked_computation_consumptions(body, self.active)
        self.retired.update(due)
        inherited = {}
        if self.carry >= 2:
            self.waiting, inherited = checked_construction_attempts(
                body, original, due, self.retired, self.waiting, self.basis, verify_sources=self.carry == 3)
        self.basis = checked_request_routing(body, self.originals.groups, previous=self.basis, inherited=inherited)
        for r in body["proposals"]:
            if r["owner"] == "history":
                check_history_sources(self.originals.public, r, body)
            elif r["owner"] == "construction" and self.carry == 3:
                self.sources.verify(r)
        checked_history_admissions(body, self.active, self.retired, self.traces)
        for key, r in due.items():
            if r["owner"] in {"computation", "preservation"}:
                self.active.pop(key, None)
                self.dispose(stamp, key, r["status"], window=True)
                self.issues[key]["state"] = "disposed"
        for r in body.get("construction_superseded", ()):
            key = r["prior"]
            self.active.pop(key, None)
            self.retired.add(key)
            self.issues[key]["state"] = "retired"
            if not self.attempts[key]["disposition"]:
                self.dispose(stamp, key, "retired", window=True)
        for r in body.get("preservation_retirements", ()):
            key = r["id"]
            if key in self.active:
                require(self.active.pop(key)["owner"] == "preservation", "retirement crossed request owners")
                self.retired.add(key)
                self.issues[key]["state"] = "retired"
                self.dispose(stamp, key, "retired", window=True)
        require(self.active.keys() <= {r["id"] for r in body["pending_requests"]}, "lost pending window request")
        self.active = {r["id"]: r for r in body["pending_requests"]}
        require(len(self.active) == len(body["pending_requests"]), "duplicate window request")
        for r in self.active.values():
            self.submit(r, stamp)

    def finish(self):
        require(self.confirmed == self.changes.keys(), "unbound window feedback")
        count = self.counts["77"]
        for key, a in self.attempts.items():
            offered = a["first_opportunity"] is not None
            handled = a["disposition"] is not None
            independent = a["reply"] is not None
            count.update(submitted=1, handled=int(handled), with_opportunity=int(offered),
                         independent=int(independent), resolved=int(a["resolved"] is True),
                         truncated=int(not offered and not handled), awaiting_answer=int(offered and not independent),
                         unresolved=int(independent and a["resolved"] is not True))
            if not offered and not handled and not problem_superseded(self.issues[key], key):
                self.issues[key]["state"] = "truncated"


_SLICES = {"ordinary_slice_already_due", "construction_slice_reordered"}


def problem_superseded(problem, key):
    return problem["state"] == "retired" or problem["attempts"][-1]["id"] != key


def _workers(delivery, endings, counts, events):
    """Rechecking an earlier receipt need not add independent data about the issue."""
    triggered = {r["manifest"]: r for r in delivery["triggered"]}
    require(len(triggered) == len(delivery["triggered"]), "duplicate physical recheck")
    seen = set()
    for row in delivery["followups"]:
        if row["status"] == "window_superseded" or row["selected"] is None:
            continue
        manifest = row["manifest"]
        require(manifest not in seen and row["window"] in endings, "repeated or foreign worker recheck")
        seen.add(manifest)
        actual = triggered.pop(manifest, None)
        require((actual is not None) == (row["status"] == "rechecked"), "missing worker consumer")
        if actual:
            require(actual["obligation"] == row["selected"] and actual["attempt"] == row["attempt"]
                    and actual["disposition"] == row["disposition"]
                    and actual["moved_forward"] is (row["reason"] == "advanced"), "unbound physical recheck")
        counts.update(worker_submitted=1, worker_replies=int(bool(actual)),
                      worker_duplicates=int(row.get("disposition") == "duplicate"))
        events.append(dict(endings[row["window"]], kind="worker", manifest=manifest, target=row["selected"],
                           status=row["status"], worker_attempt=row["attempt"], disposition=row.get("disposition")))
    require(not triggered, "missing recheck recommendation")


def feedback_effects(public, windows, *, ordinary=None, controls=None, delivery=None, require_gate=False):
    """Replay a complete, checked launch. Only immutable receipt material enters the replay."""
    public = Path(public)
    if ordinary is None:
        ordinary = sum(json.loads(read_public_file(public, path.relative_to(public))[0])["action"]["id"] != 0
                       for path in ordered_event_paths(public))
    expected = [(i, min(i+4, ordinary)) for i in range(1, ordinary+1, 5)]
    require(type(ordinary) is int and ordinary >= 0 and [(w["start"], w["end"]) for w in windows] == expected
            and all(w["tail"] is (w["end"]-w["start"] < 4) for w in windows),
            "missing or repeated five-step window or terminal tail")
    verified = routes(public, windows)
    require(controls is None or controls == verified, "feedback controls changed after verification")
    counts = {task: Counter({k: 0 for pair in rates.values() for k in pair}) for task, rates in TASK_RATES.items()}
    events, problems, endings = {task: [] for task in counts}, [], {}
    originals = _Originals(public)
    pending = _Pending(counts, events, problems)
    projections = _Projections(counts, events)
    review = _Windows(originals, verified, counts, events, problems, require_gate)
    counts["77"]["due"] = len(expected)
    game = None
    for w in windows:
        body = json.loads(public_blob(public, w["record"]))
        rows = body["interventions"]
        game = game or body["game"]
        require(body["game"] == game and body["first_event"] == rows[0]["event"]
                and body["last_event"] == rows[-1]["event"]
                and body["id"] == window_identity(game, body["first_event"], body["last_event"])
                and len(body["pending_requests"]) == w["pending_requests"], "unbound feedback window")
        for step, row in enumerate(rows, w["start"]):
            stamp, event, prior, response, decision, check = originals.read(row, step)
            require(response["game_id"] == game == prior["game_id"], "foreign feedback domain")
            frozen, answers = _audience(stamp, decision, check)
            history = _history_payment(originals, event, decision, check, frozen, answers)
            pending.step(stamp, prior, decision, check, answers, history)
            projections.step(stamp, event, prior, response, decision)
            review.scheduling(stamp, prior, decision, check)
            review.read(stamp, prior, decision, check, row)
            review.sources.observe(stamp["event"], row.get("scoped_settlement"))
        review.close(body, stamp)
        counts["77"].update(reviewed=1, tails=int(w["tail"]))
        endings[f"window/{w['start']}/{w['end']}"] = stamp
        events["77"].append(dict(stamp, kind="window", record=w["record"], start=w["start"], tail=w["tail"]))
    review.finish()
    counts["30"]["pending"] = len(pending.open)
    counts["30"]["open_originals"] = sum(p["owner"] == "service" and p["state"] in {"pending", "unresolved"}
                                          for p in problems)
    counts["30"]["without_opportunity"] = sum(
        not p.get("ready") and not p["waiting_opportunities"] and len(p["attempts"]) == 1 for p in pending.open.values())
    require(len(originals.commands) == ordinary, "feedback omitted a physical command")
    checked_payment_index(public, originals.session, originals.commands if originals.session.get("paid_check_version") else ())
    if delivery is not None:
        _workers(delivery, endings, counts["77"], events["77"])
    return dict(version=VERSION, game=game, ordinary=ordinary, counts={k: dict(c) for k, c in counts.items()},
                tasks={k: _task(k, counts[k], events[k]) for k in counts}, problems=problems)
