"""Close the live monitor against the separate all-steps receipt audit."""
from collections import Counter
import json
from pathlib import Path

from scripts.v14_public_prefix import read_public_file
from scripts.v21_scoped_claims import program_receipts
from scripts.v22_foundation_review import verify_foundation
from scripts.v22_health import History, identity, require
from scripts.v22_health_catalog import coverage, live_rates, verify_native
from scripts.v22_live_health import LiveHealth, VERSION
from scripts.v22_relation_review import RelationReview, relation_batch


def verify_process_readings(detail, actual, commitment, counts):
    """Close the offered tie against the candidate ledger and the forecast against the raw settlement."""
    offered = detail.get("coverage")
    admission = actual.get("projection", {}).get("alternatives", {}).get("coverage")
    if admission is not None:
        require((admission["status"] == "offered") == bool(offered), "unmatched coverage opportunity")
    if offered:
        require(admission and all(admission[k] == offered[k] for k in ("index", "sources"))
                and offered["issued"] == (offered["alternative"] == detail["selected_action"])
                and counts["coverage_dispatched"] == int(offered["issued"]), "changed coverage consumer")
    process = detail.get("process") or {}
    settlement = commitment.get("information")
    require(bool(settlement) == ("hit" in process), "unmatched ordered process")
    if settlement:
        outcome = ("refuted" if not process["hit"] else "repeated"
                   if process["mode"] == "candidate" and process["separate"] else "unchanged")
        require(process["actual"] == settlement["actual"] and process["hit"] == settlement["matched"]
                and settlement["outcome"] == outcome and counts["process_used"] == int(process["applied"])
                and counts["process_hits"] == int(process["applied"] and process["hit"])
                and counts["process_retested"] == int(process["separate"])
                and counts["process_confirmed"] == int(process["separate"] and process["hit"]),
                "changed ordered process result")


def phase_events(report, pending, width):
    """Join the observer's open slots only to this game's independently rebuilt paid uses."""
    require(report["status"] == "verified" and not report["causal_authority"], "Unverified phase replay")
    counts, histories, events = Counter(), {}, []
    reuses = set()
    repairs, references = {}, []
    for link in report["lineage"]["links"]:
        birth = link["child"]
        repairs.setdefault(birth["event"], set()).add(birth["definition"])
        paid = [u["use"] for u in link["reuses"] if u["independent"] and u["emitted"]]
        reuses.update(paid)
        references.append(dict(parent=link["parent"]["definition"], failure=link["failure"]["use"],
                               child=birth["definition"], counterexamples=link["witnesses"],
                               validation=(link.get("validation") or {}).get("use"), reuses=paid))
    for row, issued in zip(report["actions"], pending, strict=True):
        uses, answers = [], {}
        for part in row["phase"]:
            use = part["use"]
            uses.append([use, part["slot"], part["definition"], part["role"], part["binding"], part["question"]])
            counts[part["verdict"]] += 1
            # One result per question per event, even with multiple aliases.
            key = identity([row["attempt"], row["segment"], row["action"], part["question"],
                            bool(part["admission"])])
            answers.setdefault(key, set()).add(part["verdict"])
        require(issued == (row["event"], row["response"], uses), "Unbound phase slots or wrong receipt")
        if row["boundary"] != "continuous":
            histories.clear()
        signals = {}
        for scope, statuses in answers.items():
            if statuses - {"supported", "refuted"}:
                counts["open_questions"] += 1
                if "refuted" not in statuses:
                    continue
            history = histories.setdefault(scope, History(width))
            signal = history.update(row["step"], "refuted" not in statuses)
            if signal["event"] != "ok" or signal["trend"] == "worsening_twice":
                signals[scope] = signal
            counts["worsening"] += int(signal["trend"] == "worsening_twice")
        if not uses and row["event"] not in repairs:
            continue
        paid = []
        for part in row["phase"]:
            slot = {k: part[k] for k in ("slot", "use", "definition", "role", "binding", "question", "verdict",
                                        "decision", "phase", "admission")}
            slot.update(first_wrong=next(iter(part["wrong"]), None), reuse=part["use"] in reuses,
                        deleted=len(part["lost"]), covered=sum(c["coverage"] == "covered" for c in part["lost"]))
            paid.append(slot)
        event = {k: row[k] for k in ("attempt", "segment", "step", "event", "before", "command", "action",
                                    "root", "payment", "decision")}
        events.append(dict(**event, readers=paid, revised=sorted(repairs.get(row["event"], ())), signals=signals))
    require(sum(len(e["readers"]) for e in events) == report["counts"]["phase"]
            and len(reuses) == report["independent"]["applications"], "Phase reader denominator")
    return dict(file=identity(report), status=report["status"], counts=report["counts"], events=events,
                game=report["game"], last_prefix=report["last_prefix"],
                revisions=references,
                independent=report["independent"], deletions=report["deletions"], verdicts=dict(counts),
                phase_prediction_gain=None, control_gain=None)


