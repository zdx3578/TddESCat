"""Read-only reconstruction of dispatch, payment, confirmation, recovery and capture.

The live prefix, the committed cognitive ledger, and the closed batch have different
cutoffs. No result from the latter two is put back into an earlier decision.
"""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

import numpy as np

from scripts.check_v13_process import check_dispatch_seal, check_receipt_command
from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import (
    VERDICT_INPUTS, check_event_names, checked_payment_index, checked_payment_seal,
    VerifiedRevisionHeader, committed_action_verdicts, confirmed_public_response, coverage_triples,
    expand_public_decision, ordered_event_paths, public_blob, read_public_check,
    read_public_file, read_public_prediction, review_revision_headers,
)
from scripts.v18_resume_settlement import settled_counts
from scripts.v21_scoped_claims import receipt_root
from scripts.v22_authority import AuthorityAudit
from scripts.v22_case_review import review_cases
from scripts.v22_collection_io import table_digest
from scripts.v22_commitment import audit_unsent, failure_rows
from scripts.v22_effect_metrics import EVIDENCE as METRICS
from scripts.v22_health import History, identity, rate, require
from scripts.v22_operational import action
from scripts.v22_step_readings import boundary
from tests.bench.check_effect_confirmation import changed, legal
from tests.bench.v21_common_replay import edits, grade


VERSION = 1
SOURCES = {
    "02": ["learning/authority/issued", "commands", "learning/authority/closed"],
    "03": ["events", "learning/paid-checks", "effect-confirmations"],
    "05": ["decisions", "predictions", "checks", "learning/cognitive-journal"],
    "06": ["learning/authority/sessions", "learning/cognitive-journal", "decisions"],
    "75": ["supervision.json", "learning/session.json", "arc-source.json", "commands", "events"],
}


def read(root, name):
    return json.loads(read_public_file(root, name)[0])


def indexed(rows, key, name):
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), "duplicate "+name)
    return result


def rates(task, counts):
    result = {}
    for label, (hit, total) in METRICS[task].items():
        h, n = counts.get(hit, 0), counts.get(total, 0)
        require(type(h) is type(n) is int and 0 <= h <= n, "wrong population "+label)
        result[label] = rate(h, n)
    return result


def scope_for(prior):
    # Explicit revisits can bridge a RESET only under the original comparable input.
    return identity([prior[k] for k in ("game_id", "guid", "levels_completed", "state")]
                    + [sorted(prior["available_actions"]), prior["frame"][-1]])


def _headers(check):
    return [i for i, row in enumerate((check or {}).get("revisions", ())) if type(row) is VerifiedRevisionHeader]


def original_check(public, name, raw, check):
    """Require a fresh original and agreement with its independently verified projection."""
    indices = _headers(check)
    original = read_public_check(public, name, raw=raw, revision_headers=bool(indices))
    return original == check and _headers(original) == indices


class Confirmations:
    """Derive support before inspecting the reader's grouping or the final group files."""

    def __init__(self, session):
        self.expected = {}
        self.reported = confirmation_groups(session)
        self.events = {}
        self.roots = {}
        self.seen = {}
        self.duplicates = 0

    def first(self, event, signature):
        ref = event["event_id"]
        if ref in self.seen:
            require(self.seen[ref] == signature, f"03 {ref} conflicting reimport")
            self.duplicates += 1
            return False
        self.seen[ref] = signature
        return True

    def consume(self, event, decision, check, prior, data):
        ref = event["event_id"]
        before, cmd = event["before_ref"], event["action"]
        selected = decision.get("repeat_confirmation")
        controlled = (decision.get("effect_comparison") or {}).get("stage") == "one_condition"
        independent = cmd["id"] not in (0, 7) and (
            changed(prior, data) or data.get("full_reset") or controlled)
        expected, mode = None, "ungrouped"
        if selected:
            expected = selected["group"]
            root = self.roots.get(expected)
            mode = selected.get("mode", "sequential")
            require(root and expected == selected["origin"] and mode in ("sequential", "revisit")
                    and selected["action"] == root["action"] == cmd and selected["before_ref"] == before,
                    "03 foreign repeat")
            if mode == "sequential":
                require(before == root["last"], "03 nonconsecutive repeat")
                root["last"] = ref
            else:
                require(before != root["last"] and root["input"] == scope_for(prior), "03 foreign revisit")
            require(selected["ordinal"] == len(root[mode])+1, "03 wrong confirmation ordinal")
            root[mode].append(ref)
        elif independent:
            expected, mode = ref, "origin"
            self.roots[ref] = dict(last=ref, before=before, action=cmd, input=scope_for(prior),
                                   sequential=[], revisit=[])
        self.expected[ref] = expected
        self.events[ref] = dict(action=cmd)
        record_confirmation_group(self.reported, event, decision, check, lambda k: (self.events[k], None))
        require(self.reported[ref] == check["coverage"]["confirmation_group"] == expected
                and check["source_independence"]["group"] == expected, "03 changed independent support")
        if expected:
            row = check["repeat_confirmation"]
            group = self.roots[expected]
            require(row["group"] == row["origin"] == expected and row["action"] == cmd
                    and row["receipts"] == group["sequential"] and row["last_event"] == group["last"]
                    and row["confirmed_repeats"] == len(group["sequential"]), "03 stale confirmation")
        return dict(group=expected, mode=mode, new_support=int(mode == "origin"))

    def verify(self, public):
        folder = public/"effect-confirmations"
        actual = {p.stem for p in folder.glob("*.json") if p.stem != "policy"}
        require(actual == self.roots.keys(), "03 support difference "+str(sorted(actual ^ self.roots.keys())[:1]))
        for key, group in self.roots.items():
            row = read(public, "effect-confirmations/"+key+".json")
            require(row["origin"] == row["group"] == key and row["action"] == group["action"]
                    and row["before_ref"] == group["before"] and row["last_event"] == group["last"]
                    and row["receipts"] == group["sequential"]
                    and [o["event"] for o in row["observations"]] == [key, *group["sequential"]]
                    and [o["event"] for o in row["followups"] if self.expected.get(o["event"]) == key]
                    == group["revisit"], "03 altered group "+key)


def withdrawals(decision, event, public, roots=None):
    """The existing commitment audit checks complete source proofs. Rebuild failed writes here too."""
    ticket = decision.get("adjacent_effect") or {}
    proof = ticket.get("operational") or {}
    invalid, rejected = [], set()
    issued = {c["supplier"] for c in proof.get("claims", ())}
    for i, trial in enumerate(proof.get("attempts", ()), 1):
        failures = list(failure_rows(trial["claims"], trial["endpoint"], trial["blocked"]))
        require(failures and failures == trial["failures"], "02 invented or absent withdrawal")
        lost = {r["supplier"] for r in failures}
        require(not lost & (rejected | issued) and len(lost) == len(failures), "02 withdrawn supplier reused")
        rejected.update(lost)
        invalid.append(dict(attempt=i, reason="failed_writes", suppliers=sorted(lost),
                            same_command=trial["decision"]["action"] == event["action"],
                            first=failures[0]["missing"][0]))
    if public is not None:
        audit_unsent(public, decision, event, roots or {})
    for i, row in enumerate(decision.get("unsent_revisions", ()), 1):
        invalid.append(dict(attempt=i, reason=row["cause"]["reason"], decision=row["decision"],
                            same_command=row["action"] == event["action"]))
    return invalid


