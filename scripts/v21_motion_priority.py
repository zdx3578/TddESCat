"""Track the first real ranking reader after payment, independently of the control grant."""
from collections import Counter
from copy import copy

from scripts.v20_target_audit import require
from scripts.v21_control_service import REVISIT
from scripts.v21_metered_motion import EXCLUSIONS, PRIORITY_MASK
from scripts.v21_scoped_claims import adjudicate, digest


def check_session(execution, session):
    version = session.get("motion_priority_version", 0)
    require(type(version) is int and version in (0, 1) and
            (not version or (session.get("source_route_version") == 1
                             and session.get("motion_application_version") in (1, 2) and not session["frozen"])),
            "Changed motion priority protocol")
    if PRIORITY_MASK not in session and PRIORITY_MASK not in execution:
        return
    sequence = execution.get(PRIORITY_MASK)
    budget = execution.get("max_ordinary_actions")
    require(version and EXCLUSIONS.intersection(execution.keys() | session.keys()) == {PRIORITY_MASK}
            and type(budget) is int and budget > 0 and type(sequence) is int and 0 < sequence < 2**63
            and type(session.get(PRIORITY_MASK)) is int and sequence == session[PRIORITY_MASK]
            and not execution.get("frozen_evaluation"), "Changed motion priority exclusion")


def priority_read(offer, scoped, excluded):
    reader, payment = offer["question"], offer["return_receipt"]
    use = offer["control_use"]
    target = use["scope"]
    require(use["grant"] == payment["grant"] and use["mode"] == "adopt" and offer["control"]
            and offer["source"] == "spatial" and "metered_offer" in offer,
            "Motion service lacks a paid authorization")
    scope = digest(["control-service", reader, target])
    facts = scoped.history.get(scope, {})
    live, issued = [], []
    for uid, fact in facts.items():
        require(uid == fact["id"] and fact["question"] == fact["reader"] == reader and fact["scope"] == scope
                and fact["purpose"] == "control", "Foreign motion priority source")
        retained = uid not in scoped.removed
        record = dict(id=uid, sequence=fact["sequence"], event=fact["event"], retained=retained)
        applied = scoped.motion_applications.get(fact["event"])
        if applied and applied["control"] == uid and applied.get("supports"):
            supports = applied["supports"]
            require(applied["separate"] and applied["control_eligible"] and applied["control_outcome"] == "supported"
                    and set(supports) == {x["id"] for x in applied["results"] if x["status"] == "supported" and x["eligible"]}
                    and applied["selected"] == supports[0] and len(set(supports)) == len(supports) == 2,
                    "Unverified motion priority alternatives")
            available = [i for i in supports if i not in scoped.removed] if retained else []
            require(not retained or available, "Control service has no complete proof")
            record.update(available=available, read=available[0] if available else None)
        issued.append(record)
        if retained:
            live.append(fact)
    issued.sort(key=lambda row: (row["sequence"], row["id"]))
    status = adjudicate(live)["judgment"]["status"] if issued else "fresh"
    withheld = False
    if status == "supported" and len(live) == len(issued) == 1 and issued[0]["sequence"] == excluded:
        fact, = live
        application = scoped.motion_applications.get(fact["event"])
        withheld = bool(application and application["control"] == fact["id"] and application["control_eligible"]
                        and application["control_outcome"] == "supported" and application["question"] == reader
                        and application["scope"] == target and application["grant"] == use["grant"]
                        and application["request"] == payment["request"]
                        and application["resolution"] == payment["resolution"]
                        and application["event"] == fact["event"])
    return dict(reader=reader, target=target, scope=scope, payment=payment, issued=issued,
                status=status, withheld=withheld, first=not issued or withheld)


def priority_view(previous, decision):
    """Hide exactly the requested priority during this round, never erase a past dispatch."""
    masks = {(r["reader"], r["target"]) for r in decision.get("motion_priority", ()) if r["withheld"]}
    if not masks:
        return previous
    require(len(masks) == 1 and masks <= previous.metered_dispatches, "Invalid priority intervention")
    trial = copy(previous)
    trial.metered_dispatches = previous.metered_dispatches - masks
    return trial