class PhaseReview:
    """Hold the verified step identities, without copying frames or disclosing scores to the solver."""
    def __init__(self, public, width):
        self.public, self.width = public, width
        self.steps, self.pending = [], []
        self.report = None
        session = json.loads(read_public_file(public, "learning/session.json")[0])
        self.enabled = (session.get("scoped_use_version") in (5, 6)
                        and bool(session.get("phase_branch_version")) and not session["frozen"])

    def check(self, actual, measured, decision):
        expected = measured["counts"].get("phase_pending", 0)
        if not self.enabled:
            require(not expected, "Phase readers without a supported payment protocol")
            return
        applications = decision["scoped_uses"]["applications"]
        uses = [[u[k] for k in ("id", "slot", "definition", "role", "binding", "question")]
                for u in applications if u["reader"] == "phase" and measured["boundary"] == "continuous"]
        require(len(uses) == expected and measured["details"]["capacity"]["operators"]["applications"] == len(applications),
                "Changed phase pending denominator")
        self.steps.append({k: actual[k] for k in ("step", "event", "command", "decision", "before", "prefix",
                                                 "boundary", "action", "segment")})
        self.pending.append((measured["event"], measured["response"], uses))

    def finish(self, summary, totals):
        if not self.enabled:
            return {}
        from tests.bench.v22_phase_consumption import review
        methods = {}
        self.report = review(self.public, summary["game"], self.steps, summary["last_prefix"], methods=methods)
        index = phase_events(self.report, self.pending, self.width)
        require(index["counts"]["phase"] == totals["phase_pending"], "Unmatched phase readings")
        result = dict(phase_consumption=index)
        if methods:
            from scripts.v22_read_health import match_methods
            result["read_methods"] = match_methods(methods, self.steps, summary)
        return result


def phase_batch(rows):
    reports = [row["health"].get("phase_consumption") for row in rows]
    if not any(reports):
        return {}
    for row, report in zip(rows, reports, strict=True):
        require(report and report["status"] == "verified" and report["counts"]["actions"] == row["health"]["actions"]
                and report["game"] == row["game"] and report["last_prefix"] == row["receipts"]["last_prefix"]
                and report["counts"]["phase"] == row["health"]["totals"].get("phase_pending", 0)
                and report["phase_prediction_gain"] is None and report["control_gain"] is None,
                "Missing phase audit or unsupported gain")
        events = report["events"]
        slots = [u["use"] for e in events for u in e["readers"]]
        observed = {u["use"] for e in events for u in e["readers"] if u["reuse"]}
        required = {use for rev in report["revisions"] for use in rev["reuses"]}
        require(len({e["root"] for e in events}) == len(events)
                and len(slots) == len(set(slots)) == report["counts"]["phase"]
                and required == observed and len(observed) == report["independent"]["applications"]
                and sum(any(u["reuse"] for u in e["readers"]) for e in events) == report["independent"]["events"],
                "Duplicate phase payment or reuse")
    combined = {field: dict(sum((Counter(r[field]) for r in reports), Counter()))
                for field in ("counts", "verdicts", "deletions", "independent")}
    return dict(phase_consumption=dict(**combined, phase_prediction_gain=None, control_gain=None))


