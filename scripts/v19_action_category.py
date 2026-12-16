"""Reconstruct the category of paid action occurrences from the public API."""

from collections import Counter
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file, receipt_boundary
from scripts.v19_context import minimum_columns, prefix
from tests.bench.v14_computation_process import action_key, canonical


def partition(rows):
    """Project paths into a readout class. Event IDs never enter the class key."""
    r = rows[-1]
    path = dict(source=rows[0]["before"], target=r["event"],
                edges=[[row["event"], row["command"], row["detail"]] for row in rows])
    if (len({path["source"], *(row["event"] for row in rows)}) != len(rows)+1
            or any(a["event"] != b["before"] for a, b in zip(rows, rows[1:]))):
        raise ValueError("Action category crossed an unobserved transition")
    view = dict(summary=r["summary"], detail=r["detail"], start=path["source"], length=len(rows), path=canonical(path))
    if len(rows) == 1:
        return dict(**view, status="initial")
    label = rows[-2]["summary"]
    leads = [i for i in range(len(rows)-1) if rows[i]["summary"] == label and rows[i+1]["command"] == r["command"]]
    events = [rows[i+1]["event"] for i in leads]
    view.update(input=label, events=events)
    width = min(3, leads[0])
    try:
        columns = minimum_columns(rows, leads, width)
    except ValueError:
        pair = next((i, j) for i, j in combinations(leads, 2) if rows[i+1]["detail"] != rows[j+1]["detail"]
                    and all(rows[i-lag][field] == rows[j-lag][field]
                            for lag in range(width+1) for field in ("command", "detail")))
        return dict(**view, status="fixed_conflict", conflict=[rows[i+1]["event"] for i in pair])
    key = [rows[-2-c["lag"]][c["field"]] for c in columns]
    status = "refined" if columns else "repeated" if len(leads) > 1 else "new_input"
    return dict(**view, status=status, columns=columns, key=key,
                class_id=canonical([label, r["command"], columns, key, r["detail"]]))


def action_category(event, receipt, unit):
    ref, source = event["event_id"], event["before_ref"]
    _, before = receipt(source)
    _, after = receipt(ref)
    boundary = receipt_boundary(event, before, after)
    base = dict(version=1, unit=unit, source=source, target=ref, command=action_key(event["action"]),
                boundary=boundary, phases=len(after["frame"]))
    if event["action"]["id"] == 7:
        return dict(**base, status="isolated")
    if boundary != "continuous":
        return dict(**base, status="boundary")
    rows = prefix(ref, receipt)
    return dict(**base, **(partition(rows) if rows else dict(status="unreadable")))


def checked_category(event, receipt, check):
    expected = action_category(event, receipt, check["action_object_unit"]["initial"]["unit"])
    actual = check.get("action_category")
    if canonical(actual) != canonical(expected):
        # Exhaustion may only decline a split. It cannot certify a class.
        if expected["status"] not in ("refined", "fixed_conflict") or (actual or {}).get("status") != "work_limit":
            raise ValueError("Action category changed an occurrence, path, condition or readout")
        rows = prefix(event["event_id"], receipt)
        conflicting = next([a["event"], b["event"]] for a, b in combinations(rows, 2)
                           if a["event"] in expected["events"] and b["event"] in expected["events"]
                           and a["detail"] != b["detail"])
        unresolved = {k: v for k, v in expected.items() if k not in ("class_id", "key", "columns")}
        unresolved.update(status="work_limit", conflict=conflicting)
        if canonical(actual) != canonical(unresolved):
            raise ValueError("Unfinished categorization retained a classification")
    return actual


def category_report(categories):
    return dict(actions=len(categories), phases=sum(c["phases"] for c in categories),
                status=dict(Counter(c["status"] for c in categories)),
                readout_classes=len({c["class_id"] for c in categories if "class_id" in c}),
                by_command=dict(Counter(":".join(map(str, c["command"])) if c["command"][0] == 6
                                        else str(c["command"][0]) for c in categories)),
                observations=categories)


def projected_unit(prior, event):
    if prior is None or event["before_ref"] != prior["event_id"] or prior["sequence"] >= event["sequence"]:
        raise ValueError("Category projection skipped an action")
    return canonical(dict(event=event["event_id"], before=event["before_ref"], action=event["action"],
                          pre_action_cutoff=prior["sequence"], observed_at=event["sequence"],
                          command=event["command_ref"], before_response=prior["response_blob"],
                          response=event["response_blob"], decision=event["dispatch"]["decision_sha256"]))


def project_categories(public, receipts):
    """Read-only projection of a checked receipt sequence, including pre-V5 records."""
    @lru_cache(maxsize=18)
    def receipt(ref):
        event = json.loads(read_public_file(public, Path("events") / (ref+".json"))[0])
        if event["event_id"] != ref or event["completion"] != "confirmed":
            raise ValueError("Unconfirmed public intervention")
        return event, json.loads(public_blob(public, event["response_blob"]))

    rows = []
    prior = None
    for item in receipts:
        event, _ = receipt(item["event"])
        if event["response_blob"] != item["response_sha256"]:
            raise ValueError("Category projection changed a public receipt")
        if event["action"]["id"]:
            rows.append(action_category(event, receipt, projected_unit(prior, event)))
        prior = event
    return category_report(rows)