def port_obligations(decision, prediction, check, event):
    """Use frozen declarations as the population, including an entirely missing result table."""
    declarations = indexed(decision.get("effect_declarations", ()), "query_ref", "port declaration")
    results = indexed(check.get("effect_query_checks", ()), "query_ref", "port receipt")
    observed = check["coverage"].get("queries", ())
    if isinstance(observed, dict):
        observed = [c for _, _, c in coverage_triples(
            declarations.values(), check, event["dispatch"]["decision_sha256"])]
    readings = indexed(observed, "query_ref", "port consumption")
    require(results.keys() <= declarations.keys() and readings.keys() <= declarations.keys(),
            "05 undeclared port")
    for ref, q in sorted(declarations.items()):
        owner = q["definition_version"]
        original = prediction["predicted_values"].get("claim-"+ref)
        key = identity(dict(definition_version=owner, obligation=dict(definition=q["definition"], port=q["port"]),
                            binding=q["operand"], before_ref=event["before_ref"], action=event["action"],
                            context=q["context"], window=q["window"], phase=q["phase"]))
        require(key == ref and q["before_ref"] == event["before_ref"] and q["action"] == event["action"]
                and original and all(q[k] == original[k] for k in
                                     ("value", "holds", "channel", "definition_version", "before_ref", "phase", "window")),
                "05 changed port "+ref)
        result, readout = results.get(ref), readings.get(ref)
        item = dict(kind="port", key=ref, producer=owner, slot=q["port"], window=q["window"], phase=q["phase"])
        if not result or not readout:
            yield dict(item, state="missing", reason="result" if not result else "coverage.queries")
            continue
        require(result["event"] == event["event_id"] and all(result[k] == q[k] for k in
                (*VERDICT_INPUTS, "phase", "window")) and readout["verdict"] == result["status"]
                and readout["role"] == q["operand"] and readout["pre_action_references"] == q["reads"]
                and readout["expected"] == q["value"] and readout["asserted"] == q["holds"],
                "05 unbound port reader "+ref)
        status = result["status"]
        require(status in ("supported", "refuted", "unknown", "inapplicable")
                and (status not in ("supported", "refuted") or result["observable"] is True),
                "05 unobserved verdict "+ref)
        state = {"unknown": "incomplete", "inapplicable": "unavailable"}.get(status, "checked")
        yield dict(item, state=state, reason=result["observation_reason"], verdict=status)


def pending_delivery(previous, settlement):
    """Only a paid ordinary action can replace the pending queue, including across RESET."""
    require(len(settlement["before"]) == len(previous) and set(settlement["before"]) == previous,
            "05 pending delivery lost")
    pending = set(settlement["after"])
    require(len(pending) == len(settlement["after"]), "05 duplicated pending question")
    return pending


def question_obligations(decision, prediction, check, event):
    arb = decision["task_arbitration"]
    contracts = indexed(decision.get("question_contracts", ()), "question", "contract")
    selected = set(arb["served"])
    require(len(selected) == len(arb["served"]) and selected == contracts.keys()
            and arb["choice"]["question"] in selected, "05 missing frozen delivery")
    settlement = check.get("question_settlement") or {}
    answers = indexed(settlement.get("questions", ()), "question", "question answer")
    scoped = check.get("scoped_settlement") or {}
    consumers = indexed(scoped.get("services", ()), "reader", "scoped reader")
    services = indexed((decision.get("scoped_uses") or {}).get("services", ()), "reader", "declared reader")
    served = check["coverage"].get("served_questions", ())
    require(answers.keys() <= selected and consumers.keys() <= selected
            and len(served) == len(set(served)) and set(served) <= selected
            and (not settlement or settlement["event"] == event["event_id"]
                 and settlement["before"] == decision["pending_before"])
            and (not scoped or scoped["root"] == receipt_root(event)), "05 detached question settlement")
    for key, contract in sorted(contracts.items()):
        item = dict(kind="question", key=key, producer=contract["source"], ports=len(contract["queries"]))
        require(contract["action"] == event["action"] and contract["before_ref"] == event["before_ref"]
                and prediction["predicted_values"].get("question-"+key) == contract, "05 displaced question "+key)
        row, service, answer = answers.get(key), services.get(key), consumers.get(key)
        if not row or not service or not answer or key not in served:
            cause = ("question_settlement" if not row else "scoped_uses" if not service else
                     "scoped_settlement" if not answer else "coverage.served_questions")
            yield dict(item, state="missing", reason=cause)
            continue
        require(row["attempted"] is True and row["event"] == event["event_id"]
                and row["status"] in ("pending", "resolved") and row["reason"]
                and all(row[k] == contract[k] for k in ("source", "before_ref", "action", "queries"))
                and service["queries"] == len(contract["queries"])
                and sorted(service["roles"]) == sorted(r["purpose"] for r in answer["roles"])
                and [r["outcome"] for r in answer["roles"] if r["purpose"] == "service"] == [row["status"]],
                "05 false consumption "+key)
        # A recorded pending response is evidence of an attempt only. No successful use is inferred.
        yield dict(item, state="checked" if row["status"] == "resolved" else "not_due",
                   reason=row["reason"], verdict=row["status"])


def forecast_obligations(decision, check, event, prior, data, comparable):
    ticket = decision.get("adjacent_effect")
    if not ticket:
        require(event["action"]["id"] == 7 or decision.get("isolated_probe"), "05 undeclared forecast")
        return
    f = ticket["forecast"]
    require(ticket["before"] == event["before_ref"] and f["command"] == list(action(event["action"])),
            "02 altered frozen command")
    actual = check.get("adjacent_effect") or {}
    key = event["dispatch"]["decision_sha256"]
    promised = f["expects_empty"] or any(not x[0] for x in f["edits"])
    if promised:
        item = dict(kind="hold" if f["expects_empty"] else "forecast", producer="adjacent_effect", key=key)
        if not comparable:
            yield dict(item, state="truncated", reason="boundary")
        elif not actual or not actual.get("evidence"):
            yield dict(item, state="missing", reason="adjacent_effect")
        else:
            before, after = np.asarray(prior["frame"][-1]), np.asarray(data["frame"][-1])
            score, _ = grade(f["edits"], f["expects_empty"], before, edits(before, after))
            require(actual["evidence"]["event"] == event["event_id"]
                    and actual["evidence"]["before"] == event["before_ref"]
                    and all(actual[k] == v for k, v in score.items()), "05 changed endpoint settlement")
            yield dict(item, state="checked", verdict="supported" if score["exact"] else "refuted")
    from scripts.v22_receipts import held_targets
    holds = held_targets(ticket, np.asarray(prior["frame"][-1]))
    if holds:
        # A raw endpoint comparison cannot establish a missing production-side hold receipt.
        expected = all(data["frame"][-1][y][x] == v for x, y, v in holds) if comparable else None
        yield dict(kind="held_sites", key=key, producer="generation", members=len(holds), observed=expected,
                   state="incomplete" if comparable else "truncated", reason="no_separate_hold_receipt")
    for claim in (ticket.get("operational") or {}).get("claims", ()):
        if claim["kind"] != "operational":
            continue
        key = claim["supplier"]
        item = dict(kind="supplier", key=key, producer=claim["question"])
        results = [r for r in actual.get("operational", ()) if r["supplier"] == key]
        if not comparable:
            yield dict(item, state="truncated", reason="boundary")
        elif not results:
            yield dict(item, state="missing", reason="operational")
        else:
            result, = results
            values = [data["frame"][-1][y][x] for x, y, _, _ in claim["targets"]]
            hit = values == [r[-1] for r in claim["targets"]]
            require(result["event"] == event["event_id"] and result["question"] == claim["question"]
                    and result["observed"] == values and result["hit"] is hit, "05 false supplier verdict "+key)
            yield dict(item, state="checked", verdict="supported" if hit else "refuted")


