"""Audit V21 windows through the last settled receipt of a native Public25 run."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tomllib

from scripts.v14_public_validation import audit_game
from scripts.v14_public_windows import public_action_window_report
from scripts.v19_action_category import checked_observation, project_categories
from scripts.v19_control_lineages import control_report
from scripts.v19_recursive_review import recursive_report
from scripts.v20_target_audit import load, require
from scripts.v21_public25 import SUITE
from scripts.v21_queries import audit

OBSERVATION = 300


def check_manifest(manifest):
    games = tomllib.loads(SUITE.read_text())["game_ids"]
    require(len(set(games)) == len(games) == 25 and manifest["game_ids"] == games
            and manifest["execution_mode"] == "native_host"
            and manifest["command_budget"] == manifest["ordinary_action_budget"] == "unlimited"
            and manifest["wall_clock_budget_seconds"] is None, "Expected an unlimited native Public25 manifest")
    return games


def window_counts(rows):
    service = [p for r in rows for p in r["service"]]
    require(len(service) == sum(r["proposals"] for r in rows), "Incomplete proposal history")
    return dict(actions=len(rows), patterns=Counter(r["pattern"] for r in rows),
                proposals=len(service), selected=sum(r["selected"] for r in rows),
                served=sum(r["served"] for r in rows),
                offered_actions=Counter(p["action"]["id"] for p in service),
                candidate_ready=sum(p["ready"] for p in service),
                in_round=sum(p["in_round"] for p in service),
                reopened=sum(p["reopened"] for p in service),
                reopened_in_round=sum(p["in_round"] and p["reopened"] for p in service),
                dispatched_actions=Counter(r["action"]["id"] for r in rows),
                primary_when_unserved=Counter(r["primary"] for r in rows if r["proposals"] and not r["served"]),
                game_over_steps=[r["step"] for r in rows if r["state"] == "GAME_OVER"],
                changes=Counter(change for r in rows for change in r["changes"]),
                changed=sum(r["changed"] for r in rows),
                blockers=Counter(reason for r in rows for reason in r["blockers"]),
                answers=Counter(status for r in rows for status in r["answers"]),
                peak_levels=max((r["levels"] for r in rows), default=None))


def split_windows(rows):
    windows = []
    for start in range(0, len(rows), 5):
        end = min(start + 5, len(rows))
        windows.append(dict(first=start+1, last=end, complete=end-start == 5, **window_counts(rows[start:end])))
    return dict(first_300=window_counts(rows[:OBSERVATION]), later=window_counts(rows[OBSERVATION:]),
                reached_300=len(rows) >= OBSERVATION, windows=windows)


def episodes(prefix, rows):
    """Compare paid command prefixes across adjacent RESETs, including click coordinates."""
    resets = [(i, e["event"]) for i, e in enumerate(prefix) if "step" not in e]
    require(resets and resets[0][0] == 0 and len(prefix) == len(rows) + len(resets),
            "Disconnected RESET and paid command history")
    starts = [position-i for i, (position, _) in enumerate(resets)] + [len(rows)]
    previous = []
    result = []
    for i, (_, reset) in enumerate(resets):
        start, end = starts[i:i+2]
        current = rows[start:end]
        common = 0
        for old, new in zip(previous, current):
            if old["action"] != new["action"]:
                break
            common += 1
        result.append(dict(reset=reset, first=start+1 if current else None, last=end if current else None,
                           same_command_prefix=common if previous and current else None,
                           **window_counts(current)))
        previous = current
    return result


def intervention(row, queries, isolated):
    category = row["audit"]["recursive_discovery"]["category"]
    require(category["target"] == row["event"], "Category detached from confirmed command")
    query = queries.pop(row["event"], None)
    action = row["receipt"]["action"]
    # A dispatch isolated during unfinished work can still use an ordinary action ID.
    raw = isolated.pop(row["event"], None)
    require((query is None and raw == action) or (raw is None and query is not None and query["action"] == action),
            "Missing or mismatched V21 query for a confirmed command")
    item = query or {}
    return dict(step=row["step"], event=row["event"], action=action, pattern=category["status"],
                isolated_dispatch=raw is not None,
                state=row["receipt"]["public"]["after"]["state"],
                primary=item.get("primary"), service=item.get("service", []), served=item.get("served", 0),
                changes=[a["change"] for a in item.get("attempts", ())],
                proposals=item.get("proposals", 0), selected=item.get("selected", 0),
                changed=item.get("changed", False), without=item.get("without"),
                blockers=[a["reason"] for a in item.get("attempts", ()) if a["reason"] != "ready"],
                answers=[a["status"] for a in item.get("answers", ())],
                levels=row["receipt"]["public"]["after"]["levels_completed"])


def dimension_windows(public, game, report, checked, control):
    """Only a fully settled snapshot can supply the exact action and reader layers."""
    from scripts.v19_action_coverage import action_coverage
    from scripts.v21_click_readers import audit_capture
    from scripts.v21_command_windows import command_evidence

    head = report["audited_head"]
    if report["independent_audit"]["ordinary"] != report["confirmed_ordinary"]:
        return dict(status="pending_review", through=head)
    if not report["confirmed_ordinary"]:
        return dict(status="no_ordinary_action", through=head)
    if checked["isolated_dispatches"]:
        return dict(status="incomplete_dispatch_contracts", through=head,
                    isolated_dispatches=sorted(checked["isolated_dispatches"]))
    coverage = action_coverage(public, report)
    recorded = audit_capture(public, game)
    require(coverage["independent_model_complete"] and coverage["game"] == game
            and recorded["build"] == report["supervision"]["solver_source_sha256"]
            and recorded["commit"] == coverage["build"] == report["supervision"]["implementation_commit"]
            and recorded["resets"] == coverage["resets"] == len(report["confirmed_resets"])
            and recorded["cognitive_manifest"] == coverage["origin"]["manifest"] == head["manifest"]
            and len(recorded["trace"]) == coverage["ordinary"] == report["confirmed_ordinary"],
            "Dimension layers do not refer to a single verified snapshot")
    result = command_evidence(public, recorded, coverage, control, coverage["windows"], lineage=True)
    return dict(status="audited_layers", through=head, chain=recorded["event_chain"],
                **dimension_ranges(result["trace"]), **result)


def dimension_ranges(trace):
    from scripts.v21_command_windows import layers

    def section(rows):
        return dict(actions=len(rows), domains=layers(rows)) if rows else None

    return dict(first_300=section(trace[:OBSERVATION]), later=section(trace[OBSERVATION:]))


def inspect(public, game, manifest, *, dimensions=False):
    if not (public / "learning/cognitive-current.json").exists():
        return dict(status="no_committed_snapshot")
    report = public_action_window_report(public, audit_game)
    if report["audit_status"] != "audited_prefix":
        return dict(status=report["audit_status"], confirmed=report["confirmed_ordinary"])
    origin = report["supervision"]
    require(origin["launch_identity"] == "verified" and report["game"] == game
            and origin["implementation_commit"] == manifest["commit"]
            and origin["solver_source_sha256"] == manifest["solver_source_sha256"]
            and not load(public / "learning/session.json")["frozen"], "Wrong native campaign origin")
    head = report["audited_head"]
    actions = [a for w in report["windows"] for a in w["actions"]]
    require([a["step"] for a in actions] == list(range(1, report["confirmed_ordinary"]+1)),
            "Missing or duplicated ordinary action")
    ordered = sorted([*report["confirmed_resets"], *actions],
                     key=lambda a: a["sequence"])
    prefix = [a for a in ordered if a["sequence"] <= head["sequence"]]
    require(prefix and prefix[-1]["event"] == head["event"], "Missing settled audit head")
    settled = [a for a in actions if a["sequence"] <= head["sequence"]]
    require(len(settled) == report["independent_audit"]["ordinary"]
            and all(a.get("audit") for a in settled), "Unreviewed commands in settled prefix")
    checked = audit(public, prefix=prefix)
    queries = {r["event"]: r for r in checked["trace"]}
    isolated = dict(checked["isolated_dispatches"])
    rows = [intervention(a, queries, isolated) for a in settled]
    require(not queries and not isolated, "Extra V21 query outside ordinary actions")
    steps = [a["audit"]["recursive_discovery"] for a in settled]
    # The online category may be weaker than the offline reconstruction.
    projected = project_categories(public, [dict(event=a["event"], response_sha256=a["response"]) for a in prefix])
    observations = projected["observations"]
    details = {obs["target"]: obs["detail"] for obs in observations if "detail" in obs}
    for step, observed in zip(steps, observations, strict=True):
        checked_observation(step["category"], observed, details=details)
    recursive_report(steps)
    control = control_report(steps)
    extra = {}
    if dimensions:
        extra["dimensions"] = dimension_windows(public, game, report, checked, control)
    return dict(**extra, status="audited_prefix", launch_state=report["supervision"]["state"],
                through=head, confirmed=report["confirmed_ordinary"], reviewed=len(rows),
                pending=report["confirmed_ordinary"]-len(rows), resets=len(report["confirmed_resets"]),
                control={k: control[k] for k in ("grants", "active_reencounters", "ready_reencounters",
                         "eligible_reencounters", "independently_refuted", "unread_adoptions",
                         "confirmed_reencounters", "grants_without_reencounter",
                         "selected_adoptions", "independently_supported")},
                **split_windows(rows), episodes=episodes(prefix, rows), trace=rows)


def progress(root, *, dimensions=False):
    manifest = load(root / "manifest.json")
    games = check_manifest(manifest)
    results = {}
    for game in games:
        try:
            results[game] = inspect(root / game / "public", game, manifest, dimensions=dimensions)
        except (AssertionError, KeyError, IndexError, TypeError, ValueError, RuntimeError, OSError) as exc:
            results[game] = dict(status="error", error=f"{type(exc).__name__}: {exc}")
    return dict(scope="public25_prefix_only", commit=manifest["commit"], build=manifest["solver_source_sha256"],
                audited_games=sum(v["status"] == "audited_prefix" for v in results.values()),
                reviewed=sum(v.get("reviewed", 0) for v in results.values()),
                reached_300=sum(v.get("reached_300", False) for v in results.values()),
                errors=[k for k, v in results.items() if v["status"] == "error"], games=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--dimensions", action="store_true",
                        help="Audit all action layers and query lineages on fully reviewed prefixes")
    args = parser.parse_args()
    result = progress(args.campaign, dimensions=args.dimensions)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    raise SystemExit(int(bool(result["errors"])))
