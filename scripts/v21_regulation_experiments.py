"""Independently price transfer of a prior forecast to the next paid command."""

from collections import Counter, deque
from fractions import Fraction
import json

from scripts.v21_scoped_claims import digest


def require(test, message):
    if not test:
        raise ValueError("Regulation experiment " + message)


def check_exclusion(execution, session):
    from scripts.v21_metered_motion import EXCLUSIONS
    key = "withhold_regulation_sequence"
    if key not in session and key not in execution:
        return
    budget = execution.get("max_ordinary_actions")
    target = execution.get(key)
    require(EXCLUSIONS.intersection(execution.keys() | session.keys()) == {key}
            and type(budget) is int and budget > 0 and type(target) is int and 0 < target < 2**63
            and type(session.get(key)) is int and session[key] == target and session.get("frozen") is False
            and not execution.get("frozen_evaluation") and session.get("regulation_experiment_version") == 1,
            "invalid exclusion")


def same(a, b):
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def research(previous, before, observation, group, history, *, prefix=(), blocked=()):
    def empty(reason, event=None):
        return dict(status=reason, previous=event, probe=None)

    if not previous or previous["event"] != before:
        return empty("no_feedback")
    measured = {r["scope"]: r for r in history if r and r["outcome"] in ("alternative","reference","tie")}
    prior = [(previous,group), *list(reversed(prefix))[:4]]
    seen = set()
    deferred = None
    for old, origin in prior:
        plan = old.get("regulation") or {}
        if plan.get("reason") != "revised" or not old.get("regulation_result"):
            continue
        ref = old["event"]
        if origin is None:
            deferred = deferred or empty("unknown_group", ref)
            continue
        if origin in seen:
            continue
        seen.add(origin)
        command = old["command"]
        code, x, y = command
        if code not in range(1,7) or code not in observation["available_actions"]:
            deferred = deferred or empty("unavailable", ref)
            continue
        action = {"id": code}
        if code == 6:
            frame = observation["frame"][-1]
            if not 0 <= y < len(frame) or not 0 <= x < len(frame[y]):
                deferred = deferred or empty("unavailable", ref)
                continue
            action.update(x=x, y=y)
        else:
            require(x == y == -1, "primitive has coordinates")
        if action in blocked:
            deferred = deferred or empty("awaiting_independence", ref)
            continue
        policy = plan["policy"]
        base, alternative = (plan["rates"][k] for k in ("reference",policy))
        for r in (base, alternative):
            require(r and 0 <= r["changes"] <= r["observations"] and r["observations"] > 0, "invalid rate")
        p, q = (Fraction(r["changes"],r["observations"]) for r in (base, alternative))
        require(p != q, "equivalent rates")
        scope = digest(["regulation", [command, old["signal"], plan["reference"], policy, 1 if q > p else -1]])
        if scope in measured:
            row = measured[scope]
            status = {"alternative":"retained", "reference":"suspended", "tie":"tied"}[row["outcome"]]
            deferred = deferred or empty(status, row["event"])
            continue
        probe = dict(before=before, source=ref, group=origin, action=action, scope=scope, signal=old["signal"],
                     reference=plan["reference"], policy=policy, base=base, alternative=alternative)
        return dict(status="offered", previous=None, probe=probe)
    return deferred or empty("no_revision")


def paid_test(probe, question, event, group, changed):
    require(event["before_ref"] == probe["before"] and probe["group"] and event["action"] == probe["action"]
            and event["event_id"] not in (probe["source"], probe["group"], probe["before"]), "different action or evidence root")

    def loss(r):
        if changed is None:
            return None
        return dict(numerator=(r["changes"]-int(changed)*r["observations"])**2, denominator=r["observations"]**2)

    a, b = loss(probe["base"]), loss(probe["alternative"])
    if group is None or changed is None:
        outcome = "unread"
    elif group != event["event_id"]:
        outcome = "dependent"
    else:
        delta = a["numerator"]*b["denominator"] - b["numerator"]*a["denominator"]
        outcome = "alternative" if delta > 0 else "reference" if delta < 0 else "tie"
    return dict(question=question, scope=probe["scope"], before=probe["before"], source=probe["source"], event=event["event_id"],
                group=group, changed=changed, base=a, alternative=b, outcome=outcome)