def populations(row):
    """All denominators come from the event, original invalid tickets, or a frozen duty."""
    if not row["action"][0]:
        return {}
    duties = Counter(d["state"] for d in row["duties"])
    require(duties.keys() <= {"checked", "missing", "incomplete", "not_due", "truncated", "unavailable"},
            "05 unknown obligation status")
    duties.setdefault("checked", 0)
    duties["late"] = len(row.get("recovered", ()))
    duties["due"] = duties["checked"] + duties["missing"] + duties["incomplete"]
    duties["declared"] = len(row["duties"])
    duties["consumed"] = sum(d["state"] not in ("missing", "truncated") and
                             d.get("reason") != "no_separate_hold_receipt" for d in row["duties"])
    duties["refuted"] = sum(d.get("verdict") == "refuted" for d in row["duties"])
    duties["supported"] = sum(d.get("verdict") == "supported" for d in row["duties"])
    # Unsealed candidate retries have their own denominator, never a cancelled signed ticket.
    count = sum("decision" in t for t in row["withdrawals"])
    return {
        "02": dict(matched=1, sent=1, withdrawn=count, invalid=count,
                   proposal_retries=len(row["withdrawals"])-count, same_command=sum(t["same_command"] for t in row["withdrawals"])),
        "03": dict(recorded=int(bool(row.get("verdict"))), confirmed=1, right_groups=1,
                   groups=row["new_support"], ungrouped=int(row["group"] is None),
                   repeated=int(row["mode"] in ("sequential", "revisit"))),
        "05": dict(duties),
        "75": dict(expected=1, traced=1),
    }


def summarize(events, handoffs, width, duplicates, pending, revisions=None):
    counts, histories = defaultdict(Counter), defaultdict(dict)
    windows, first, errors, blocked = [], {}, {}, []
    ordinary = [e for e in events if e["action"][0]]
    by_segment = defaultdict(list)
    for e in ordinary:
        by_segment[e["segment"]].append(e)
        for task, values in populations(e).items():
            counts[task].update(values)
            if task == "05":
                failure = next((d for d in e["duties"] if d.get("verdict") == "refuted"), None)
                if failure:
                    errors.setdefault(task, dict(event=e["event"], step=e["step"], issue=failure))
                missing = next((d for d in e["duties"] if d["state"] == "missing"), None)
                if missing:
                    blocked.append(dict(task=task, event=e["event"], key=missing["key"],
                                        owner=missing["producer"], reason=missing["reason"]))
                if not values["due"]:
                    continue
                good = values["checked"] == values["due"]
                if not good:
                    issue = next(d for d in e["duties"] if d["state"] in ("missing", "incomplete"))
                    first.setdefault(task, dict(event=e["event"], step=e["step"], issue=issue))
            else:
                good = values.get("recorded", 1) == 1
            # Do not pool different action families or bridge a physical boundary.
            key = f'{e["segment"]}/ACTION{e["action"][0]}'
            tracker = histories[task].setdefault(key, History(width))
            tracker.update(e["step"], good)
    for segment, rows in by_segment.items():
        for start in range(0, len(rows), width):
            part = rows[start:start+width]
            c = sum((Counter(populations(e)["05"]) for e in part), Counter())
            windows.append(dict(segment=segment, first=part[0]["step"], last=part[-1]["step"],
                                tail=len(part) < width, counts=dict(c), rates=rates("05", c),
                                unresolved=len({d["key"] for row in part for d in row["duties"]
                                                if d["state"] in ("not_due", "missing", "incomplete")})))
    counts["03"].update(duplicate_imports=duplicates, duplicate_increment=0)
    counts["06"].update(handoffs=len(handoffs), exact=sum(h["state"] == "verified" for h in handoffs),
                        awaiting_successor=sum(h["state"] == "awaiting_successor" for h in handoffs))
    for h in handoffs:
        if h["state"] == "verified":
            tracker = histories["06"].setdefault(h["reason"], History(width))
            tracker.update(h["sequence"], True)
    for row in pending:
        if row["kind"] == "action" and row["stage"] == "sent_unconfirmed":
            counts["75"]["expected"] += 1
            counts["02"]["sent"] += 1
        blocked.append(dict(task="75", command=row["command"], reason=row["stage"]))
    tasks, metrics = {}, {}
    for task in METRICS:
        c = counts[task]
        score = rates(task, c)
        metrics.update(score)
        state = ("blocked" if any(b["task"] == task for b in blocked) else
                 "no_opportunity" if not any(v["trials"] for v in score.values()) else
                 "awaiting_batch" if task == "75" else "pending" if
                 c["awaiting_successor"] or c["incomplete"] or c["not_due"] else "verified")
        tasks[task] = dict(counts=dict(c), rates=score, state=state, sources=SOURCES[task],
                           first_gap=first.get(task), first_error=errors.get(task),
                           history={k: h.read() for k, h in histories[task].items()},
                           revision=None, independent_reuse=rate(0, 0), net_gain=None)
    if revisions is not None:
        links = revisions["links"]
        tasks["05"]["revision"] = dict(links=len(links), approvals=sum(bool(x["approval"]) for x in links))
        tasks["05"]["independent_reuse"].update(observed_uses=len(revisions["independent"]),
                                                distinct_events=revisions["events"])
    return dict(tasks=tasks, rates=metrics, windows=windows, blocked=blocked)


def raw_journal(public, events, *, partial):
    """Rebuild the charged prefix, independently of the event directory or selected retry."""
    actual, pending = {}, []
    chain = sha256()
    previous = None
    card = None
    finished = False
    for sequence, path in enumerate(sorted((public/"commands").glob("*.json")), 1):
        raw, _ = read_public_file(public, path.relative_to(public))
        chain.update(sha256(raw).digest())
        cmd, slot = json.loads(raw), path.stem
        kind, completion = cmd["kind"], cmd["completion"]
        require(not pending and not finished and slot == f"c{sequence:09d}" == cmd["command_id"]
                and cmd["sequence"] == sequence and cmd["before_ref"] == previous
                and cmd["request_sha256"] == sha256(cmd["request_body"].encode()).hexdigest(),
                "75 command gap, resend or wrong predecessor "+slot)
        if kind in ("open_scorecard", "close_scorecard"):
            require(completion == "confirmed" and not cmd.get("event_id") and not cmd.get("dispatch")
                    and 200 <= cmd["http_status"] < 300, "75 unconfirmed scorecard "+slot)
            reply = json.loads(public_blob(public, cmd["response_blob"]))
            if kind == "open_scorecard":
                require(sequence == 1 and cmd["path"] == "/api/scorecard/open", "75 displaced card")
                card = reply["card_id"]
            else:
                require(card and json.loads(cmd["request_body"]) == dict(card_id=card)
                        and cmd["path"] == "/api/scorecard/close", "75 foreign scorecard")
                finished = True
            continue
        require(kind in ("action", "reset"), "75 unknown journal command "+slot)
        if completion != "confirmed":
            require(completion in ("sent", "outcome_unknown", "prepared"), "75 unknown payment state "+slot)
            pending.append(dict(command=slot, kind=kind, completion=completion,
                                stage="not_sent" if completion == "prepared" else "sent_unconfirmed"))
            continue
        ref = cmd["event_id"]
        require(ref not in actual, "03 duplicate command payment "+slot)
        actual[ref] = slot
        previous = ref
    seen = {row["event"]: row["command"] for row in events}
    require(actual == seen and len(seen) == len(events) and
            {p.stem for p in (public/"events").glob("*.json")} == actual.keys(), "75 orphan or missing receipt")
    require(partial or (not pending and (not card or finished)), "75 unfinished command or scorecard")
    return chain.hexdigest(), pending


def authority_index(public, events, pending):
    """The bootstrap RESET precedes native issuance. A sent timeout has no closure yet."""
    issued = {p.stem for p in (public/"learning/authority/issued").glob("*.json")}
    closed = {p.stem for p in (public/"learning/authority/closed").glob("*.json")}
    complete = {e["command"] for e in events[1:]}
    unpaid = {e["command"] for e in pending}
    sent = {e["command"] for e in pending if e["stage"] == "sent_unconfirmed"}
    require(closed == complete and complete | sent <= issued <= complete | unpaid,
            "02 orphan, missing or reused authorization")


