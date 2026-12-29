"""Count independent checks, queue promotions and actual followups per sealed launch."""
from collections import Counter
from hashlib import sha256
import json

from scripts.v19_reflection_audit import reflection_report, require
from scripts.v21_collect import save

VERSION = 2


def outcome_summary(audit, *, outcomes=True):
    """A moved ticket without a subsequent physical reply has no execution credit."""
    n = audit["ordinary"]
    windows = audit["windows"]
    keys = [f"window/{i}/{min(i+4, n)}" for i in range(1, n+1, 5)]
    require([f'window/{w["start"]}/{w["end"]}' for w in windows] == keys
            and all(w["tail"] is (w["end"]-w["start"] < 4) for w in windows), "Missing five-step or tail check")
    delivery = audit["review_delivery"]
    consumers = {}
    if "consumer_reads" in delivery:
        seen = Counter(r["reader"] for r in delivery["consumer_reads"])
        require(set(seen) <= {"owner_followup", "reset_boundary"}, "Unrecognized checkpoint or boundary reader")
        consumers["consumer_reads"] = dict(seen)
    focus = {r["window"]: r for r in audit["computation_windows"]}
    require(len(focus) == len(audit["computation_windows"]) and focus.keys() <= set(keys),
            "Repeated or foreign computation window")
    reasons, replies = Counter(), Counter()
    followups = delivery.get("followups")
    require((followups is not None) == outcomes, "Unbound review outcome contract")
    completed = {}
    for hit in delivery["triggered"]:
        key = hit["manifest"]
        require(key not in completed, "Repeated window recheck")
        completed[key] = hit
        replies[hit["disposition"]] += 1
    advanced = sum(item["moved_forward"] for item in completed.values())
    if outcomes:
        seen = set()
        for follow in followups:
            key = follow["window"]
            if follow["status"] == "window_superseded":
                continue
            require(key in focus and key not in seen and focus[key]["selected"] == follow["selected"],
                    "Window recheck changed selected work")
            seen.add(key)
            reasons[follow["reason"]] += 1
            hit = completed.get(follow["manifest"])
            # A window without a rotating target has no recommendation to
            # recheck. Preserve None (inapplicable), False (pending/closed)
            # and True (physical reply) as three distinct outcomes.
            requested = follow["selected"] is not None
            if not requested:
                require(follow["status"] == "not_requested" and follow["reason"] in
                        ("unchanged_focus", "no_rotating_target") and follow["attempt"] is None
                        and "disposition" not in follow and hit is None, "Unrequested physical recheck")
            else:
                require(follow["status"] != "not_requested" and follow["reason"] in ("advanced", "already_next"),
                        "Selected recheck without a route")
            require((hit is not None) == (follow["status"] == "rechecked")
                    and "subsequent_recheck" in focus[key]
                    and focus[key]["subsequent_recheck"] is ((hit is not None) if requested else None),
                    "Recommendation lost its physical recheck")
            if hit is not None:
                require((hit["obligation"], hit["attempt"], hit["disposition"], hit["moved_forward"]) ==
                        (follow["selected"], follow["attempt"], follow["disposition"], follow["reason"] == "advanced"),
                        "Window review changed completion or advancement")
        require(seen == focus.keys() and delivery["advanced_rechecks"] == advanced
                and len(completed) == sum(f["status"] == "rechecked" for f in followups)
                and delivery["outcome_counts"] == Counter(f["status"] for f in followups),
                "Missing review outcomes")
    results = Counter()
    for w in windows:
        results.update(w["terminal_residuals"])
    require(results["due"] == 3*n == sum(results[k] for k in ("verified", "violated", "inconclusive")),
            "Residual review coverage changed")
    return dict(actions=n, windows=len(keys), tails=sum(w["tail"] for w in windows),
                computed=len(focus), missing_windows=[k for k in keys if k not in focus],
                recommendations=sum(r["selected"] is not None for r in focus.values()),
                outcomes=delivery.get("outcome_counts"), reasons=dict(reasons) if outcomes else None,
                physical_rechecks=len(completed), advanced_rechecks=advanced, disposition=dict(replies),
                residuals=dict(results), attempts=delivery["attempts"], replies=delivery["completions"],
                effective=delivery["dispositions"].get("effective", 0), first_reads=delivery["first_reads"],
                unread=len(delivery["unread"]), active_unread=len(delivery["currently_unread"]),
                unread_reset_dispatches=len(delivery["unread_reset_dispatches"]),
                peak_outstanding=audit["backlog"]["peak_outstanding"],
                terminal_pending=len(audit["backlog"]["pending"]), continuous=audit["continuous"],
                structural=audit["structural"], rechecked=audit["rechecked"], status=audit["status"],
                sampling_reliable=audit["sampling"]["reliable"], on_duty=audit["service"]["on_duty"], **consumers)


