"""Cross-check the Julia rolling-origin ablation, never a live game score."""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import json

from scripts.v20_target_audit import load, require
from scripts.v21_response_operator import OperatorAudit, Screen, encoded, forecast, settle
from tests.bench.v14_computation_process import digest


def reviewed_arbitration(arb):
    """Retain the actual comparison and exactly the public operands needed to check it."""
    comp = arb.get("comparison") or {}
    causes = ("operational_experiment", "common_experiment", "permutation_experiment", "slot_experiment", "pulse_experiment",
              "form_experiment", "placement_experiment")
    selected = dict(choice=arb.get("choice"), window_history_review=arb.get("window_history_review"),
                    comparison={k: comp[k] for k in causes if k in comp})
    if "form_experiment" in comp or "placement_experiment" in comp:
        from scripts.v21_form_probes import ordinary

        selected.update(service_index=arb["service_index"],
                        candidates=[p for p in arb["candidates"] if ordinary(p)])
    return selected


def protected_order_pair(live, disabled, counts):
    """Compare authorizations before settlement, including masked cycle differences."""
    def protected(prediction):
        parts = []
        for part in prediction["parts"]:
            if part["kind"] != "cycle":
                parts.append(part)
                continue
            attempts = []
            for row in part["attempts"]:
                proof = row["order_check"]
                fields = {k: v for k, v in row.items() if k not in ("swap", "paid", "paired_paid", "order_check")}
                base = row["paid"], proof["primary_lookup"]
                alt = row["paired_paid"], proof["paired_lookup"]
                if row["swap"]:
                    base, alt = alt, base
                attempts.append(dict(fields, kind=proof["kind"], reference=proof["reference"],
                                     original_work=base, alternative_work=alt))
            parts.append(dict(part, attempts=attempts))
        return dict(prediction, parts=parts)

    require(encoded(protected(live)) == encoded(protected(disabled)),
            "Routing changed prediction, evidence, applicability or permission")
    for p in live["parts"]:
        for a in p.get("attempts", ()):
            audit = a["order_check"]
            counts["order_" + audit["kind"]] += 1
            counts["training_primary_second"] += len(a["paid"])
            counts["training_paired_second"] += len(a["paired_paid"])
            # Count slot input reads separately from historical output
            # reads and from later consultations of already buffered values.
            size = len(p["ring"])
            counts["training_first_both"] += 2 * size
            counts["training_targets_both"] += 2 * size
            for path in (a, a["paired"]):
                counts["verified_targets_both"] += size * sum(
                    r["source"] is not None and r["stop"] == "complete" for r in path["reads"])
            for name in ("primary_lookup", "paired_lookup"):
                for key in ("first", "second"):
                    counts[name + "_" + key] += audit[name][key]
            proposal = a["proposal"]
            if proposal:
                counts["proposal_first_both"] += 2 * size
                counts["proposal_targets_both"] += 2 * size
                counts["proposal_buffered_target_queries"] += len((proposal["order"] or {}).get("accessed", ()))
                counts["proposal_second_both"] += len(proposal["paid"]) + len(proposal["other"])
                if a["swap"]:
                    outcome = len(a["paid"]) - len(a["paired_paid"])
                    counts["next_training_" + ("lower" if outcome < 0 else "equal" if outcome == 0 else "higher")] += 1


def domain_opportunity(history, action):
    if action["id"] != 6:
        return "other"
    key = (6, action["x"], action["y"])
    return "repeat" if any(item[1] == key for item in history) else "fresh"


def verify_domain_probe(row, opportunity, original, outcome, counts, *, legacy=False):
    """Reconstruct enrolment even when neither arm produced an explanation."""
    prediction = row["prediction"]
    explained = "domain" in prediction
    fresh = opportunity == "fresh"
    require(not explained or fresh, "Domain explanation outside the eligible prefix")
    if legacy:
        require("domain_probe" not in row and prediction["version"] <= 47, "Not a legacy domain capture")
        counts["legacy_domain_log"] += 1
        enrolled = explained
    else:
        expected = dict(version=2, opportunity=opportunity,
                        original={k: original[k] for k in ("scope", "status")} if fresh else None)
        require(encoded(row.get("domain_probe")) == encoded(expected), "Changed domain opportunity or scope")
        enrolled = fresh
    require("domain_removed" in row and encoded(outcome if enrolled else None) == encoded(row["domain_removed"]),
            "Invalid click domain ablation")
    if enrolled:
        counts["domain_fresh"] += 1
        if explained:
            counts["domain_" + prediction["domain"]["reason"]] += 1
        else:
            counts["domain_no_proof"] += 1
        counts["without_domain_" + outcome["status"] + "_to_" + row["check"]["status"]] += 1