def checkpoint(public, event, phase):
    name = f'learning/cognitive-journal/{event["event_id"]}-{phase}.json'
    key = read(public, name)["manifest"]
    manifest = json.loads(public_blob(public, key))
    require(manifest["changes"]["phase"] == phase and manifest["event"] == event["event_id"]
            and manifest["sequence"] == event["sequence"] and manifest["response"] == event["response_blob"],
            "06 wrong "+phase+" checkpoint "+event["event_id"])
    return key, manifest


class EvidenceEffects:
    """One selected public attempt. RESET participates in ancestry but has no ordinary credit."""

    def __init__(self, public, width):
        self.public, self.width = Path(public), width
        require(type(width) is int and width > 0, "evidence window")
        self.session = read(self.public, "learning/session.json")
        self.enabled = "native_action_category" in self.session or "paid_check_version" in self.session
        if not self.enabled:
            return
        require(self.session.get("paid_check_version") == 1 and self.session.get("confirmation_source_version") == 2,
                "03 missing paid check or confirmation protocol")
        self.authority = AuthorityAudit(self.public)
        self.groups = Confirmations(self.session)
        self.events, self.handoffs = [], []
        self.previous = self.previous_data = self.last_session = None
        self.count = self.segment = self.reset_count = 0
        self.last_checkpoint = self.progress = None
        self.questions, self.tokens, self.roots = set(), set(), {}
        self.pending_transitions = []
        self.summary = self.lineage = self.prefix = None
        self.open_questions = {}
        if self.session.get("phase_branch_version"):
            from scripts.v22_phase_lineage import PhaseLineage
            self.lineage = PhaseLineage()

    def handoff(self, reason, event, manifest):
        row = dict(reason=reason, event=event["event_id"], sequence=event["sequence"], checkpoint=manifest,
                   actions=self.count, confirmed=len(self.events), pending_questions=len(self.questions),
                   sent=len(self.events), settled=self.count-len(self.progress["open"]),
                   open_roots=sorted(self.progress["open"]), completed=self.progress["completed"],
                   state="awaiting_successor", successor=None)
        self.handoffs.append(row)
        self.pending_transitions.append(row)

    def check(self, event, decision, check, prior, data, ledger):
        if not self.enabled:
            return
        require(self.summary is None, "75 closed attempt")
        ref = event["event_id"]
        try:
            check_event_names(event)
            # A compact row still carries both independently rebuilt meaning
            # digests. Retain its ordinal and type on duplicate imports.
            if not self.groups.first(event, identity([event, decision, check, prior, data, _headers(check)])):
                return
            self._check(event, decision, check, prior, data, ledger)
        except (KeyError, IndexError, TypeError, ValueError, AssertionError, OSError) as error:
            raise ValueError(f"evidence {ref}: {error}") from error

    def _check(self, event, decision, check, prior, data, ledger):
        ref, slot, code = event["event_id"], event["command_ref"], event["action"]["id"]
        public = self.public
        require(read(public, f"events/{ref}.json") == event and prior == self.previous_data,
                "75 changed public event or predecessor")
        cmd = read(public, f"commands/{slot}.json")
        game = data["game_id"]
        check_receipt_command(cmd, event, game)
        require(data == confirmed_public_response(public, event, cmd), "75 substituted response")
        if not self.previous:
            require(not code and event["sequence"] in (1, 2), "75 initial RESET missing")
            if event["sequence"] == 2:
                from scripts.v22_live_health import check_scorecard_open
                check_scorecard_open(public, event, game)
            self.game = game
        else:
            require(game == self.game and event["sequence"] == self.previous["sequence"]+1, "75 receipt gap")
        from scripts.v22_receipts import observation
        self.prefix = identity([self.prefix or identity([game]), list(action(event["action"])), observation(data)])
        self.authority.check(event, decision, prior)
        registration = read(public, f"learning/obligations/{ref}.json")
        require(registration["event_ref"] == ref and all(registration[k] == event[k] for k in
                ("action", "before_ref", "sequence", "response_blob", "intervention_group")),
                "05 omitted or detached receipt registration")
        row = dict(event=ref, command=slot, before=event["before_ref"], sequence=event["sequence"],
                   action=list(action(event["action"])), response=event["response_blob"],
                   root=receipt_root(event), request=event["request_sha256"])
        if self.previous:
            issue = read(public, f"learning/authority/issued/{slot}.json")
            close = read(public, f"learning/authority/closed/{slot}.json")
            session, seq = issue["session"], issue["issue"]
            require((session, seq) not in self.tokens, "02 duplicate physical issuance")
            self.tokens.add((session, seq))
            row.update(session=session, issue=seq, authority=identity([issue, close]), rights=identity(issue["witnesses"]))
            if self.last_session is not None and self.last_session != session:
                self.handoff("restart", self.previous, self.last_checkpoint)
            self.last_session = close["session"]
            dispatch, manifest = checkpoint(public, self.previous, "dispatch")
            restored = manifest["cognitive_progress"]
            require(manifest["parent"] == self.last_checkpoint and
                    all(restored[key] == self.progress[key] for key in ("confirmed", "completed", "open", "counts"))
                    and not restored["closed"],
                    "06 dispatch not based on last settled predecessor")
            row["dispatch"] = dispatch
        if not code:
            require(not check and not decision, "02 reset inherited an obligation")
            if self.previous:
                reset = read(public, f"attempts/{slot}.json")
                require(reset["event"] == ref and reset["prior"] == event["before_ref"]
                        and reset["session"] == data["guid"] and reset["level"] == data["levels_completed"]
                        and reset["previous_level"] == prior["levels_completed"]
                        and reset["full_reset"] == data["full_reset"], "06 changed reset handoff")
            self.segment += 1
            self.reset_count += 1
            # RESET cuts observation ancestry. Only a service settlement changes the pending queue.
            if self.lineage is not None:
                self.lineage.reset()
            row.update(step=self.count, segment=self.segment, boundary="reset")
        else:
            self._ordinary(row, event, cmd, decision, check, prior, data, ledger)
        current, state = checkpoint(public, event, "settled")
        progress = state["cognitive_progress"]
        settled_counts(progress, self.count)
        require(progress["confirmed"] == ref and state["source_watermarks"]["confirmed"] == ref,
                "06 wrong confirmed prefix")
        require(all(key in self.groups.expected for key in progress["open"]), "06 unknown pending root")
        row.update(checkpoint=current, open_count=len(progress["open"]), build=identity(state["build"]["build"]))
        self.events.append(row)
        self.progress = progress
        if not code:
            self.handoff("reset", event, current)
        elif prior["levels_completed"] != data["levels_completed"]:
            self.handoff("level", event, current)
        if self.previous and "issued" in close:
            self.handoff("confirmed_recovery", event, current)
        self.last_checkpoint = current
        self.previous, self.previous_data = event, data

    def _ordinary(self, row, event, cmd, decision, check, prior, data, ledger):
        public, name = self.public, row["command"]+".json"
        ref, seal = row["event"], event["dispatch"]
        require(legal(event["action"], prior) and prior["state"] == "NOT_FINISHED", "02 illegal public command")
        frozen = check_dispatch_seal(public, event, cmd, (self.previous, prior))
        require(frozen == decision and decision["task_arbitration"]["choice"]["action"] == event["action"],
                "02 decision, coordinates or supplier changed")
        raw, _ = read_public_file(public, Path("checks")/name)
        digest = sha256(raw).hexdigest()
        require(original_check(public, name, raw, check) and check["event_ref"] == ref
                and check["action"] == event["action"], "05 different event or check")
        checked_payment_seal(public, self.session, decision, event, seal["decision_sha256"], digest)
        expanded = expand_public_decision(public, decision)
        prediction = read_public_prediction(public, name)
        label = boundary(event, prior, data, decision.get("adjacent_effect"))
        self.count += 1
        if ledger is not None:
            source = ledger.rows[-1]
            require(source["event"] == ref and source["step"] == self.count and source["segment"] == self.segment
                    and source["command"] == row["command"] and source["before"] == row["before"]
                    and source["decision"] == seal["decision_sha256"] and source["boundary"] == label
                    and list(source["action"]) == row["action"], "75 crossed receipt ledger")
        if self.pending_transitions:
            for transition in self.pending_transitions:
                if transition["reason"] == "reset":
                    require(check["coverage"]["pre_action_history"] == [0], "06 prior segment leaked after reset")
                if transition["reason"] in ("reset", "level"):
                    require((decision.get("timing_effects") or {}).get("previous") is None,
                            "06 prior timing leaked across boundary")
                transition.update(state="verified", successor=ref, root=row["before"], dispatch=row["dispatch"],
                                  rights=row["rights"])
            self.pending_transitions.clear()
        row.update(step=self.count, segment=self.segment, boundary=label, decision=seal["decision_sha256"],
                   prediction=seal["prediction_sha256"], check=digest,
                   withdrawals=withdrawals(expanded, event, public, self.roots),
                   **self.groups.consume(event, decision, check, prior, data))
        self.roots[ref] = ["action-object/"+ref, event["before_ref"], ref, seal["before_response"],
                           event["response_blob"], seal["decision_sha256"]]
        duties = [*question_obligations(expanded, prediction, check, event),
                  *port_obligations(expanded, prediction, check, event),
                  *forecast_obligations(expanded, check, event, prior, data, label == "continuous"),
                  *timing_obligations(expanded, check, event, prior, data, self.groups.expected),
                  *program_obligations(self.lineage, expanded, check, event, prior, data, row["group"])]
        require(len({(d["kind"], d["key"]) for d in duties}) == len(duties), "05 duplicate frozen obligation")
        row["duties"] = duties
        row["pending_before"] = identity(sorted(self.questions))
        settlement = check.get("question_settlement")
        if settlement:
            pending = pending_delivery(self.questions, settlement)
            row["recovered"] = recovered_questions(self.open_questions, settlement, ref, self.count, self.segment)
            for d in duties:
                if d["kind"] == "question" and d["state"] == "not_due":
                    self.open_questions[self.segment, ref, d["key"]] = self.count
            self.questions = pending
        if label != "continuous":
            self.segment += 1

    def verify_payments(self):
        """Adjudications reachable at this exact settled checkpoint, never the mutable head."""
        public = self.public
        pending = []
        links = dict(watermarks={}, verdicts={}, fits={}, diagnoses={}, manifest_order={}, audit_head=None)
        closed = committed_action_verdicts(public, self.last_checkpoint, observations=links)
        require(closed.keys() <= self.groups.expected.keys(), "03 unknown settled receipt")
        for row in self.events:
            if not row["action"][0]:
                continue
            ref = row["event"]
            verdict = closed.get(ref)
            if verdict is None:
                pending.append(dict(command=row["command"], kind="settlement", stage="confirmed_unsettled"))
                continue
            proof = json.loads(public_blob(public, verdict["proof"]))
            marker = read(public, f"learning/cognitive-journal/{ref}-adjudication.json")["manifest"]
            require(marker == links["verdicts"][ref]["manifest"], "03 detached adjudication "+ref)
            close = json.loads(public_blob(public, marker))
            require(verdict in close["cognitive_progress"]["closed"] and close["sequence"] >= row["sequence"]
                    and row["dispatch"] == verdict["dispatch"] and proof["stage"] == "event_fit"
                    and proof["necessary_complete"] is True and proof["check"] == row["check"]
                    and proof["decision"] == row["decision"], "03 wrong payment or adjudication "+ref)
            row.update(verdict=verdict["verdict"], settled_at=close["sequence"], proof=verdict["proof"])
        return pending

    def finish(self, summary):
        if not self.enabled:
            require(not summary.get("authority"), "75 unsupported native evidence")
            return {}
        require(summary["last_prefix"] == self.prefix and summary["actions"] == self.count and summary["game"] == self.game
                and summary["resets"] == self.reset_count and summary.get("authority", self.authority.summary())
                == self.authority.summary(), "75 attempt counts disagree")
        if self.summary is not None:
            require(summary["last_prefix"] == self.summary["last_prefix"], "75 changed prefix")
            return self.summary
        public = self.public
        partial = summary.get("partial", False)
        chain, pending = raw_journal(public, self.events, partial=partial)
        authority_index(public, self.events, pending)
        paid = [e for e in self.events if e["action"][0]]
        checked_payment_index(public, self.session, {e["command"] for e in paid})
        self.groups.verify(public)
        head = read(public, "learning/cognitive-current.json")["manifest"]
        require(head == self.last_checkpoint, "06 stale current pointer")
        pending.extend(self.verify_payments())
        require(partial or not pending, "03 no final verdict "+str(pending[:1]))
        supervision = read(public, "supervision.json")
        pin = attempt_identity(public, supervision, self.game)
        require(all(row["build"] == pin["build"] for row in self.events), "75 drifting checkpoint build")
        revisions = revision_evidence(self.lineage, self.events)
        self.summary = dict(version=VERSION, game=self.game, actions=self.count, resets=self.reset_count,
                            last_prefix=summary["last_prefix"], width=self.width, attempt=pin, journal=chain,
                            events=self.events, handoffs=self.handoffs, duplicates=self.groups.duplicates,
                            duty_revisions=revisions,
                            pending=pending, **summarize(self.events, self.handoffs, self.width,
                                                        self.groups.duplicates, pending, revisions))
        return self.summary