def bind_read_methods(audit, health, receipts):
    from scripts.v22_health import identity
    from scripts.v22_read_health import method_counts
    require(health and "read_methods" in health, "Missing independent read method replay")
    methods = health["read_methods"]
    require(methods["game"] == receipts["game"] and len(methods["events"]) == receipts["actions"]
            and methods["last_prefix"] == receipts["last_prefix"]
            and method_counts(methods) == methods["populations"], "Wrong read method receipt chain")
    original = {k: v for k, v in methods.items() if k not in ("last_prefix", "populations")}
    require(identity(original) == audit.get("read_generation_health"), "Different read method consumers or prices")


def review(public, checks, seal, receipts, output, *, health=None):
    audit = reflection_report(public, checks/"verify-diagnostic.json")
    game = public.parent.parent if public.parent.name == "transport-retry" else public.parent
    require(audit["implementation"] == seal["commit"] and audit["ordinary"] == receipts["actions"]
            and game.name == receipts["game"], "Review used a different public prefix")
    if seal.get("read_health_version") == 1:
        bind_read_methods(audit, health, receipts)
    version = seal.get("review_verification")
    require(version is None or type(version) is int and version in (1, VERSION), "Unknown independent review version")
    result = outcome_summary(audit, outcomes=version is not None)
    if version == VERSION:
        from scripts.v22_window_effects import routes
        audit["window_controls"] = routes(public, audit["windows"])
        result["controls"] = audit["window_controls"]["counts"]
        if seal.get("effect_review_version") is not None:
            require(seal["effect_review_version"] == 1 and health, "Unknown feedback verification protocol")
            from scripts.v22_feedback_effects import feedback_effects
            from scripts.v22_settled_effects import diagnostic
            audit["feedback_effects"] = feedback_effects(
                public, audit["windows"], ordinary=audit["ordinary"], controls=audit["window_controls"],
                delivery=audit["review_delivery"], require_gate=True)
            result["feedback_effects"] = diagnostic(audit["feedback_effects"], health)
    save(output, audit)
    return dict(result, terminal=audit["terminal_sha256"], chain=audit["receipt_chain_sha256"],
                ledger=audit["ledger_sha256"], sampler=audit["sampler_sha256"],
                recheck=audit["recheck_version"], report=sha256(json.dumps(audit, sort_keys=True, allow_nan=False).encode()).hexdigest())


def aggregate(rows):
    counts = Counter()
    consumers = Counter()
    outcomes, statuses, controls = Counter(), Counter(), Counter()
    for row in rows:
        statuses[row["status"]] += 1
        counts.update({k: row[k] for k in ("actions", "windows", "tails", "computed", "recommendations",
                                           "physical_rechecks", "advanced_rechecks", "attempts", "replies",
                                           "effective", "first_reads", "unread", "active_unread", "unread_reset_dispatches",
                                           "terminal_pending")})
        counts["missing_windows"] += len(row["missing_windows"])
        if "controls" in row:
            controls.update(row["controls"])
        if "consumer_reads" in row:
            consumers.update(row["consumer_reads"])
        if row["outcomes"] is not None:
            outcomes.update(row["outcomes"])
    extra = dict(controls=dict(controls)) if controls else {}
    if consumers:
        extra["consumer_reads"] = dict(consumers)
    return dict(games=len(rows), counts=dict(counts), outcomes=dict(outcomes), statuses=dict(statuses), **extra)