def verify_answer(c, event, check, prediction):
    probe = c["regulation_probe"]
    require(c["reason"] == "test_regulated_change" and not c["queries"] and "control_use" not in c
            and c["action"] == event["action"] and c["before_ref"] == event["before_ref"]
            and prediction["predicted_values"].get("question-"+c["question"]) == c
            and {probe["before"],probe["source"],probe["group"]} <= set(prediction["event_reads"]), "unsealed comparison")
    measured = check["response_operator"]["changed"]
    result = paid_test(probe, c["question"], event, check["coverage"]["confirmation_group"],
                       None if measured is None else bool(measured))
    require(same(result, check.get("regulation_test")), "different paid loss")
    return {"unread": ("pending","regulation_unread"), "dependent": ("pending","regulation_training_group")}.get(
        result["outcome"], ("resolved","regulation_compared"))


class RegulationAudit:
    def __init__(self):
        self.group = None
        self.past = deque(maxlen=5)
        self.prefix = deque(maxlen=4)
        self.counts = Counter()

    def verify(self, session, decision, check, event, observation, previous, active):
        version = session.get("regulation_experiment_version",0)
        require(type(version) is int and version in (0,1) and (
            not version or session.get("source_route_version") == 1 and session.get("unclaimed_version") in (3, 4, 5, 6, 7, 8, 9)
            and not session.get("frozen")) and type(decision.get("regulation_experiment_version",0)) is int
            and decision.get("regulation_experiment_version",0) == version, "protocol mismatch")
        arb = decision.get("task_arbitration") or {}
        def related(row):
            return "regulation_probe" in row or row.get("reason") == "test_regulated_change"
        offers = [p for p in arb.get("candidates",()) if related(p)]
        contracts = [c for c in decision.get("question_contracts",()) if related(c)]
        enabled = bool(active and version and "isolated_probe" not in decision)
        require(("regulation_research" in decision) == enabled, "missing or unexpected research decision")
        if not previous or previous["event"] != event["before_ref"]:
            self.past.clear()
            self.prefix.clear()
        repeats = [p["action"] for p in arb.get("candidates",()) if p["source"] == "repeat_confirmation"]
        study = research(previous, event["before_ref"], observation, self.group, self.past,
                         prefix=self.prefix, blocked=repeats) if enabled else None
        excluded = session.get("withhold_regulation_sequence")
        if study and study["probe"] and excluded is not None and event["sequence"] == excluded:
            study = dict(status="withheld", previous=study["probe"]["source"], probe=None)
        require(same(decision.get("regulation_research"), study), "changed earlier prediction or opportunity")
        probe = study and study["probe"]
        require(len(offers) == int(bool(probe)), "omitted or invented offer")
        paid = False
        group = (check.get("coverage") or {}).get("confirmation_group")
        if study:
            self.counts[study["status"]] += 1
        if probe:
            p = offers[0]
            q = digest(["effect_discrimination", ["regulation", probe["scope"], probe["source"]]])
            require(p["question"] == q and p["action"] == probe["action"] and p["subject"] == [probe["scope"]]
                    and p["source"] == "effect_discrimination" and p["reason"] == "test_regulated_change"
                    and p["ready"] and not p["control"] and "control_use" not in p and same(p["regulation_probe"],probe),
                    "wrong question, action or authority")
            paid = event["action"] == probe["action"]
            ranked, chosen = q in arb["ranking_ready"], q == arb["choice"]["question"]
            require(paid == (q in arb["served"]) and (not chosen or ranked and paid)
                    and (q in arb["ready"]) == (ranked or paid), "lost read or promoted a companion")
            source = [r for r in arb["source_replay"]["contrasts"] if r["source"] == "regulation"]
            require(len(source) == 1, "missing pre-eligibility removal")
            self.counts["ranked"] += ranked
            self.counts["chosen"] += chosen
            self.counts["companion"] += paid and not ranked
            for field in ("changed_candidates", "changed_question", "changed_command"):
                self.counts[field] += source[0][field]
        require(len(contracts) == int(paid) and ("regulation_test" in check) == paid, "unpaid outcome")
        result = None
        if paid:
            require(contracts[0]["question"] == q and same(contracts[0]["regulation_probe"], probe),
                    "different experiment contract")
            observed = check["operator_judgment"]["changed"]
            result = paid_test(probe, q, event, group, observed)
            require(same(check["regulation_test"], result), "outcome changed")
            self.counts[result["outcome"]] += 1
        if enabled:
            if previous:
                self.prefix.append((previous,self.group))
            self.past.append(result)
            self.group = group
        else:
            self.past.clear()
            self.prefix.clear()
            self.group = None
