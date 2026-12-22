"""Rebuild click training membership without editing a public trajectory.

An intervention changes just one use. Its evidence is still available to
every other consumer and advances the clock. The per-command diagnostic
does not assume that a changed policy would have followed this trajectory.
"""
import argparse
import json
from functools import lru_cache
from pathlib import Path

from scripts.v14_public_prefix import continuous_history, public_blob
from scripts.v20_target_audit import load, require
from scripts.v21_generator_ledger import (check_projection, logical_ledger, projection_modifier, read_state)
from scripts.v21_operator_monitor import feedback, judge, review_forecasts
from scripts.v21_operator_projection import build, readings
from scripts.v21_operator_regulation import regulate
from scripts.v21_response_operator import OperatorAudit, Screen, encoded, forecast, settle
from tests.bench.v21_domain_matrix import capture, command, confirmed, digest, paired

MODES = ("recorded", "masked", "restored")


def semantic(value):
    """Prices vary between executions and do not train the chooser."""
    if isinstance(value, dict):
        return {k: semantic(v) for k, v in value.items()
                if k not in ("price", "elapsed_ns", "reduction_ns", "solve_ns", "restore_check_ns")}
    if isinstance(value, list):
        return [semantic(v) for v in value]
    return value


def needed_modifier(public, original):
    if not original:
        return None

    @lru_cache(maxsize=24)
    def blob(ref):
        return public_blob(public, ref)

    def get(ref):
        return json.loads(blob(ref))

    epoch = original["epoch"]
    ledger, invalid, live = read_state(get(epoch)["graph"], blob)
    require(live, "Frozen or terminal projection source")
    check_projection(original, epoch, ledger, invalid, get)
    if any(key.startswith("installed/") for key in ledger):
        return projection_modifier(logical_ledger(ledger), invalid, get)
    return None


def rebuild(rows, decision, trace, prediction, excluded, available):
    """An unchanged command has the same observed change target. Its
    distinguishing ports, representative, modifier and policy can differ.
    """
    arb = decision.get("task_arbitration") or {}
    reference = decision["operator_judgment"].get("projection")
    frozen = judge(rows, prediction)
    ports = readings(prediction)
    past = [r for r in rows[-5:] if r["command"][0] == prediction["command"][0]]
    require(bool(reference) == (len({r["changed"] for r in past}) > 1), "Changed pre-action opportunity")
    plan = None
    if reference:
        plan = build(past, ports, reference["epoch"], None, version=2)
        if plan["representative"] and available:
            plan = build(past, ports, reference["epoch"], available, version=2)
    frozen.update(ports=ports, projection=plan)
    frozen["regulation"] = regulate(rows, frozen)
    reviews = review_forecasts(rows, arb, prediction, trace, domain_excluded=excluded)
    if reviews:
        frozen["reviews"] = reviews
    comp = arb.get("comparison") or {}
    for name in ("operator_experiment", "motion_experiment"):
        if name in comp:
            key = command(comp[name]["without"]["action"])
            alt = forecast(trace[0], prediction["before"], trace[1], key, version=prediction["version"],
                           domain_excluded=excluded)
            if name == "operator_experiment":
                frozen.update(without=judge(rows, alt), without_operator=alt, unissued_outcome=None)
            else:
                frozen["without_motion"] = dict(prediction=alt, judgment=judge(rows, alt), unissued_outcome=None)
    return frozen


def compare_arm(raw, mode, excluded, prediction, result, status):
    require(raw["mode"] == mode and raw["mask"] == sorted(excluded), "Misbound evidence use")
    require(type(raw["freeze_ns"]) is int and raw["freeze_ns"] >= 0
            and type(raw["allocated"]) is int and raw["allocated"] >= 0, "Missing freeze cost")
    # The runner must reconstruct the source feature set even when it
    # supports newer mechanisms. Never relabel an old dispatch as current.
    release = raw["predicted"]["version"]
    legacy = release in (44, 45, 46) and 42 <= prediction["version"] <= release
    require((legacy or release == prediction["version"] and release in (49, 50))
            and encoded(dict(prediction, version=release)) == encoded(raw["predicted"])
            and encoded(status) == encoded(raw["verdict"]), "Independent domain replay differs")
    keys = ("version", "before", "command", "signal", "history", "conditioned")
    feedback_keys = (*keys, "event", "status", "changed", "edits", "quiet", "history_loss", "conditioned_loss")
    require(encoded({k: result[k] for k in keys}) == encoded(raw["judgment"])
            and encoded({k: result[k] for k in feedback_keys}) == encoded(raw["result"]),
            "Different historical signal, feedback or cost of error")