def attempt_identity(public, supervision, game):
    """Only public process metadata. The private launch seal is checked separately at batch close."""
    build = supervision["learning_build"]
    require(supervision["execution_mode"] == "native_host" and supervision["implementation_status"] == "verified"
            and re.fullmatch("[0-9a-f]{40}", supervision["implementation_commit"])
            and supervision["solver_source_sha256"] == build["source_sha256"]
            and supervision["engine_identity"] == build["worker"] and supervision["policy_sha256"] == build["policy_sha256"]
            and supervision["binary_sha256"] == build["worker"]["binary_sha256"], "75 mismatched native build")
    for name, field in (("arc-source.json", "arc_source_sha256"), ("native-access.json", "native_access_sha256"),
                        ("agent.toml", "config_sha256")):
        require(read_public_file(public, name, digest=True)[0] == supervision[field], "75 changed "+name)
    require(read(public, "arc-source.json")["game_id"] == game, "75 different official game")
    pids = [supervision[k] for k in ("supervisor_pid", "launcher_pid")]
    require(all(type(p) is int and p > 0 for p in pids) and len(set(pids)) == 2, "75 invalid process")
    return dict(name="transport-retry" if public.parent.name == "transport-retry" else "initial",
                game=game, commit=supervision["implementation_commit"], build=identity(build),
                agent=supervision["config_sha256"], official=supervision["arc_source_sha256"],
                session=read_public_file(public, "learning/session.json", digest=True)[0],
                supervision=read_public_file(public, "supervision.json", digest=True)[0],
                supervisor=pids[0], launcher=pids[1])


