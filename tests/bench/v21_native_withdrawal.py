"""Compare three sealed native runs with a single-use withdrawal on a paid prefix.

The reference replay is rechecked from Julia rows, never from a supplied
conclusion. A command sent by another session is a separate measurement.
It cannot fill the counterfactual outcome of the reference session.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import tomllib

from scripts.v14_public_prefix import continuous_history
from scripts.v14_public_validation import checked_capture
from scripts.v20_target_audit import load, require
from tests.bench.v21_domain_choices import CompareMenus
from tests.bench.v21_domain_matrix import command, confirmed, digest
from tests.bench.v21_domain_withdrawal import semantic, simulate

MASK = "withdraw_click_sequence"
ROLES = ("recorded", "masked", "restored")
SERVICE = ("service", "vote_domain", "scope", "question", "command")


def invariant(build, session, config, role, target):
    """Strip only the authorized intervention and the digest it changes."""
    expected = target if role == "masked" else None
    # Normal launches omit an empty overrides object. A masked launch
    # must still carry its setting in all three independent records.
    overrides = build.get("diagnostic_overrides", {})
    require(isinstance(overrides, dict), "Malformed native overrides")
    for values in (overrides, session, config["execution"]):
        require("withdraw_scoped_use" not in values, "Concurrent scoped intervention")
        require((MASK not in values if expected is None else
                 type(values.get(MASK)) is int and values[MASK] == expected), "Wrong native intervention")
    require(session["frozen"] is False and session["response_operator_version"] >= 44,
            "Ineligible session for single-use withdrawal")

    def unmasked(data):
        return {k: v for k, v in data.items() if k != MASK}

    base = {k: v for k, v in build.items() if k != "case_sha256"}
    environment = config["environment"].copy()
    port = re.fullmatch(r"http://127[.]0[.]0[.]1:([0-9]+)", environment["base_url"])
    require(port and 1 <= int(port[1]) <= 65535, "Unexpected native endpoint")
    environment["base_url"] = "http://127.0.0.1"
    return dict(build=dict(base, diagnostic_overrides=unmasked(overrides)), session=unmasked(session),
                config=dict(config, environment=environment, execution=unmasked(config["execution"])))


def normalize(value, keys):
    """Rebind confirmed event ids only. Never ignore an unmatched identifier."""
    if isinstance(value, str):
        return keys.get(value, value)
    if isinstance(value, dict):
        return {k: normalize(v, keys) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [normalize(v, keys) for v in value]
    return value


def judgment(value, keys):
    item = semantic(normalize(value, keys))
    if item.get("projection"):
        # This is the content hash of a run-specific checkpoint. Each is
        # independently verified and preserved verbatim in the run ledger.
        item["projection"].pop("epoch")
    return digest(item)


def observed(before, after):
    """Every intermediate frame contributes, even if the final image returns."""
    previous = before["frame"][-1]
    changes = []
    for frame in after["frame"]:
        same_shape = len(frame) == len(previous) and all(len(a) == len(b) for a, b in zip(frame, previous))
        changes.append(sum(x != y for a, b in zip(frame, previous) for x, y in zip(a, b)) if same_shape else None)
        previous = frame
    return dict(phase_edits=changes, returned=previous == before["frame"][-1],
                state=after["state"], levels=after["levels_completed"])


def probe_signature(probes, keys):
    return sorted(digest(normalize(p, keys)) for p in probes)


def ballot(arb, keys):
    comparison = arb["comparison"]
    choice = arb["choice"]
    active = set(arb["ranking_ready"])
    eligible = [p for p in arb["candidates"] if p["ready"] and p["question"] in active]
    require(choice in eligible and active == {c["question"] for c in eligible}, "Inconsistent native vote domain")
    probes = [dict(question=p["question"], action=command(p["action"]), ready=p["ready"],
                   proof=p["operator_probe"]) for p in arb["candidates"] if "operator_probe" in p]
    # Compare the full question and scope, not just the primitive or point.
    return dict(service=arb["service_index"], vote_domain=digest(sorted(active)),
                scope=comparison["scope"], question=choice["question"], command=command(choice["action"]),
                reopened=(comparison.get("operator_experiment") or {}).get("reopened", []),
                ready=len(active), voted_by_action=dict(Counter(p["action"]["id"] for p in eligible)),
                candidates=len(arb["candidates"]), probes=probe_signature(probes, keys),
                probe_sources=[p["proof"].get("source") for p in probes], source=choice["source"], reason=choice["reason"])


def capture_run(directory, role, target):
    verified = checked_capture(directory)
    summary, public = verified["summary"], verified["public"]
    build, origin = summary["build"], summary["origin"]
    session = load(public / "learning/session.json")
    require(origin["status"] == "verified_bounded_launch" and summary["source_unchanged"]
            and (summary["WIN"] or summary["actual_actions"] == build["ordinary_action_budget"]),
            "Missing completed, verified native launch")
    contract = invariant(build, session, tomllib.loads((public / "agent.toml").read_text()), role, target)
    contract["game"] = load(public / "arc-source.json")
    keys, groups, events, prefix, intervention = {}, {}, [], None, None
    receipts = iter(verified["receipts"])
    for i, seg, event, prior, after, decision, check in confirmed(public, float("inf")):
        receipt = next(receipts, None)
        ref, seq = event["event_id"], event["sequence"]
        require(receipt and receipt["event"] == ref and receipt["response_sha256"] == event["response_blob"]
                and ref not in keys, "Missing or detached original receipt")
        keys[ref] = seq
        # UUIDs differ between launches. Retain their equality partition.
        group = groups.setdefault(after["guid"], len(groups))
        visible = digest(dict(after, guid=group))
        previous, prefix = prefix, digest((prefix, seq, visible))
        if seq == target:
            require(decision and event["action"]["id"] == 6 and continuous_history(event, prior, after),
                    "Withdrawal must identify a continuous, confirmed click")
            intervention = ref
        if not decision:
            continue
        arb = ballot(decision["task_arbitration"], keys)
        require(arb["command"] == command(event["action"]), "Unissued comparison winner")
        pred, result = decision["response_operator"], check["operator_judgment"]
        evidence = dict(prediction=digest(normalize(pred, keys)), judgment=judgment(result, keys),
                        status=check["response_operator"]["status"], signal=result["signal"],
                        domain=(pred.get("domain") or {}).get("reason"), epoch=(result.get("projection") or {}).get("epoch"))
        rates = {k: (result.get(k) or {}).get("price") for k in ("projection", "regulation")}
        events.append(dict(step=i, segment=seg, seq=seq, event=ref, before=event["before_ref"],
                           dispatch=event["dispatch"], response=receipt["response_sha256"],
                           group=event["intervention_group"], visible_prefix=previous,
                           visible=visible, available=prior["available_actions"], ballot=arb,
                           outcome=observed(prior, after), score=check["response_operator"].get("score"),
                           evidence=evidence,
                           cost=dict(round_trip_seconds=check["round_trip_seconds"], **rates)))
    require(next(receipts, None) is None and intervention and len(events) == summary["actual_actions"],
            "Incomplete paid native history")
    cost = summary["cost"]
    identity = dict(commit=build["git_commit"], case=build["case_sha256"], solver=build["solver_sources"],
                    session=digest(session), root=str(directory.resolve()), chain=origin["receipt_chain_sha256"],
                    game=summary["game_id"], target=intervention, version=session["response_operator_version"],
                    actions=len(events), levels=events[-1]["outcome"]["levels"], win=summary["WIN"],
                    cost={k: cost[k] for k in ("cold_capture_through_close_seconds", "solver_usage", "stored_public_bytes")})
    return dict(contract=contract, public=public, keys=keys, identity=identity, events=events)


def paired_scope(actual, alternate):
    changes = [name for name in ("seq", "segment", "visible_prefix", "available")
               if actual[name] != alternate[name]]
    changes.extend(name for name in SERVICE if actual["ballot"][name] != alternate["ballot"][name])
    return changes


def replay_errors(arm, expected, keys):
    """A distinct service task stops the comparison even on identical pixels."""
    errors = []
    menu = expected.get("comparison") or {}
    if "masked" not in menu:
        return ["no_comparison"]
    proposed = dict(menu["masked"], service=menu["service"])
    for k in (*SERVICE, "reopened"):
        if proposed[k] != arm["ballot"][k]:
            errors.append(k)
    if probe_signature(proposed["probes"], keys) != arm["ballot"]["probes"]:
        errors.append("probes")
    if arm["ballot"]["command"] == expected["command"]:
        # A different native command has no paid counterpart on this
        # prefix. A separate run's response never enters this comparison.
        if arm["evidence"]["judgment"] != judgment(expected["masked"], keys):
            errors.append("judgment")
        if arm["evidence"]["status"] != expected["without"]:
            errors.append("settlement")
    return errors


def windows(events):
    for start in range(0, len(events), 5):
        block = events[start:start+5]
        status = Counter(e["evidence"]["status"] for e in block)
        refuted = [e["event"] for e in block if e["evidence"]["status"] == "refuted"]
        yield dict(start=start+1, end=block[-1]["step"], tail=len(block) < 5,
                   commands=[e["ballot"]["command"] for e in block], status=dict(status), refuted=refuted,
                   actions_reopened=sum(bool(e["ballot"]["reopened"]) for e in block),
                   round_trip_seconds=sum(e["cost"]["round_trip_seconds"] for e in block))


def joined(runs, replay):
    baseline, masked, restored = (runs[k] for k in ROLES)
    require(len({r["identity"]["chain"] for r in runs.values()}) == 3, "Reused native payment chain")
    require(all(digest(r["contract"]) == digest(baseline["contract"]) for r in runs.values()),
            "Uncontrolled launch, build, game or configuration")
    require(replay["targets"] == [baseline["identity"]["target"]], "Wrong reference target")
    require(all(baseline["keys"][replay["targets"][0]] == r["keys"][r["identity"]["target"]]
                for r in runs.values()), "Unaligned click")
    alternative = masked["events"]
    report, first = [], {}
    restoration = []
    target = baseline["identity"]["target"]
    paid = False
    for row, expected in zip(baseline["events"], replay["events"], strict=True):
        step = row["step"]
        require((row["event"], step, row["ballot"]["command"], row["response"], row["dispatch"])
                == (expected["event"], expected["step"], expected["command"], expected["response"],
                    expected["dispatch"]), "Replay detached from reference payment")
        if step > len(restored["events"]):
            mismatches = ["missing"]
        else:
            back = restored["events"][step-1]
            mismatches = paired_scope(row, back)
            mismatches.extend(k for k in ("reopened", "probes") if row["ballot"][k] != back["ballot"][k])
            mismatches.extend(k for k in ("prediction", "judgment", "status")
                              if row["evidence"][k] != back["evidence"][k])
            if row["visible"] != back["visible"]:
                mismatches.append("response")
        if mismatches:
            first.setdefault("restoration", step)
        restoration.append(dict(step=step, differences=mismatches))
        if "stop" in first:
            continue
        if step > len(alternative):
            first["stop"] = first["no_successor"] = step
            continue
        other = alternative[step-1]
        changes = paired_scope(row, other)
        errors = replay_errors(other, expected, baseline["keys"])
        different_obs = row["visible"] != other["visible"]
        differences = [k for k in ("prediction", "judgment", "status")
                       if row["evidence"][k] != other["evidence"][k]]
        if not paid:
            require(not (changes or errors or different_obs or differences or expected["excluded"]),
                    "Intervention changed the prefix before use")
        else:
            require(expected["excluded"] == [target], "Withdrawal lost its exact witness")
        for key in ("probes", "reopened"):
            if row["ballot"][key] != other["ballot"][key]:
                first.setdefault(key, step)
        if row["ballot"]["candidates"] != other["ballot"]["candidates"]:
            first.setdefault("candidate_count", step)
        if errors:
            first.setdefault("replay_mismatch", step)
        for key in changes + differences:
            first.setdefault(key, step)
        if different_obs:
            first.setdefault("response", step)
        if changes or different_obs or errors or expected["fixed_command_only"]:
            first["stop"] = step
        report.append(dict(step=step, changed=changes, evidence=differences,
                           replay_errors=errors, response_changed=different_obs,
                           prior_payment=paid, comparison=expected["comparison"]))
        paid |= row["event"] == target
    require(paid, "Lost original witness")
    for i in range(len(baseline["events"]), len(restored["events"])):
        first.setdefault("restoration", i + 1)
        restoration.append(dict(step=i + 1, differences=["extra"]))
    if len(alternative) > len(baseline["events"]):
        first.setdefault("stop", len(baseline["events"]) + 1)
    return dict(first=first, prefix=report, restoration=restoration,
                unissued_outcome=None, replay_stop=replay["stopped_at"],
                replay_version=replay["replay_version"], contract=digest(baseline["contract"]),
                runs={k: dict(identity=v["identity"], events=v["events"], windows=list(windows(v["events"])))
                      for k, v in runs.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sequence", type=int, help="Raw confirmed sequence, including resets")
    parser.add_argument("log", type=Path, help="Julia audit_click_domain.jl log on the unmasked reference")
    for role in ROLES:
        parser.add_argument(role, type=Path)
    args = parser.parse_args()
    runs = {k: capture_run(getattr(args, k), k, args.sequence) for k in ROLES}
    ref = runs["recorded"]
    with args.log.open() as log:
        replay = simulate(ref["public"], max(ref["keys"].values()), [ref["identity"]["target"]],
                          map(json.loads, log), menu=CompareMenus(ref["public"]))
    print(json.dumps(joined(runs, replay)))


if __name__ == "__main__":
    main()