def simulate(public, limit, targets, replay, *, menu=None):
    source = capture(public)
    require((42 <= source["version"] <= 46 or source["version"] in (49, 50)) and targets and len(set(targets)) == len(targets),
            "Expected distinct actual click receipts in a compatible release")
    session = load(public / "learning/session.json")
    require(not session.get("frozen") and "withdraw_click_sequence" not in session,
            "Expected an unmasked active reference run")
    seen, rows, events = set(), {m: [] for m in MODES}, []
    audit = OperatorAudit()
    branch = stop = release = None
    for step, segment, event, prior, response, decision, check in confirmed(public, limit):
        if not decision:
            audit.reset(prior, response, event)
            for records in rows.values():
                records.clear()
            continue
        ref, before, action = event["event_id"], event["before_ref"], command(event["action"])
        require("operator_judgment" in decision, "Unobserved operator decision")
        actual = check["operator_judgment"]
        logged = next(replay, None)
        require(logged and (logged["game"], logged["version"], logged["event"], logged["before"])
                == (source["game"], source["version"], ref, before), "Different source or event in withdrawal")
        current = Screen(prior["frame"][-1])
        current.precedent = audit.precedent
        current.available_actions = prior.get('available_actions')
        trace = (audit.history, current)
        available = needed_modifier(public, actual.get("projection"))
        choices = menu(rows, event, prior, decision, trace, audit.monitor.deadlines) if menu and stop is None else None
        if choices and choices["stop"]:
            stop = step
        if choices and choices["diverged"]:
            branch = step
        forecasts, results, verdicts = {}, {}, {}
        for mode, raw in zip(MODES, logged["rows"], strict=True):
            if release is None:
                release = raw["predicted"]["version"]
            require(raw["predicted"]["version"] == release, "Mixed replay releases")
            excluded = seen if mode == "masked" else ()
            prediction = forecast(audit.history, before, current, action, version=source["version"],
                                  domain_excluded=excluded)
            frozen = rebuild(rows[mode], decision, trace, prediction, excluded, available)
            status = settle(prediction, event, prior, response)
            result = feedback(frozen, status, prior, response)
            compare_arm(raw, mode, excluded, prediction, result, status)
            if mode != "masked" or not seen:
                require(encoded(prediction) == encoded(decision["response_operator"]) and
                        encoded(result) == encoded(semantic(actual)), "Unrestored real dispatch or feedback")
            forecasts[mode], results[mode], verdicts[mode] = prediction, result, status
            if result["changed"] is None:
                rows[mode].clear()
            else:
                rows[mode].append(result)
        left, right = forecasts["masked"], forecasts["recorded"]
        difference = paired(left, right, verdicts["masked"], verdicts["recorded"])
        audit.verify(session, decision, check, event, prior, response)
        if menu:
            menu.consume(event, decision, check)
        events.append(dict(step=step, segment=segment, before=before, event=ref, command=action,
                           dispatch=event["dispatch"], response=event["response_blob"], excluded=sorted(seen),
                           comparison=choices, fixed_command_only=stop is not None or menu is None,
                           masked_domain=left.get("domain"), restored=digest(results["restored"]),
                           actual=results["recorded"], masked=results["masked"], **difference))
        if ref in targets:
            require(action[0] == 6 and continuous_history(event, prior, response), "Target outside click history")
            seen.add(ref)
    require(seen == set(targets) and next(replay, None) is None, "Missing target or extra replay")
    return dict(source=source, replay_version=release, targets=targets, events=events, first_branch=branch, stopped_at=stop,
                comparison="until_command_branch" if menu else "paid_commands_only")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--choices", action="store_true")
    parser.add_argument("public", type=Path)
    parser.add_argument("log", type=Path)
    parser.add_argument("limit", type=int)
    parser.add_argument("targets", nargs="+")
    args = parser.parse_args()
    menu = None
    if args.choices:
        from tests.bench.v21_domain_choices import CompareMenus
        menu = CompareMenus(args.public)
    with args.log.open() as f:
        print(json.dumps(simulate(args.public, args.limit, args.targets, map(json.loads, f), menu=menu)))


if __name__ == "__main__":
    main()