def replay_evidence(public, summary, width=5):
    """Reread the physical journal without running the solver or trusting cached ledger rows."""
    public = Path(public)
    audit = EvidenceEffects(public, width)
    prior = None
    for path in ordered_event_paths(public):
        event = read(public, path.relative_to(public))
        data = json.loads(public_blob(public, event["response_blob"]))
        name = event["command_ref"]+".json"
        decision = check = None
        with review_revision_headers(public):
            if event["action"]["id"]:
                decision = read(public, Path("decisions")/name)
                check = read_public_check(public, name, revision_headers=True)
            audit.check(event, decision, check, prior, data, None)
        prior = data
    return audit.finish(summary)


def _evidence_state(row):
    """Check each physical issue against this game's actual events before returning to the batch."""
    report = row["health"].get("evidence")
    game, receipts = row["game"], row["receipts"]
    require(report and report["version"] == VERSION and report["game"] == game == report["attempt"]["game"]
            and report["actions"] == receipts["actions"] and report["resets"] == receipts["resets"]
            and report["last_prefix"] == receipts["last_prefix"],
            "75 wrong game, attempt, or prefix")
    events = report["events"]
    require(len(events) == report["actions"]+report["resets"]
            and len({e["event"] for e in events}) == len({e["command"] for e in events}) == len(events)
            and sum(not e["action"][0] for e in events) == report["resets"]
            and [e["step"] for e in events if e["action"][0]] == list(range(1, report["actions"]+1)),
            "03 event count changed")
    stamps = set()
    for i, event in enumerate(events):
        require(event["before"] == (events[i-1]["event"] if i else None), "06 broken batch predecessor")
        if i:
            token = event["session"], event["issue"]
            require(token not in stamps, "75 reused physical issue")
            stamps.add(token)
    expected = summarize(events, report["handoffs"], report["width"], report["duplicates"], report["pending"],
                         report.get("duty_revisions"))
    require(not expected["blocked"] and all(report[k] == v for k, v in expected.items()),
            "75 missing consumption or changed audit rates "+game)
    return dict(game=game, proof=table_digest(report, depth=2), actions=report["actions"], resets=report["resets"],
                last_prefix=report["last_prefix"], stamps=stamps,
                counts={task: reading["counts"] for task, reading in expected["tasks"].items()})


def _combine_evidence(rows, states):
    """Recheck attribution and issue uniqueness across every game, then pool the denominators."""
    totals, stamps, games = defaultdict(Counter), set(), {}
    for row, state in zip(rows, states, strict=True):
        game = row["game"]
        require(state["game"] == game and game not in games
                and all(state[k] == row["receipts"][k] for k in ("actions", "resets", "last_prefix")),
                "75 wrong game, attempt, or prefix")
        require(len(state["stamps"]) == max(0, state["actions"]+state["resets"]-1)
                and stamps.isdisjoint(state["stamps"]), "75 missing or reused physical issue")
        stamps.update(state["stamps"])
        games[game] = state["proof"]
        for task, counts in state["counts"].items():
            totals[task].update(counts)
    metrics = {k: v for task, counts in totals.items() for k, v in rates(task, counts).items()}
    return dict(evidence=dict(version=VERSION, games=games, counts={k: dict(v) for k, v in totals.items()},
                              rates=metrics, status="awaiting_batch", net_gain=None))


def evidence_batch(rows):
    """Recompute aggregates from the per-attempt audit. Historical contracts stay unchanged."""
    if not any(row["health"].get("evidence") for row in rows):
        return {}
    return _combine_evidence(rows, map(_evidence_state, rows))


def verify_source_tree(files, launch):
    """Rebuild the learning and GAP hashes from the named Git tree, never running that revision."""
    import ast
    digest = sha256()
    package = "gap/ActionCognition/"
    members = {}
    for name in sorted(files):
        value = sha256(files[name]).digest()
        digest.update(name.encode()+b"\0"+value)
        if name.startswith(package) and not name.startswith(package+"tst/"):
            relative = Path(name.removeprefix(package))
            if relative.suffix in (".g", ".gd", ".gi", ".proof", ".tsv"):
                members[relative] = value.hex()
    require(digest.hexdigest() == launch["launch_build"]["source_sha256"], "75 changed learning source")
    content = "".join(f"{p}={members[p]}\n" for p in sorted(members))
    require(Path("bin/serve.g") in members and
            sha256(content.encode()).hexdigest() == launch["native_action_category"]["program"],
            "75 different GAP package")
    # The catalogue is fixed by the measured revision. A consistently omitted file is still a gap.
    raw = files["scripts/v21_capture_identity.py"]
    if b"\nVERIFIER_SCOPE = 2\n" in raw:
        from scripts.v22_capabilities import checker_names, CHECKER_DIRS
        verifier = launch["verifier"]
        names = {folder+"/"+name: digest for key, folder in CHECKER_DIRS.items()
                 for name, digest in verifier.get(key, {}).items()}
        require(verifier.get("scope_version") == 2 and names.keys() == checker_names(files)
                and all(sha256(files[name]).hexdigest() == digest for name, digest in names.items()),
                "75 changed verifier file inventory or bytes")
        return
    require("scope_version" not in launch["verifier"], "75 unsupported verifier scope")
    source = ast.parse(raw)
    function, = (f for f in source.body if isinstance(f, ast.FunctionDef) and f.name == "verifier_identity")
    scripts = {item.value for item in ast.walk(function) if isinstance(item, ast.Constant)
               and isinstance(item.value, str) and "/" not in item.value and Path(item.value).suffix in (".py", ".jl")}
    benchmarks = {Path(p).name for p in files if p.count("/") == 2 and Path(p).suffix in (".py", ".jl")
                  and (p.startswith("tests/bench/v22_") or p == "tests/bench/v21_probe_projection.py")}
    verifier = launch["verifier"]
    require(scripts == verifier["scripts"].keys() and benchmarks == verifier["benchmarks"].keys(),
            "75 changed verifier file inventory")


def verified_build(manifest, launch):
    """Hash verifier and profile bytes from the recorded Git revision, even on a new checkout."""
    import tomllib
    from scripts.v22_capabilities import git, snapshot
    from scripts.v22_collection_io import check_reference_contract
    from tddesc_tools.run import SOURCE_ROOTS
    from tests.bench.check_public25 import source_manifest
    commit = launch["commit"]
    verifier = launch["verifier"]
    require(re.fullmatch("[0-9a-f]{40}", commit) and verifier["commit"] == commit and verifier["dirty"] is False
            and manifest["verifier"] == verifier and manifest["backend"] == launch["native_action_category"]
            and manifest["source_sha256"] == launch["launch_build"]["source_sha256"]
            and manifest["runtime"] == launch["launch_build"]["runtime_config"]["sha256"]
            and manifest["source_tree"] == git("rev-parse", commit+"^{tree}").decode().strip()
            and all(manifest[k] == launch[k] for k in ("games", "profile", "agent", "suite", "build_root")),
            "75 different collector, verifier or native build")
    sources = {folder+"/"+file: digest for source, folder in (("benchmarks", "tests/bench"), ("scripts", "scripts"))
               for file, digest in verifier[source].items()}
    require("scripts/v22_evidence_effects.py" in sources and all(re.fullmatch("[a-zA-Z0-9_./-]+", f)
            and ".." not in f and re.fullmatch("[0-9a-f]{64}", v) for f, v in sources.items()),
            "75 missing or invalid verifier registration")
    profile = "config/v22_public25.toml"
    sources.update({profile: launch["profile"], "config/v21_common_public25.toml": launch["agent"],
                    "config/acceptance/arc_public25.toml": launch["suite"]})
    files = snapshot(commit, SOURCE_ROOTS)
    from scripts.v22_phase_contract import availability_from_files, contract_from_files, projection_from_files, verify_version
    verify_source_tree(files, launch)
    verify_version(launch, contract_from_files(files))
    verify_version(launch, projection_from_files(files), field="phase_projection_version")
    verify_version(launch, availability_from_files(files), field="phase_availability_version")
    check_reference_contract(launch, files["scripts/v22_acceptance.py"])
    config = tomllib.loads(files[profile].decode())
    suite = tomllib.loads(files["config/acceptance/arc_public25.toml"].decode())
    require(sources.keys() <= files.keys() and all(sha256(files[p]).hexdigest() == h for p, h in sources.items())
            and config == manifest["config"] and suite["game_ids"] == launch["games"]
            and launch["budget_source"] == profile+"#stages."+manifest["stage"],
            "75 unverifiable verifier or configuration")
    pin = json.loads(files["config/official-public25-sources.json"])
    require(all(launch["official"].get(k) == pin[k] for k in ("catalog_sha256", "games")),
            "75 official game list differs from recorded build")
    bundle = Path(launch["bundle"])
    require(source_manifest(bundle/"offline_public_games_manifest.json", bundle/"environment_files",
                            launch["games"]) == launch["official"], "75 changed official bundle")