class Review:
    def __init__(self, public, width):
        self.public, self.width = public, width
        self.observer = None
        self.settlements = Counter()
        self.phases = PhaseReview(public, width)
        self.relations = RelationReview(public, width)
        from scripts.v22_evidence_effects import EvidenceEffects
        self.evidence = EvidenceEffects(public, width)
        self.effects = []
        self.specialists = {}
        if self.evidence.enabled:
            from scripts.v22_goal_effects import GoalEffects
            from scripts.v22_reading_effects import ReadingEffects
            from scripts.v22_proof_effects import ProofEffects
            self.goals = GoalEffects(public, width)
            self.readings = ReadingEffects(public, width)
            self.proofs = ProofEffects(public, width)
            self.proofs.sources = getattr(self.relations, "sources", None)
            from scripts.v22_settled_effects import providers
            self.specialists = {section: module.Effects(public, width) for section, module in providers()}
            self.specialists["self_effects"].evidence = self.evidence
            construction = self.specialists["construct_effects"]
            construction.sources = self.proofs.sources
            # Share the already authenticated original count snapshot. Finish
            # its reader first, before incremental settlement closes the ledger.
            construction.on_count = self.specialists["incremental_effects"].on_count
            self.effects = [self.evidence, self.goals, self.readings, self.proofs, *self.specialists.values()]

    def check(self, event, decision, check, prior, data, ledger):
        if self.observer is None:
            self.observer = LiveHealth(self.public, None, data["game_id"], self.width, verify=True)
        measured = self.observer.consume(event, decision, prior, data)
        self.relations.check(event, decision, check, prior, data, ledger.rows[-1] if measured else None)
        difference = None
        if measured and measured["boundary"] == "continuous":
            difference = verify_foundation(prior, data, decision["adjacent_effect"], Counter(measured["counts"]),
                                           measured["details"]["foundation"], domain=decision.get("operational_domain"))
        for review in self.effects:
            if review is self.readings:
                review.check(event, decision, check, prior, data, ledger, difference=difference)
            elif review is self.specialists["self_effects"]:
                # The ordered path was independently reconstructed from raw
                # frames before this point. Never score it from a solver flag.
                verified = measured["details"].get("foundation") if measured else None
                review.check(event, decision, check, prior, data, ledger, verified=verified)
            else:
                review.check(event, decision, check, prior, data, ledger)
        if measured is None:
            return
        actual = ledger.rows[-1]
        counts = Counter(measured["counts"])
        detail = measured["details"]
        snapshot = detail["capacity"]["before_action"]
        if snapshot and snapshot.get("native") is not None:
            path = Path("learning/authority/issued")/(event["command_ref"]+".json")
            issued = json.loads(read_public_file(self.public, path)[0])
            native = snapshot["native"]
            require(issued["session"] == native["session"] and issued["issue"] >= native["sequence"],
                    "capacity reading after issue or from another kernel")
        require((actual["event"], actual["step"], actual["decision"], actual["boundary"]) ==
                (measured["event"], measured["step"], detail["decision"], measured["boundary"]),
                "different receipt or action")
        self.phases.check(actual, measured, decision)
        position = detail["role_recovery"]["position"]
        witness = {key: value for key, value in position.items() if key != "state"}
        require(identity(witness) == identity(actual.get("position_recovery", {})),
                "different position request, source or feedback")
        prefix = detail.get("prefix") or detail.get("promotion_prefix")
        if prefix:
            plan = check["adjacent_effect"]["control"]
            result = plan["windows"][0 if detail.get("promotion_prefix") else -1]
            require(plan["status"] == "checked" and plan["id"] == prefix["id"] and plan["step"] == prefix["step"]
                    and all(result[field] == prefix[field] for field in
                            ("missed", "complete", "references", "projected", "goal", "covered", "screen", "outside")),
                    "changed prefix obligation")
        if actual["boundary"] != "continuous":
            return
        prediction = actual["prediction"]
        for field, expected in (("actual", "actual"), ("final_predicted", "predicted"),
                                ("final_hits", "hits"), ("false_empty", "false_empty")):
            require(counts[field] == prediction[expected], "independent forecast mismatch "+field)
        require(counts["final_single_exact"]+counts["final_multi_exact"] == prediction["exact_nonempty"]
                and sum(actual["changes"]) == counts["phase_edits"] and counts["restored"] == actual["restored"],
                "independent step mismatch")
        verify_process_readings(detail, actual, check["adjacent_effect"], counts)
        ordered = check["adjacent_effect"]["ordered"]
        require((ordered["status"] == "scored") == bool(counts["ordered_known"])
                and (not counts["ordered_known"] or
                     (ordered["exact"] == bool(counts["ordered_exact"]) and
                      ordered["first_error"] == detail["order"]["first_error"])), "phase mismatch")
        claims = {item["supplier"]: (item["hit"], item["law"]) for item in detail["claims"]
                  if item["kind"] == "operational"}
        verified = {item["supplier"]: (item["hit"], item["law"])
                    for item in ledger.uses[-len(claims):]} if claims else {}
        require(len(claims) == len(actual["payments"]) and claims == verified, "changed object outcome")
        dispatch = decision.get("scoped_uses") or {}
        if "applications" in dispatch:
            payments = program_receipts(dispatch, decision, check, event, [prior, data])
            slots = {item["slot"]: item["hit"] for item in detail["programs"]}
            for use, payment in zip(dispatch["applications"], payments, strict=True):
                status = payment["status"]
                self.settlements[use["reader"]+"_"+status] += 1
                if use["reader"] in ("member", "endpoint") and use["role"] != "replaced":
                    require(status == ("supported" if slots[use["slot"]] else "refuted"), "changed program use")

    def finish(self, summary):
        require(self.observer is not None, "missing step stream")
        snapshot = self.observer.snapshot(final=True)
        totals = Counter(snapshot["totals"])
        require(snapshot["game"] == summary["game"] and snapshot["steps"] == summary["actions"]
                and all(totals[field] == summary["counts"].get(field, 0) for field in
                        ("continuous", "object_hits", "object_compared", "object_unknown", "restored")),
                "unreconciled live counters")
        verified = None
        if "native_traffic" in summary:
            require(totals["native_observed"] == totals["sealed"], "unobserved native snapshots")
            verified = verify_native(self.observer.sessions, summary["native_traffic"])
        phases = self.phases.finish(summary, totals)
        relations = self.relations.finish(summary, methods=phases.get("read_methods"))
        effects = {}
        if self.effects:
            self.proofs.phase_report = self.phases.report
            effects = dict(evidence=self.evidence.finish(summary), goal_effects=self.goals.finish(summary),
                           reading_effects=self.readings.finish(summary), **self.proofs.finish(summary))
            effects["construct_effects"] = self.specialists["construct_effects"].finish(summary)
            effects.update((key, module.finish(summary)) for key, module in self.specialists.items()
                           if key != "construct_effects")
        result = dict(version=VERSION, game=snapshot["game"], actions=snapshot["steps"], chain=snapshot["chain"],
                    totals=dict(totals), programs=dict(self.settlements), rates=live_rates(totals),
                    requests=snapshot["requests"], native=verified, capabilities=snapshot["capabilities"],
                    **phases, **relations, **effects)
        if self.effects:
            from scripts.v22_settled_effects import attempt
            attempt(result, require_complete=True)
        return result


def batch_health(rows, *, formal=False):
    require(len(set(row["game"] for row in rows)) == len(rows), "duplicate game")
    totals = Counter()
    programs = Counter()
    requests = Counter()
    per_game = {}
    for row in rows:
        health = row["health"]
        require(health["version"] == VERSION and health["game"] == row["game"] and
                health["actions"] == row["receipts"]["actions"], "wrong game health report")
        totals.update(health["totals"])
        programs.update(health["programs"])
        requests.update(health["requests"])
        per_game[row["game"]] = dict(chain=health["chain"], steps=health["actions"],
                                    multi=health["rates"].get("final_multi"), objects=health["rates"]["objects"],
                                    control=health["rates"]["control"])
    scores = live_rates(totals)
    relations = relation_batch(rows)
    from scripts.v22_settled_effects import batch
    effects, settled = batch(rows, formal=formal)
    extra = dict(relations.get("relations", {}).get("rates", {}), **settled)
    return dict(version=VERSION, games=per_game, totals=dict(totals), programs=dict(programs),
                rates=scores, requests=dict(requests), capabilities=coverage(scores, requests, expanded=True, reviewed=extra),
                independent_intervention_required=True, **phase_batch(rows), **relations, **effects)
