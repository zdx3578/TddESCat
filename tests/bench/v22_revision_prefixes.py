"""Recompute all movement proposals and remove their single supplier per round.

Changed event IDs are origin proxies. These histories do not contain
the independent confirmations needed to authorize an intervention.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

from scripts import v22_revision_trials as audit
from scripts.v21_source_routes import check_source_routes
from scripts.v22_generated_reads import original
from scripts.v22_operational import action, digest, require
from tests.bench.v14_program_process import Fairness
from tests.bench.v22_whole_prefixes import history


def recover(row, plan, preview, baseline):
    event = row["event"]
    require(digest(preview) == row["preview"], event+" changed plan")
    trial = preview and preview["trial"]
    if trial:
        arb = row["ballot"]["ar"]
        require(arb["compatible_service_votes"] is True, event+" unsupported service")
        arb["service_vote_version"] = 1
        chosen = list(action(arb["choice"]["action"]))
        checked = check_source_routes(arb, Fairness(), set(), enabled=True)
        cut, = checked["contrasts"]
        require(cut["source"] == "revision_experiment" and list(action(cut["replay"]["choice"]["action"])) == baseline,
                event+" removal changed the archive")
        contracts = [p for p in row["ballot"]["contracts"] if "revision_probe" in p]
        require(len(contracts) == int(audit.probe_for(plan["before"], trial)["question"] in arb["served"])
                and all(p["revision_probe"] == audit.probe_for(plan["before"], trial) for p in contracts),
                event+" missing archived question")
    else:
        require(row["ballot"] is None, event+" unearned ballot")
        arb, chosen = dict(candidates=[]), baseline
    require(chosen == row["selected"], event+" altered command")
    issue = audit.admission(arb, plan["before"], chosen, preview)
    require(row["issue"] == digest(issue), event+" altered commitment")
    return issue


def replay(stream):
    previous = None
    counts = Counter()
    examples = {}
    by_game = {}
    failures = []
    for batch, tick, menu, command, frames in history():
        before, event = f"{batch[0]}/{tick-1}", f"{batch[0]}/{tick}"
        if batch != previous:
            samples, groups, ledger, known = [], {}, {}, set()
            prior_inputs, roots = {}, {}
            motion = audit.motion.MotionReview()
            previous, anchor = batch, before
        else:
            require(samples[-1].event == before and np.array_equal(samples[-1].windows[-1], frames[0]),
                    "nonadjacent prefix")
        frame = frames[0].reshape((64, 64))
        commands = [c for c in sorted(known) if menu >> c[0] & 1]
        protection = dict(remaining=301-tick, image=digest([list(frame.shape), sha256(frame.tobytes(order="F")).hexdigest()]))
        plan = dict(before=before, anchor=anchor, mode="full", reads=[anchor]+[s.event for s in samples],
                    protection=protection)
        preview = audit.propose(motion, ledger, plan, samples, frame, commands, dict(offer=None, rebind=None), groups)
        row = json.loads(next(stream))
        require(event == row["event"], "missing revision prefix")
        counts["events"] += 1
        counts["plans"] += int(preview is not None)
        counts["possible_predictions"] += len(preview["predictions"]) if preview else 0
        issue = recover(row, plan, preview, list(command))
        # The current response and origin enter only after the order is fully reconstructed.
        observation = original(dict(event_id=event, before_ref=before), list(command), frames[0], frames[1:])
        groups[event] = event if observation.words else None
        counts["proxy_changed" if groups[event] else "origin_unknown"] += 1
        # Separate exact repeats even if the archive assigns different event IDs.
        # This is a sensitivity count, never an independent confirmation.
        key = (command, protection["image"])
        roots[event] = prior_inputs.setdefault(key, event) if observation.words else None
        known.add(command)
        samples.append(observation)
        if issue and issue["trial"]:
            q = issue["admission"]
            counts["offers"] += 1
            for field in ("ranked", "served", "changed", "changed_question", "companion"):
                counts["ballot_"+field] += int(q[field])
        if row["selected"] != list(command) or not issue:
            require(row["settlement"] is None, event+" invented counterfactual receipt")
            counts["unobserved"] += int(row["selected"] != list(command))
            continue
        body = dict(before=before, selected=list(command), reads=plan["reads"], revision=issue, authority=False,
                    protection=dict(image=protection["image"]))
        order = dict(body, seal=digest(body))
        data = dict(frame=frames[1:].reshape((-1, 64, 64)))
        result = audit.measure(order, event, "continuous", data, groups, frame)
        require(digest(row["settlement"]) == digest(dict(seal=order["seal"], revision=result)),
                event+" mismatched response")
        receipt = dict(event=event, selected=list(command), revision=result, boundary="continuous")
        audit.retain(ledger, order, receipt)
        counts["settled"] += 1
        serviced = bool(issue["admission"] and issue["admission"]["served"])
        committed = issue["prediction"] is not None
        verified = committed and result["prediction"]["status"] in audit.PAID
        counts["serviced"] += int(serviced or verified)
        counts["predictions"] += int(committed)
        counts["observations_only"] += int(committed and not verified)
        counts["predictions_qualified"] += int(verified)
        counts["both_for_same_action"] += int(serviced and verified)
        counts["both_observed"] += int(serviced and committed)
        if serviced:
            arb = row["ballot"]["ar"]
            event_action = arb["choice"]["action"]
            contract, = [c for c in row["ballot"]["contracts"] if "revision_probe" in c]
            decision = dict(search_experiment=order, action=event_action, task_arbitration=arb)
            actual_event = dict(event_id=event, before_ref=before, action=event_action)
            check = dict(search_experiment=dict(event=event, before=before, revision=result, seal=order["seal"]))
            status, reason = audit.verify_service(decision, contract, actual_event, check)
            counts["service_"+status+"_"+reason] += 1
        if committed:
            forecast = result["prediction"]
            outcome = "exact" if forecast["correct"] else "error"
            tier = "proxy" if verified else "observation"
            counts["frame_"+outcome] += 1
            counts["frame_"+tier+"_"+outcome] += 1
            diagnosis = forecast["diagnosis"]
            require(diagnosis["authority"] is False and all(
                p["matches"]["complete"] == forecast["correct"] and bool(p["needs"]) != forecast["correct"]
                for p in diagnosis["paths"]), "scope verdict changed")
            counts["diagnosed"] += 1
            checks = issue["prediction"].get("member_checks", [])
            scores = forecast.get("member_checks", [])
            counts["part_checked_orders"] += int(bool(checks))
            for check, scored in zip(checks, scores, strict=True):
                meta = check["call"]["refinement"]
                witness, = [w for w in issue["prediction"]["witnesses"] if w["id"] == check["id"]]
                paid = scored["refined"]
                require(scored["seal"] == check["seal"] and paid["ref"] == meta["ref"] and
                        paid["authority"] is False and event not in meta["events"] and
                        set(meta["events"]) <= set(witness["sources"]) <= set(plan["reads"]),
                        "member evidence outside the issued image")
                counts["part_"+tier+"_uses"] += 1
                for name in ("conditional", "positions", "absolute"):
                    metric = "part_"+name+"_"+str(paid[name])
                    counts[metric] += 1
                    by_game.setdefault(batch[0], Counter())[metric] += 1
            if not forecast["correct"]:
                # Each service contributes at most once per failed purpose,
                # even if more than one model derived the same forecast.
                needs = sorted({purpose for p in diagnosis["paths"] for purpose in p["needs"]})
                repairs = sorted({tuple(r) for p in diagnosis["paths"] for r in p["repairs"]})
                for purpose in needs:
                    counts["layer_" + purpose] += 1
                counts["substitutable"] += int(bool(repairs))
                failures.append(dict(event=event, command=command, tier=tier, needs=needs,
                                     repairs=repairs, seal=order["seal"], proof=digest(diagnosis)))
            for field in ("wrong", "missed", "extra"):
                counts["frame_"+tier+"_"+field] += len(forecast[field])
        for k, v in audit.counts(dict(issue=issue, payment=result)).items():
            if k in ("revision_excluded_classes", "revision_excluded_candidates", "revision_abstentions",
                     "revision_none_survived") or k.startswith("revision_scope_"):
                counts[k] += v
        for role in ("trial", "prediction"):
            use, verdict = issue[role], result[role]
            if not use:
                continue
            key = role+"_"+use["stage"]+"_"+verdict["status"]
            counts[role+"_"+verdict["status"]] += 1
            counts["proxy_"+key] += 1
            if verdict["status"] in audit.PAID:
                labels = {roots[e] for e in use["sources"]}
                if roots[event] != event:
                    counts["repeated_input_"+role] += 1
                elif None in labels or len(labels) < (2 if role == "trial" else 1):
                    counts["insufficient_distinct_inputs_"+role] += 1
                else:
                    counts["different_visible_input_"+key] += 1
            by_game.setdefault(batch[0], Counter())[key] += 1
            examples.setdefault(key, dict(event=event, prior=before, command=command, stage=use["stage"], kind=use["kind"],
                                          origins=use["origins"], parent=use["parent"], verdict=verdict))
    require(not stream.read(1) and counts["events"] == 6954 and counts["unobserved"] == counts["ballot_changed"]
            and counts["predictions"] == counts["frame_exact"] + counts["frame_error"] ==
            counts["predictions_qualified"] + counts["observations_only"]
            and counts["prediction_supported"] == counts["frame_proxy_exact"]
            and counts["prediction_refuted"] == counts["frame_proxy_error"], "incomplete revision stream")
    require(counts["diagnosed"] == counts["predictions"] and len(failures) == counts["frame_error"],
            "incomplete diagnoses")
    return dict(counts=counts, by_game=by_game, examples=examples, failures=failures,
                origins="changed_event_proxy", authority=False)


if __name__ == "__main__":
    with gzip.open(Path(sys.argv[1]), "rb") as stream:
        print(json.dumps(replay(stream), indent=2, sort_keys=True))
