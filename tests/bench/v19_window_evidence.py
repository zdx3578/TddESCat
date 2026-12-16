"""Cross-check a completed diagnostic with its read-only cost and meter ledgers.

Run after verify-diagnostic, v19_query_cost and (for dormancy) v19_meter_activation.
A comparison prefix only establishes agreement of public observations or commands.
It cannot grant credit to the other capture or make a new intervention.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from scripts.v14_public_prefix import effect_declaration_rows, live_cognitive_progress, public_blob, read_public_decision
from scripts.v14_public_validation import public_response
from scripts.v18_public_pair import visible_output
from scripts.v19_evidence_index import fingerprint, inventory, reconcile
from scripts.v19_query_cost import channel_family


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def compact(record, keys):
    return {k: record[k] for k in keys.split() if k in record}


def counts(items):
    result = Counter()
    for item in items:
        result.update({k: v for k, v in item.items() if v is not None})
    return dict(result)


def prefix(public, n):
    rows = []
    for path in sorted((public / "events").glob("*.json"))[:n + 1]:
        event = read(path)
        require((event["action"]["id"] == 0) == (not rows) and event["completion"] == "confirmed",
                "Expected an initial RESET and an uninterrupted ordinary prefix")
        rows.append((event["action"], visible_output(public_response(public, event))))
    require(len(rows) == n + 1 and n > 0, "Missing comparison prefix")
    return rows


def compare(rows, baseline):
    def digest(trace):
        return sha256(json.dumps(trace, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    pairs = list(zip(rows, baseline, strict=True))
    require(pairs and all(a[1]["game"] == b[1]["game"] for a, b in pairs), "Different comparison games")
    return dict(ordinary=len(rows) - 1, reset=1, sha256=digest(rows), baseline_sha256=digest(baseline),
                changed_commands=[i for i, (a, b) in enumerate(pairs) if a[0] != b[0]],
                changed_observations=[i for i, (a, b) in enumerate(pairs) if a[1] != b[1]])


def meter_balance(rows, meter, manifest):
    """Check both directions. A withheld query and a live zero-slot query are disjoint."""
    dormant = {x["step"]: x for x in rows if x["selected_dormant"]}
    if not meter:
        require(not dormant, "Missing independent activation ledger")
        return
    checked = meter["checked"]
    require(meter["manifest"] == manifest and len(checked) == len(dormant) and
            {q["step"] for q in checked} == set(dormant) and
            sum(q["omitted"] for q in checked) == meter["omitted"], "Missing or repeated activation step")
    for q in checked:
        item = dormant[q["step"]]
        reasons = q["retained_absent"]
        require(q["event"] == item["event"] and q["decision_sha256"] == item["decision"] and
                q["omitted"] == item["selected_dormant"] and
                q["expected_count"] == q["retained_count"] + q["omitted"] and
                q["retained_count"] <= item["queries"] and
                all(type(v) is int and v > 0 for v in reasons.values()) and
                sum(reasons.values()) == item["absent_inputs"], "Changed dormant or retained obligation")
        item["retained_absent"] = reasons


def selected_work(action, vote):
    extra = action["scalar_supplement"]
    require((vote["selected"] is None) == (extra is not None), "Missing or duplicate unranked computation")
    paid = extra["candidates"] if extra else vote
    require(paid["selected"] == action["queries"] and type(paid["selected_dormant"]) is int,
            "Selected computation and sealed query count disagree")
    return paid["selected_dormant"]


def read_sets(queries, groups, current, expected):
    """Partition directly disjoint reads by actual group set, without independence credit."""
    histogram = Counter()
    for q in queries:
        ancestors = {groups.get(k) for k in q["reads"]}
        if current is None or not ancestors or None in ancestors or current in ancestors:
            continue
        histogram[channel_family(q["channel"]), tuple(sorted(ancestors))] += 1
    require(sum(histogram.values()) == expected, "Direct read count changed on reconstruction")
    return [dict(family=k, groups=list(g), queries=n) for (k, g), n in sorted(histogram.items())]


def action_rows(public, report, costs):
    rows = []
    order = sorted(costs["expansion_review"], key=lambda x: x["step"])
    timing = report["cost"]["per_action_seconds"]
    reasons = costs["group_evidence"]["reasons_by_event"]
    groups = {}
    for i, (a, timing_row, x) in enumerate(zip(costs["actions"], timing, order, strict=True), 1):
        event = a["event"]
        require(x["step"] == i and x["event"] == timing_row["event"] == event and
                timing_row["action"] == a["action"], "Inconsistent step, event or action")
        receipt = public / "events" / (event + ".json")
        raw = read(receipt)
        name = raw["command_ref"] + ".json"
        check = public / "checks" / name
        seal = public / "learning/cognitive-journal" / (event + "-settled.json")
        require(raw["action"] == a["action"] and fingerprint(check)["sha256"] == a["check_sha256"] and
                fingerprint(public / "decisions" / name)["sha256"] == a["decision_sha256"] ==
                raw["dispatch"]["decision_sha256"], "Public input, decision or verdict changed")
        source = a["checkpoints"]["source_semantics"]
        separate = reasons.get(event, {}).get("separate_actions", 0)
        direct = []
        if separate:
            decision = read_public_decision(public, name)
            direct = read_sets(effect_declaration_rows(public, decision), groups, a["confirmation_group"], separate)
        groups[event] = a["confirmation_group"]
        ranked = x["declaration_pressure"]["all_candidates"]
        frame = a["frame_evidence"]
        seconds = compact(timing_row, "decision_seconds confirmed_to_decision_seconds transport_round_trip_seconds "
                         "durable_receipt_to_receipt_seconds")
        for field, path in (("check", check), ("settled", seal)):
            seconds[field + "_mtime_after_event"] = (path.stat().st_mtime_ns - receipt.stat().st_mtime_ns) / 1e9
        rows.append(dict(step=i, event=event, command=a["action"], consumer=a["source"],
                         group=a["confirmation_group"], decision=a["decision_sha256"], check=a["check_sha256"],
                         queries=a["queries"], statuses=a["statuses"], source_reasons=reasons.get(event, {}),
                         disjoint_read_sets=direct,
                         expansion=compact(a["expansion"], "scoped_ports scoped_expressions grid occupied "
                                           "single_prediction_queries"),
                         ranked=compact(ranked, "before_filter dormant total selected selected_dormant withdrawn bodies aliases"),
                         supplement=a["scalar_supplement"], selected_dormant=selected_work(a, ranked),
                         absent_inputs=(a.get("count_role_sources") or {}).get("absent_display_queries", 0),
                         scalar_physical=timing_row["scalar_work"]["physical"], changes=frame["changed_from_before"],
                         returned=(frame.get("restoration") or {}).get("returned"),
                         time_seconds={k: round(v, 6) for k, v in seconds.items()},
                         source_checkpoint=dict(manifest=source["manifest"], examined=source["examined"],
                                                reachable=source["reachable"],
                                                before_publication=source["reported_before_publication_ns"] / 1e9,
                                                walk=source["reported_stages_ns"]["walk_and_evidence_refs_ns"] / 1e9)))
    return rows


def windows(public, report, steps):
    service = report["recursive_service"]
    seals = report["terminal_diagnosis"]["settled_windows"]
    for w, z in zip(report["windows"], seals, strict=True):
        lo, hi = w["start"], w["end"]
        raw = json.loads(public_blob(public, z["record"]))
        block = steps[lo-1:hi]
        route = raw["request_routing"]
        require((raw["start_step"], raw["end_step"]) == (lo, hi) and
                route["ordered"] == [x["id"] for x in raw["pending_requests"]], "Window or request order changed")
        discovery = w["discovery"]

        def here(name):
            return [k for k in service[name] if lo <= k["step"] <= hi]

        yield dict(start=lo, end=hi, record=z["record"], paid=len(block), settled=w["adjudicated"],
                   pending=len(block) - w["adjudicated"], queries=discovery["effect_queries"],
                   trials=dict(Counter(t["phase"] for t in here("comparisons"))),
                   ordinary_reads=len(here("coverage_reads")),
                   paid_retries=sum(bool(t.get("rejections") and t["paid"]) for t in here("contacts")),
                   controls=discovery["control"]["tasks"], conditional_tests=discovery["conditional_tests"],
                   settlements=discovery["settlements"], gaps=discovery["context_gaps"],
                   requests=[compact(q, "id owner") for q in raw["pending_requests"]], moves=route["moves"],
                   consumed=[compact(y, "owner id window event status verdict observed_use execution_ns alternate")
                             for y in raw.get("previous_consumptions", [])],
                   new_requests=len(raw["proposals"]), residual=raw["pressure"]["cognitive"],
                   control_pressure=raw["pressure"]["control"],
                   max_decision_seconds=max(t["time_seconds"]["decision_seconds"] for t in block),
                   max_source_walk_seconds=max(t["source_checkpoint"]["walk"] for t in block))


def assemble(capture, report_path, costs_path, meter_path, destination, comparisons):
    public_inputs = [capture] + [p for p, _ in comparisons]
    require(not any(destination.resolve().is_relative_to(p.resolve()) for p in public_inputs),
            "Derived evidence must stay outside its captures")
    report, costs = read(report_path), read(costs_path)
    public = capture / report["game"] / "public"
    progress = live_cognitive_progress(public, verify_receipts=True)
    require(not progress["unconfirmed_commands"] and progress["committed_counts_match"],
            "Unresolved public intervention")
    manifest = progress["receipt_verification"]["manifest"]
    reconcile(report, costs, manifest)
    identity = capture / "identity.json"
    require(read(identity)["git_commit"] == report["origin"]["commit"] and
            report["ordinary_action_budget"] == report["recorded_categories"], "Need a complete fixed budget")
    steps = action_rows(public, report, costs)
    meter_balance(steps, read(meter_path) if meter_path else None, manifest)
    closed = list(windows(public, report, steps))
    totals = counts(z["ranked"] for z in steps)
    exposure = costs["group_evidence"]
    dispatched = Counter("ACTION" + str(z["command"]["id"]) for z in steps)
    require(dispatched == Counter({k: v["dispatched"] for k, v in report["action_coverage"].items()}),
            "Action coverage differs from the confirmed command stream")
    result = dict(version=1, run=capture.name, game=report["game"], commit=report["origin"]["commit"],
                  manifest=manifest, identity_sha256=fingerprint(identity)["sha256"],
                  report_sha256=fingerprint(report_path)["sha256"], cost_sha256=fingerprint(costs_path)["sha256"],
                  meter_sha256=fingerprint(meter_path)["sha256"] if meter_path else None,
                  origin=report["origin"], window_feedback=report["window_feedback"], state=report["state"],
                  win=report["win"], progress=report["progress"], confirmed=costs["confirmed_at_snapshot"],
                  settled=report["terminal_diagnosis"]["final_verdicts"],
                  distinct_groups=costs["distinct_confirmation_groups"], missing_groups=costs["ungrouped_actions"],
                  control=report["scoped_control"], recursive_service=report["recursive_service"],
                  action_coverage=report["action_coverage"],
                  contexts=compact(report["context_experiments"], "offers served selected outcomes command_changes "
                                   "measured rebound repaired_rebound revision_lineages"),
                  conditional=report["conditional_history"],
                  queries=costs["queries"], statuses=counts(z["statuses"] for z in steps),
                  source_overlap=exposure["query_read_overlap"], reasons=exposure["direct_read_reasons"],
                  reset_reads=exposure["reset_reads"], missing_reads=exposure["missing_action_reads"],
                  ranked=totals, unranked_steps=[z["step"] for z in steps if z["supplement"] is not None],
                  selected_dormant=sum(z["selected_dormant"] for z in steps),
                  absent_inputs=sum(z["absent_inputs"] for z in steps),
                  scalar=counts(z["scalar_physical"] for z in steps), cold_seconds=report["cold_seconds"],
                  startup=report["cost"]["cold_supervisor_start"], solver_usage=report["cost"]["solver_usage"],
                  public_bytes=report["cost"]["stored_public_bytes"], windows=closed,
                  medians_after_first={k: round(median(z["time_seconds"][k] for z in steps[1:]), 6)
                                       for k in steps[0]["time_seconds"]} if len(steps) > 1 else None,
                  census=costs.get("checkpoint_pressure", []), steps=steps,
                  prefixes=[dict(compare(prefix(public, n), prefix(path, n)), baseline=path.parents[1].name)
                            for path, n in comparisons])
    destination.mkdir(parents=True, exist_ok=False)
    result["inventory"] = inventory(public, destination / "public-files.jsonl")
    require(result["inventory"]["public_bytes"] == result["public_bytes"], "Public file set changed")
    (destination / "evidence.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("capture", "verified", "costs", "destination"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--meter", type=Path)
    parser.add_argument("--compare", nargs=2, action="append", default=[], metavar=("PUBLIC", "ORDINARY"))
    args = parser.parse_args()
    audit = assemble(args.capture, args.verified, args.costs, args.meter, args.destination,
                     [(Path(p), int(n)) for p, n in args.compare])
    print(audit["run"], audit["confirmed"], audit["queries"], audit["selected_dormant"], audit["absent_inputs"])