def compact_windows(public, report):
    """Small, portable projection of a freshly audited prefix. No launch promotion."""
    from scripts.v19_context import experiment_report

    if report["audit_status"] != "audited_prefix" or report["supervision"]["launch_identity"] != "verified":
        raise ValueError("The V19 summary requires a verified public prefix")
    actions = [a for w in report["windows"] for a in w["actions"]]
    ordered = sorted([*report["confirmed_resets"], *actions], key=lambda r: r["sequence"])
    if (len(actions) != report["confirmed_ordinary"] or len(ordered) != report["origin"]["receipts"]
            or [r["step"] for r in actions] != list(range(1, len(actions)+1))):
        raise ValueError("The V19 summary cannot skip a confirmed action")
    projected = project_categories(public, [dict(event=a["event"], response_sha256=a["response"]) for a in ordered])
    steps = [(a.get("audit") or {}).get("recursive_discovery") or {} for a in actions]
    recorded = 0
    for action, step, row in zip(actions, steps, projected["observations"], strict=True):
        unit = (action.get("audit") or {}).get("action_object_unit")
        if unit and unit["initial"]["unit"] != row["unit"]:
            raise ValueError("Category is detached from its action-object observation")
        if step.get("category") is not None:
            recorded += 1
            if step["category"] != row and step["category"]["status"] != "work_limit":
                raise ValueError("Recorded category differs from its public projection")
    summary = experiment_report(steps)
    summary["observations"] = [q for q in summary["observations"] if q["outcome"] != "not_served"]
    summary["rankings"] = [r for r in summary["rankings"] if r.get("command_changed")]
    windows = []
    for w in report["windows"]:
        runtime = w.get("runtime_diagnosis") or {}
        revisions = runtime.get("revisions") or [{}]
        discovery = {k: v for k, v in (revisions[-1].get("discovery") or {}).items() if k != "action_category"}
        windows.append(dict(start=w["start"], end=w["end"], publication=runtime.get("state"),
                            adjudicated=len(runtime.get("adjudicated", ())), discovery=discovery))
    provenance = {k: report["supervision"][k] for k in
                  ("implementation_commit", "solver_source_sha256", "config_sha256", "launch_identity")}
    return dict(scope="audited_public_prefix", game=report["game"], through=report["audited_head"],
                provenance=provenance, resets=len(report["confirmed_resets"]), windows=windows,
                state=report["independent_audit"]["state"], win=report["independent_audit"]["win"],
                recorded_categories=recorded, read_only_categories=projected, context_experiments=summary)


def public_action_categories(public):
    """Read the confirmed ledger without decoding policy graphs or large effect tables."""
    from scripts.v14_public_prefix import live_cognitive_progress
    from scripts.v14_public_windows import action_coverage, original_run_status

    for _ in range(3):
        snapshot = live_cognitive_progress(public, verify_receipts=True, include_windows=True)
        if snapshot is not None:
            break
    if not snapshot or not snapshot["committed_counts_match"]:
        raise ValueError("No stable verified action prefix")
    actions, resets = snapshot["confirmed_actions"], snapshot["confirmed_resets"]
    proof = snapshot["receipt_verification"]
    if len(actions) != proof["sealed_dispatches"] or len(actions)+len(resets) != proof["receipts"]:
        raise ValueError("Incomplete action dispatch evidence")
    ordered = sorted([*resets, *actions], key=lambda r: r["sequence"])
    projected = project_categories(public, [dict(event=r["event"], response_sha256=r["response"]) for r in ordered])
    if len(actions) != projected["actions"]:
        raise ValueError("Action classification skipped a confirmed receipt")
    for a, row in zip(actions, projected["observations"], strict=True):
        if row["target"] != a["event"] or row["command"] != action_key(a["evidence"]["action"]):
            raise ValueError("A category changed its original command")
    domain = action_coverage([dict(before=a["before"], receipt=a["evidence"]) for a in actions])
    coverage = {}
    # No offer, control or objective claims are available in this projection.
    fields = ("predecessors", "legal_parameters", "dispatched", "unvisited", "distinct_commands",
              "public_reads", "public_effects")
    for k in range(1, 8):
        item = domain.get(k, {})
        coverage["ACTION"+str(k)] = {name: item.get(name, 0) for name in fields}
    launch = original_run_status(public)
    return dict(scope="read_only_confirmed_actions", receipt_verification=proof,
                implementation_commit=launch.get("implementation_commit"), launch_identity=launch.get("launch_identity"),
                resets=len(resets), through=snapshot["confirmed"], action_coverage=coverage,
                read_only_categories=projected)