def retry_receipts(public, game, record):
    """A discarded attempt can establish deliveries and charges only, never a selected policy result."""
    refs, prior = [], None
    authority = AuthorityAudit(public)
    for path in ordered_event_paths(public):
        event = read(public, path.relative_to(public))
        check_event_names(event)
        cmd = read(public, "commands/"+event["command_ref"]+".json")
        check_receipt_command(cmd, event, game)
        response = confirmed_public_response(public, event, cmd)
        decision = check_dispatch_seal(public, event, cmd, prior) if event["action"]["id"] else None
        authority.check(event, decision, prior[1] if prior else None)
        refs.append(dict(event=event["event_id"], command=event["command_ref"]))
        prior = event, response
    digest, pending = raw_journal(public, refs, partial=True)
    authority_index(public, refs, pending if refs else [])
    sent = Counter(t["kind"] for t in pending if t["stage"] == "sent_unconfirmed")
    require(digest == record["command_chain"] and sum(sent.values()) == record["unconfirmed"]
            and authority.ordinary+sent["action"] == record["charged_actions"]
            and len(refs)-authority.ordinary+sent["reset"] == record["resets"],
            "75 retry lost previous charges")
    return authority.ordinary


def verify_attempt(root, row, launch, *, report=None):
    """Reread launch and per-attempt originals. Earlier attempts never contribute selected game credit."""
    from scripts.v14_public_windows import original_launch_identity
    from scripts.v18_public_pair import installed_source
    from scripts.v21_capture_identity import original_case, require_original
    game = row["game"]
    require(game in launch["games"] and Path(game).name == game and row["commit"] == launch["commit"],
            "75 foreign game or commit")
    case = root/"captures"/game
    original = original_case(case, game, launch)
    require_original(original, game, launch["budget"], row)
    require(Path(row["capture"]) == case and case.resolve(strict=True) == case, "75 changed capture directory")
    selected = report if report is not None else row["health"]["evidence"]
    attempts = []
    for record in original["attempts"]:
        attempt = record["attempt"]
        public = case/game/("" if attempt == "initial" else attempt)/"public"
        require(public.resolve(strict=True) == public and
                read(public, "arc-source.json") == installed_source(launch["official"], game),
                "75 changed attempt path or game source")
        supervisor = read(public, "supervision.json")
        access = read(public, "native-access.json")
        service = access["service"]
        require(original_launch_identity(public, supervisor) == "verified"
                and supervisor["implementation_commit"] == launch["commit"]
                and supervisor["learning_build"] == launch["launch_build"]
                and access["public"] == str(public) and service["work"] == str(public.parent/"private/server")
                and service["games"] == str(Path(launch["bundle"])/"environment_files")
                and service["pid"] > 0 and service["start_ticks"] > 0
                and access["solver"]["identity"]["uids"][0] == supervisor["solver_uid"]
                and read(public, "learning/session.json")["native_action_category"] == launch["native_action_category"],
                "75 supervisor, official source or native session mismatch")
        from scripts.v22_unified_search import verify_launch
        verify_launch(public, launch)
        pin = attempt_identity(public, supervisor, game)
        proof = None
        if record["selected"]:
            require(Path(row["public"]) == public and selected["attempt"] == pin
                    and selected["journal"] == record["command_chain"]
                    and selected["actions"] == record["charged_actions"] and selected["resets"] == record["resets"]
                    and supervisor["state"] == "FINISHED" and supervisor["code"] == 0,
                    "75 wrong selected attempt, process or charge")
            rebuilt = replay_evidence(public, row["receipts"], selected["width"])
            require(not rebuilt["blocked"] and rebuilt == selected, "75 independent reread differs "+game)
            proof = identity(rebuilt)
            traced_actions = rebuilt["actions"]
        else:
            traced_actions = retry_receipts(public, game, record)
        require(traced_actions <= record["charged_actions"], "75 uncharged receipt")
        attempts.append(dict(**record, traced_actions=traced_actions, pin=pin, service=[service["pid"], service["start_ticks"]],
                             verifier=identity(launch["verifier"]), proof=proof,
                             complete=bool(record["selected"] and proof and not record["unconfirmed"])))
    return attempts


def verify_batch_charges(batch, seal, rows):
    """Reconcile all attempts, including discarded charges, to the independently closed census."""
    require(batch["complete"] is True and batch["launch_identity"] == seal
            and batch["collection_sealed"] is True and batch["verification"] == seal["verifier"]
            and batch["collection_rows"] == indexed(rows, "game", "collection game")
            and batch["original_publications"] == {
                row["game"]: dict(original=row["original"], stages=row["stages"]) for row in rows}
            and batch["commit"] == seal["commit"] and batch["budget"] == seal["budget"]
            and set(batch["games"]) == set(seal["games"]) and batch["verified"] == len(rows),
            "75 incomplete or displaced batch")
    actions = earlier = resets = 0
    for row in rows:
        game, receipts, original = row["game"], row["receipts"], row["original"]
        saved = batch["games"][game]
        selected = original["attempts"][-1]
        discarded = sum(a["charged_actions"] for a in original["attempts"][:-1])
        require(saved["actions"] == receipts["actions"] == selected["charged_actions"]
                and saved["resets"] == receipts["resets"] == selected["resets"]
                and saved["diagnostic"]["attempt"] == selected["attempt"] == original["selected"]
                and saved["diagnostic"]["earlier_charges"] == discarded
                and (saved["win"] is True or saved["actions"]+discarded == seal["budget"]),
                "75 inconsistent closed charges "+game)
        actions += saved["actions"]
        resets += saved["resets"]
        earlier += discarded
    require(batch["actions"] == actions and batch["resets"] == resets and batch["earlier_charges"] == earlier
            and batch["charged_actions"] == actions+earlier, "75 incomplete batch ledger")


def _review_attempt(work):
    from scripts.v22_collection_io import read_health, referenced

    game, root, seal, digest = work
    raw = read_public_file(root, f"checks/{game}/status.json")[0]
    require(sha256(raw).hexdigest() == digest, "75 changed game report during review "+game)
    row = json.loads(raw)
    del raw
    require(row["game"] == game, "75 replaced game report "+game)
    row["health"] = read_health(root, row, seal)
    result = dict(game=game, attempts=verify_attempt(root, row, seal))
    if referenced(seal):
        result["evidence"] = _evidence_state(row)
    return result