def verify(public, rows, last_command, *, reviews=False, domain_pairs=None, legacy_domain_log=False):
    require(last_command > 0 and rows, "No replay receipts")
    game = load(public / "arc-source.json")["game_id"]
    history = OperatorAudit()
    prior = ref = None
    counts = Counter()
    for file in sorted((public / "events").glob("*.json")):
        event = load(file)
        if event["sequence"] > last_command:
            break
        require(event["before_ref"] == ref and event["completion"] == "confirmed", "Changed prefix")
        opportunity = domain_opportunity(history.history, event["action"])
        ref = event["event_id"]
        blob = event["response_blob"]
        response = load(public / "blobs" / blob, blob)
        if not event["action"]["id"]:
            history.reset(prior, response, event)
            prior = response
            continue
        require(counts["ordinary"] < len(rows), "Missing executed command")
        row = rows[counts["ordinary"]]
        counts["ordinary"] += 1
        require(row["game"] == game and row["action"] == event["action"], "Different execution")
        prediction = row["prediction"]

        def ablate(**flags):
            current = Screen(prior["frame"][-1])
            current.precedent = history.precedent
            return forecast(history.history, event["before_ref"], current,
                            tuple(prediction["command"]), version=prediction["version"], **flags)

        old = ablate(route=False)
        if prediction["version"] >= 45:
            protected_order_pair(prediction, old, counts)
        removed = [dict(kind=p["kind"], mode=p["mode"], paid=[a["paid"] for a in p.get("attempts", [])])
                   for p in old["parts"]]
        require(encoded(removed) == encoded(row["removed"]), "Invalid read ablation")
        require(encoded(settle(old, event, prior, response)) == encoded(row["alternative"]),
                "Aborted or misreported read ablation")
        if prediction["version"] >= 6:
            no_contacts = None
            if prediction["contact"]:
                no_contacts = settle(ablate(contacts=False), event, prior, response)
                counts["contacts"] += 1
                counts["contact_" + no_contacts["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(no_contacts) == encoded(row["contact_removed"]), "Invalid contact ablation")
            if prediction["version"] >= 46:
                partial = None
                if prediction["contact"]:
                    proof = prediction["contact"]["decision"]
                    prev = ablate(complete_contacts=False)
                    partial = settle(prev, event, prior, response)
                    counts["guard_" + proof["reason"]] += 1
                    counts["guard_unmatched"] += len(proof["unmatched"])
                    if prev["contact"]["mode"] != prediction["contact"]["mode"]:
                        counts["guard_mode_changes"] += 1
                        counts["guard_" + partial["status"] + "_to_" + row["check"]["status"]] += 1
                require(encoded(partial) == encoded(row["partial_guard"]), "Invalid binding-only ablation")
        if prediction["version"] >= 12:
            baseline = None
            if any(p["kind"] == "companion" for p in prediction["parts"]):
                baseline = settle(ablate(companion=False), event, prior, response)
                counts["companions"] += 1
                counts["uncoupled_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["companion_removed"]), "Invalid motion companion ablation")
        if prediction["version"] >= 15:
            baseline = None
            if any((p.get("exposure", p).get("stroke") or {}).get("ranking") for p in prediction["parts"]):
                baseline = settle(ablate(rank_duration=False), event, prior, response)
                counts["duration_rankings"] += 1
                counts["unranked_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["duration_removed"]), "Invalid duration ablation")
        if prediction["version"] >= 20:
            baseline = None
            if any(p["kind"] == "recolor" for p in prediction["parts"]):
                baseline = settle(ablate(repaint=False), event, prior, response)
                counts["repaint"] += 1
                counts["without_repaint_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["repaint_removed"]), "Invalid repaint ablation")
        if prediction["version"] >= 21:
            baseline = None
            if any("shared" in p.get("exposure", {}) for p in prediction["parts"]):
                baseline = settle(ablate(shared_clock=False), event, prior, response)
                counts["shared"] += 1
                counts["without_shared_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["shared_removed"]), "Invalid common stroke ablation")
        if prediction["version"] >= 23:
            baseline = None
            if any(p["kind"] == "reversible" for p in prediction["parts"]):
                baseline = settle(ablate(inverse=False), event, prior, response)
                counts["reversible"] += 1
                counts["without_inverse_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["inverse_removed"]), "Invalid inverse ablation")
        if prediction["version"] >= 41:
            baseline = None
            if any(p["kind"] == "placement" for p in prediction["parts"]):
                baseline = settle(ablate(placement=False), event, prior, response)
                counts["placement"] += 1
                counts["without_placement_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["placement_removed"]), "Invalid placement ablation")
        if prediction["version"] >= 42:
            without = outcome = None
            if domain_pairs is not None or opportunity == "fresh":
                without = ablate(domains=False)
                outcome = settle(without, event, prior, response)
                if domain_pairs is not None:
                    domain_pairs.append((without, outcome))
            verify_domain_probe(row, opportunity, without, outcome, counts, legacy=legacy_domain_log)
        if prediction["version"] >= 44:
            baseline = None
            if any("precedent" in p for p in prediction["parts"]):
                baseline = settle(ablate(transfer=False), event, prior, response)
                counts["transferred_repaint"] += 1
                counts["without_edge_" + baseline["status"] + "_to_" + row["check"]["status"]] += 1
            require(encoded(baseline) == encoded(row["edge_removed"]), "Invalid repaint transfer ablation")
        session = dict(response_operator_version=prediction["version"])
        decision = dict(query_batch=dict(transfer=False), response_operator=prediction)
        check = dict(response_operator=row["check"])
        if prediction["version"] >= 9:
            session["operator_monitor_version"] = 1
            decision["operator_judgment"] = row["judgment"]
            check["operator_judgment"] = row["feedback"]
        if reviews:
            name = event["command_ref"]+".json"
            dispatched = load(public / "decisions" / name)
            arb = dispatched.get("task_arbitration") or {}
            decision["window_construction_request"] = dispatched.get("window_construction_request")
            confirmed = load(public / "checks" / name)
            check["event_ref"] = event["event_id"]
            for key in ("window_construction_feedback", "window_history_feedback"):
                if key in confirmed:
                    check[key] = confirmed[key]
            if row.get("comparisons") is not None:
                check["window_comparisons"] = row["comparisons"]
                counts["addressed_requests"] += len(row["comparisons"])
            decision["task_arbitration"] = reviewed_arbitration(arb)
        history.verify(session, decision, check, event, prior, response)
        if prediction["version"] >= 29 and (plan := row["judgment"]["projection"]):
            require(plan["epoch"] == digest(event["before_ref"]) and plan["active"] is None,
                    "Historical replay acquired a live modifier or lost its prefix")
            counts["projection_plans"] += 1
            counts["projection_used"] += int(plan["route"] == "projection")
        if reviews and (audit := row["judgment"].get("reviews")):
            counts["reviews"] += len(audit["decisions"])
            counts["additional_forecasts"] += len(audit["alternatives"])
            counts["changed_commands"] += sum(bool(r["slot"]) for r in audit["decisions"])
        prior = response
        counts[row["check"]["status"]] += 1
        counts["settlement_differences"] += int(row["check"] != row["alternative"])
        for p in prediction["parts"]:
            for a in p.get("attempts", ()):
                if a["swap"]:
                    counts["swaps"] += 1
                    counts["paired"] += len(a["paired_paid"])
                    counts["primary"] += len(a["paid"])
    require(counts["ordinary"] == len(rows), "Extra executed command")
    return dict(game=game, **counts)


def take_capture(rows, public, limit):
    """Keep runs of one game separate, in the same order as the Julia command line."""
    game = load(public / "arc-source.json")["game_id"]
    group = rows.get(game)
    require(group, "No replay for this capture")
    used = 0
    for path in sorted((public / "events").glob("*.json")):
        event = load(path)
        if event["sequence"] > limit:
            break
        if not event["action"]["id"]:
            continue
        require(used < len(group) and group[used]["prediction"]["before"] == event["before_ref"],
                "Wrong capture or missing command in replay")
        used += 1
    require(used, "Empty capture")
    result = group[:used]
    del group[:used]
    if not group:
        del rows[game]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviews", action="store_true")
    parser.add_argument("--legacy-domain-log", action="store_true",
                        help="Read a pre-v2 replay with Julia comparisons on explained rows only")
    parser.add_argument("log", type=Path)
    parser.add_argument("last_command", type=int)
    parser.add_argument("public", type=Path, nargs="+")
    args = parser.parse_args()
    rows = defaultdict(list)
    for line in args.log.read_text().splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["game"]].append(row)
    for public in args.public:
        batch = take_capture(rows, public, args.last_command)
        print(json.dumps(verify(public, batch, args.last_command, reviews=args.reviews,
                                legacy_domain_log=args.legacy_domain_log)))
    require(not rows, "Unverified games")


if __name__ == "__main__":
    main()