def compare(arb, previous, continued, key):
    """Only the first-use scheduling read is varied. All candidates, payments and rights stay fixed."""
    from scripts.v21_source_routes import command, domain
    from scripts.v21_permutation_routes import replay

    offers = [p for p in arb["candidates"] if p["ready"]]

    def rank(state, recorded):
        ready, active, trial = domain(arb, offers, state, continued)
        source = arb.get("source_replay") or {}
        ranking = replay(trial, offers, ready, active, "actual", observed=source.get("actual") if recorded else None,
                         require_new_visit=not recorded)
        return dict(branches=trial["branch_continuations"], eligible=ranking["eligible"], choice=ranking["choice"])

    actual = rank(previous, True)
    require(actual == dict(branches=arb["branch_continuations"], eligible=sorted(arb["ranking_ready"]),
                           choice=command(arb["choice"])), "Motion priority baseline differs from dispatch")
    altered = copy(previous)
    altered.metered_dispatches = previous.metered_dispatches ^ {key}
    alternative = rank(altered, False)
    require(rank(previous, True) == actual, "Priority intervention changed the sealed round")
    return dict(actual=actual, alternative=alternative,
                changed_branches=actual["branches"] != alternative["branches"],
                changed_candidates=actual["eligible"] != alternative["eligible"],
                changed_reader=(None if alternative["choice"] is None else
                                actual["choice"]["question"] != alternative["choice"]["question"]),
                changed_command=(None if alternative["choice"] is None else
                                 actual["choice"]["action"] != alternative["choice"]["action"]))


class MotionPriorities:
    def __init__(self, session, scoped):
        self.version = session.get("motion_priority_version", 0)
        self.excluded = session.get(PRIORITY_MASK)
        self.scoped = scoped
        self.receipts = []

    def observe(self, event, decision, prediction, previous, continued):
        arb = decision["task_arbitration"]
        r = {}
        for p in arb["candidates"]:
            if not (p["ready"] and p["reason"] == REVISIT and "return_receipt" in p):
                continue
            key = p["question"], p["control_use"]["scope"]
            row = priority_read(p, self.scoped, self.excluded)
            require(r.setdefault(key, row) == row, "Motion priority aliases differ")
        expected = [r[k] for k in sorted(r)]
        if self.version:
            require(("motion_priority" in decision) == bool(expected)
                    and digest(decision.get("motion_priority", [])) == digest(expected),
                    "Missing or changed motion priority evidence")
            sources = {s["event"] for row in expected for s in row["issued"]}
            require(sources <= set((prediction or {}).get("event_reads", ())), "Missing priority reader roots")
        else:
            require("motion_priority" not in decision, "Unregistered motion priority evidence")
        for key, row in r.items():
            require(all(f["sequence"] < event["sequence"] and f["event"] != event["event_id"]
                        for f in row["issued"]), "Motion priority read a future dispatch")
            require(bool(row["issued"]) == (key in previous.metered_dispatches), "Motion priority lacks a primary service")
        effective = priority_view(previous, decision)
        for key, row in sorted(r.items()):
            used = key[0] in arb["branch_continuations"]
            selected = key[0] == arb["choice"]["question"]
            entry = dict(event=event["event_id"], sequence=event["sequence"], **row, continued=used, primary=selected)
            if row["status"] == "supported" and len(row["issued"]) == 1:
                entry["comparison"] = compare(arb, effective, continued, key)
            self.receipts.append(entry)

    def report(self):
        totals = Counter()
        for r in self.receipts:
            totals[r["status"]] += 1
            for original in r["issued"]:
                if "read" in original:
                    app = self.scoped.motion_applications[original["event"]]
                    totals["checked_supports"] += 1
                    totals["read_replacements"] += int(original["read"] is not None
                                                       and original["read"] != app["selected"])
            if r["withheld"]:
                totals["withheld"] += 1
            if comparison := r.get("comparison"):
                totals["compared"] += 1
                for k in ("changed_branches", "changed_candidates", "changed_reader", "changed_command"):
                    if comparison[k] is not None:
                        totals[k] += int(comparison[k])
                totals["unknown_alternative"] += int(comparison["changed_command"] is None)
        return dict(version=self.version, counts=dict(totals), receipts=self.receipts)