def verify_collection(root, rows, *, launch=None, jobs=1, journal=None):
    """Final independent closure, outside the immutable in-game health snapshot."""
    from scripts.v22_collection_io import CollectionPublication, referenced, streamed

    root = Path(root).resolve(strict=True)
    manifest = read(root, "manifest.json")
    seal = manifest["launch"]
    require((launch is None or launch == seal) and read(root, "captures/collection-start.json") == seal
            and manifest["stage"] in ("public50", "public300")
            and seal["budget"] == manifest["config"]["stages"][manifest["stage"]]
            and len(set(seal["games"])) == len(seal["games"]) == 25, "75 invalid opening seal")
    verified_build(manifest, seal)
    start = read(root, "checks/manifest.json")
    workers = start.pop("workers")
    require(type(workers) is int and workers > 0 and start == seal, "75 different verification configuration")
    if streamed(seal):
        # Independently re-encode every original status. The caller's
        # earlier publication cannot confer verification credit here.
        publication = CollectionPublication(root, seal, rows)
        publication.closing(root/"captures", seal)
        persisted = rows
        batch = publication.read_batch()
        work = [(game, root, seal, digest) for game, digest in publication.statuses.items()]
    else:
        # Historic unformatted records can only be compared as normalized JSON.
        persisted = json.loads(json.dumps(rows, allow_nan=False))
        require([row["game"] for row in persisted] == seal["games"]
                and read(root, "checks/collection.json") == persisted
                and read(root, "captures/collection-end.json") == dict(ending=seal, rows=persisted),
                "75 open batch or changed closing seal")
        batch = read(root, "checks/batch/summary.json")
        work = []
        for row in persisted:
            game = row["game"]
            raw = read_public_file(root, f"checks/{game}/status.json")[0]
            require(json.loads(raw) == row, "75 replaced game report "+game)
            work.append((game, root, seal, sha256(raw).hexdigest()))
            del raw
    if not referenced(seal):
        require(evidence_batch(persisted), "75 missing independent game readings")
    verify_batch_charges(batch, seal, persisted)
    del persisted, batch
    completed_reviews = review_cases(root/"captures", work, _review_attempt, jobs, journal)
    if referenced(seal):
        for result in completed_reviews:
            selected = [a["proof"] for a in result["attempts"] if a["selected"]]
            require(selected == [result["evidence"]["proof"]], "75 changed independent game proof")
        _combine_evidence(rows, (result["evidence"] for result in completed_reviews))
    attempts = [a for result in completed_reviews for a in result["attempts"]]
    require(len({tuple(a["service"]) for a in attempts}) == len(attempts), "75 reused native process")
    completed = sum(a["complete"] for a in attempts)
    traced = sum(a["traced_actions"] for a in attempts)
    charged = sum(a["charged_actions"] for a in attempts)
    # A closed transport retry may have discarded, fully charged deliveries. Its
    # original is auditable, but only the selected attempt can earn completion.
    sealed = (completed == len(rows) and traced == charged and
              all(a["unconfirmed"] == 0 and a["selected"] == a["complete"] for a in attempts))
    return dict(version=VERSION, task="75", batch=identity(seal), attempts=attempts,
                status="verified" if sealed else "incomplete",
                rates=dict(attempt_complete=rate(completed, len(attempts)), receipt_trace=rate(traced, charged),
                           reread_equal=rate(sum(a["proof"] is not None for a in attempts), len(rows))),
                net_gain=None)


def timing_obligations(decision, check, event, prior, data, groups):
    """Compare the frozen lag model on the original ordered response, never on another attempt."""
    from scripts.v21_timing_effects import settle
    ticket = decision.get("timing_effects")
    if not ticket:
        require(not check.get("timing_effects"), "05 timing result without its ticket")
        return
    require(ticket["before"] == event["before_ref"] and ticket["command"] == list(action(event["action"])),
            "05 displaced timing source")
    lag = ticket["lag"]
    if lag["endpoint"] is None and lag["phases"] is None:
        return
    duty = dict(kind="lag", key=identity(ticket), producer="timing_effects", sources=lag["sources"])
    if not check.get("timing_effects"):
        yield dict(duty, state="missing", reason="timing_effects")
        return
    actual = settle(ticket, event, prior, data, groups)
    require(actual == check["timing_effects"], "05 delayed measurements changed")
    if actual["status"] != "measured":
        yield dict(duty, state="truncated", reason="boundary")
        return
    scores = ([actual["endpoint"]["scores"][2]] if lag["endpoint"] is not None else [])
    if lag["phases"] is not None:
        scores.extend(p["scores"][2] for p in actual["phases"])
    if any(s is None for s in scores) or not scores:
        yield dict(duty, state="incomplete", reason="unread_phase")
        return
    hit = all(not (s["missing"] or s["extra"]) for s in scores)
    yield dict(duty, state="checked", verdict="supported" if hit else "refuted")


def program_obligations(lineage, decision, check, event, prior, data, group):
    from scripts.v21_scoped_claims import final_programs, program_receipts
    uses = final_programs(decision)
    recorded = (decision.get("scoped_uses") or {}).get("applications")
    require(recorded == uses, "05 missing or replaced application")
    results = program_receipts(dict(applications=uses), decision, check, event, [prior, data])
    actual = indexed((check.get("scoped_settlement") or {}).get("applications", ()), "use", "program result")
    require(actual.keys() <= {u["id"] for u in uses}, "05 foreign application")
    bound = []
    for source, receipt in zip(uses, results, strict=True):
        key = source["id"]
        obligation = dict(kind="program", producer=source["definition"], key=key, slot=source["slot"],
                          question=source["question"], reader=source["reader"], role=source["role"])
        if key not in actual:
            yield dict(obligation, state="missing", reason="scoped_settlement.applications")
            continue
        require(actual[key] == receipt, "05 changed program payment "+key)
        status = receipt["status"]
        state = ("checked" if status in ("supported", "refuted") else "unavailable" if status == "not_issued"
                 else "truncated" if status == "unreadable" else "incomplete")
        yield dict(obligation, state=state, reason=status, verdict=status)
        bound.append(dict(source, status=status))
    if lineage is not None and len(uses) == len(bound):
        lineage.record(event, decision["effect_invention"], check["effect_invention"], bound, group, prior, data)


def revision_evidence(lineage, events):
    """Retain the real parent failure, grant and later paid reader. A grant alone earns no use."""
    result, uses = [], {}
    by_ref = {r["event"]: r for r in events}
    for link in lineage.links if lineage else ():
        failure = link["failure"]
        validation = link.get("validation")
        parent = by_ref[failure["event"]]
        grant = by_ref[validation["event"]] if validation else None
        reuses = []
        for payment in link["reuses"]:
            row = by_ref[payment["event"]]
            require(grant and grant["sequence"] < row["sequence"] and grant["segment"] == row["segment"]
                    and row["group"] == payment["group"], "05 wrong reuse event")
            # An original counterexample is not a later independent use of its repair.
            if (payment["independent"] and payment["emitted"] and row["group"]
                    and row["group"] not in (parent["group"], grant["group"]) and parent["group"] is not None):
                reuses.append(payment["use"])
                uses[payment["use"]] = dict(event=payment["event"], group=row["group"], root=row["root"])
        result.append(dict(parent=link["parent"]["definition"], failure=failure["event"], use=failure["use"],
                           child=link["child"]["definition"], birth=link["child"]["event"],
                           approval=validation["event"] if validation else None,
                           independent=sorted(reuses), witnesses=link["witnesses"]))
    return dict(links=result, independent=uses, events=len({u["root"] for u in uses.values()}))


def recovered_questions(history, settlement, event, step, segment):
    """Close only the original paid question. The original deadline and finding remain immutable."""
    result = []
    for recovery in settlement.get("recovered", ()):
        key = recovery["question"]
        index = (segment, recovery["event"], key)
        require(index in history and key in settlement["before"] and recovery["observed_at"] == event
                and bool(recovery.get("refutation")) != bool(recovery.get("confirmation")),
                "05 duplicate or foreign late result "+key)
        require(history[index] < step, "05 premature recovery "+key)
        original = history.pop(index)
        result.append(dict(event=recovery["event"], key=key, step=original, settled_at=event, age=step-original,
                           proof=recovery.get("confirmation") or recovery["refutation"]))
    return result
