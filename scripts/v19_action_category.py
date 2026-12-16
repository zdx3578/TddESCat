"""Reconstruct the category of paid action occurrences from the public API."""

from collections import Counter
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file, receipt_boundary
from scripts.v19_context import minimum_columns, prefix
from tests.bench.v14_computation_process import action_key, canonical


def partition(rows, *, extended=False):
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
        columns = minimum_columns(rows, leads, width, extended=extended)
    except ValueError:
        fields = ("command", "detail", "spatial") if extended else ("command", "detail")
        pair = next((i, j) for i, j in combinations(leads, 2) if rows[i+1]["detail"] != rows[j+1]["detail"]
                    and all(rows[i-lag][field] == rows[j-lag][field]
                            for lag in range(width+1) for field in fields))
        return dict(**view, status="insufficient_reads" if extended else "fixed_conflict",
                    conflict=[rows[i+1]["event"] for i in pair])
    key = [rows[-2-c["lag"]][c["field"]] for c in columns]
    status = "refined" if columns else "repeated" if len(leads) > 1 else "new_input"
    return dict(**view, status=status, columns=columns, key=key,
                class_id=canonical([label, r["command"], columns, key, r["detail"]]))


def action_category(event, receipt, unit, *, extended=True):
    ref, source = event["event_id"], event["before_ref"]
    _, before = receipt(source)
    _, after = receipt(ref)
    boundary = receipt_boundary(event, before, after)
    base = dict(version=2 if extended else 1, unit=unit, source=source, target=ref, command=action_key(event["action"]),
                boundary=boundary, phases=len(after["frame"]))
    if event["action"]["id"] == 7:
        return dict(**base, status="isolated")
    if boundary != "continuous":
        return dict(**base, status="boundary")
    rows = prefix(ref, receipt)
    return dict(**base, **(partition(rows, extended=extended) if rows else dict(status="unreadable")))


def checked_observation(actual, expected, receipt=None, *, details=None):
    if canonical(actual) != canonical(expected):
        # Exhaustion may only decline a split. It cannot certify a class.
        if (expected["status"] not in ("refined", "fixed_conflict", "insufficient_reads")
                or not isinstance(actual, dict) or actual.get("status") != "work_limit"):
            raise ValueError("Action category changed an occurrence, path, condition or readout")
        if details is None:
            details = {r["event"]: r["detail"] for r in prefix(expected["target"], receipt)}
        conflicting = next(([a, b] for a, b in combinations(expected["events"], 2)
                            if details[a] != details[b]), None)
        if conflicting is None:
            raise ValueError("No conflicting answers to justify an unfinished split")
        unresolved = {k: v for k, v in expected.items() if k not in ("class_id", "key", "columns")}
        unresolved.update(status="work_limit", conflict=conflicting)
        if canonical(actual) != canonical(unresolved):
            raise ValueError("Unfinished categorization retained a classification")
    return actual


def checked_category(event, receipt, check, *, extended=True):
    expected = action_category(event, receipt, check["action_object_unit"]["initial"]["unit"], extended=extended)
    return checked_observation(check.get("action_category"), expected, receipt)


def category_report(categories):
    return dict(actions=len(categories), phases=sum(c["phases"] for c in categories),
                status=dict(Counter(c["status"] for c in categories)),
                readout_classes=len({c["class_id"] for c in categories if "class_id" in c}),
                by_command=dict(Counter(":".join(map(str, c["command"])) if c["command"][0] == 6
                                        else str(c["command"][0]) for c in categories)),
                observations=categories)


def verify_category_views(summary):
    """Compare independent, already audited views in paid order. Pre-V5 runs have no online rows."""
    projected = summary["read_only_categories"]["observations"]
    recorded = [s["category"] for s in summary.get("recursive_discovery", ()) if "category" in s]
    n = summary["actual_actions"]
    if (len(projected) != n or len({r["target"] for r in projected}) != n
            or canonical(category_report(projected)) != canonical(summary["read_only_categories"])):
        raise ValueError("Independent category projection lost a paid action")
    if canonical(category_report(recorded) if recorded else None) != canonical(summary.get("action_category")):
        raise ValueError("Terminal category totals differ from the individual decisions")
    result = dict(projected=n, recorded=len(recorded))
    if summary.get("learning_discovery_version", 0) >= 5 and (not n or len(recorded) != n):
        raise ValueError("Missing online action categories in a learning session")
    details = {r["target"]: r["detail"] for r in projected if "detail" in r}

    def compare(rows):
        limited = []
        for row, expected in zip(rows, projected, strict=True):
            checked_observation(row, expected, details=details)
            if row["status"] == "work_limit":
                limited.append(row["target"])
        return dict(matched=n-len(limited), work_limit=limited)

    if recorded:
        result["runtime"] = compare(recorded)
    if "window_verification" in summary:
        windows = summary["window_verification"]["windows"]
        start = 1
        for window in windows:
            end = window["end"]
            if window["start"] != start or not start <= end <= n:
                raise ValueError("Gap or overlap in category windows")
            local = recorded[start-1:end]
            actual = (window.get("discovery") or {}).get("action_category")
            if canonical(actual) != canonical(category_report(local) if local else None):
                raise ValueError("Window categories differ from the original paid decisions")
            start = end+1
        if start != n+1:
            raise ValueError("Missing terminal category window")
        result["windows"] = len(windows)
    if "read_only_discovery" in summary:
        result["julia_replay"] = compare([row["category"] for window in summary["read_only_discovery"]["windows"]
                                           for row in window["interventions"]])
    return result


def projected_unit(prior, event):
    if prior is None or event["before_ref"] != prior["event_id"] or prior["sequence"] >= event["sequence"]:
        raise ValueError("Category projection skipped an action")
    return canonical(dict(event=event["event_id"], before=event["before_ref"], action=event["action"],
                          pre_action_cutoff=prior["sequence"], observed_at=event["sequence"],
                          command=event["command_ref"], before_response=prior["response_blob"],
                          response=event["response_blob"], decision=event["dispatch"]["decision_sha256"]))


def project_categories(public, receipts, *, extended=True):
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
            rows.append(action_category(event, receipt, projected_unit(prior, event), extended=extended))
        prior = event
    return category_report(rows)


def compact_windows(public, report):
    """Report categories and discovery results for an independently audited prefix."""
    from scripts.v19_context import experiment_report
    from scripts.v19_conditional_history import history_report
    from scripts.v19_control_lineages import control_report
    from scripts.v19_recursive_review import recursive_report, window_request_report

    if report["audit_status"] != "audited_prefix" or report["supervision"]["launch_identity"] != "verified":
        raise ValueError("The V19 summary requires a verified public prefix")
    actions = [a for w in report["windows"] for a in w["actions"]]
    ordered = sorted([*report["confirmed_resets"], *actions], key=lambda r: r["sequence"])
    if (len(actions) != report["confirmed_ordinary"] or len(ordered) != report["origin"]["receipts"]
            or [r["step"] for r in actions] != list(range(1, len(actions)+1))):
        raise ValueError("The V19 summary cannot skip a confirmed action")
    steps = [(a.get("audit") or {}).get("recursive_discovery") or {} for a in actions]
    extended = not any((s.get("category") or {}).get("version") == 1 for s in steps)
    projected = project_categories(public, [dict(event=a["event"], response_sha256=a["response"]) for a in ordered],
                                   extended=extended)
    recorded = 0
    details = {r["target"]: r["detail"] for r in projected["observations"] if "detail" in r}
    for action, step, row in zip(actions, steps, projected["observations"], strict=True):
        unit = (action.get("audit") or {}).get("action_object_unit")
        if row["target"] != action["event"] or row["command"] != action_key(action["receipt"]["action"]):
            raise ValueError("A category changed its original command")
        if unit and unit["initial"]["unit"] != row["unit"]:
            raise ValueError("Category is detached from its action-object observation")
        if step.get("category") is not None:
            recorded += 1
            checked_observation(step["category"], row, details=details)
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
    recursion = recursive_report(steps)
    feedback = window_request_report(report["windows"])
    return dict(scope="audited_public_prefix", game=report["game"], through=report["audited_head"],
                **({"recursive_service": recursion} if recursion is not None else {}),
                **({"window_feedback": feedback} if feedback is not None else {}),
                provenance=provenance, resets=len(report["confirmed_resets"]), windows=windows,
                state=report["independent_audit"]["state"], win=report["independent_audit"]["win"],
                recorded_categories=recorded, read_only_categories=projected, context_experiments=summary,
                conditional_history=history_report(steps),
                scoped_control=control_report(steps),
                action_coverage={"ACTION"+str(k): report["action_coverage"].get(k, dict(
                    predecessors=0, legal_parameters=0, dispatched=0, unvisited=0, distinct_commands=0))
                    for k in range(1, 8)})


def public_action_categories(public, report):
    """Use the same verified windows, with output restricted to actions and their coverage."""
    result = compact_windows(public, report)
    return {key: result[key] for key in ("scope", "game", "through", "provenance", "resets", "action_coverage",
                                         "recorded_categories", "read_only_categories")}
