"""Cold native Public25 with a separate monotonic playing window per game.

This module scores the prospective observer only after the original
controller and referee have closed. An observed prediction cannot act.
"""
from collections import Counter
from hashlib import file_digest
import json
import math
from pathlib import Path
import subprocess
import tomllib

from scripts.v14_public_windows import original_run_status
from scripts.v22_failure_algebra import require
from scripts.v22_prospective import audit, configured, read
from tddesc_tools.public_run import atomic_json
from tddesc_tools.toolchain import runtime_config

DAY = 86400
ROOT = Path(__file__).resolve().parents[1]


def slots(games, workers, cores, profile, template):
    """Only the clock may differ from the common native cold controller."""
    baseline = tomllib.loads((ROOT/"config/v21_common_public25.toml").read_text())
    baseline["execution"]["play_seconds"] = DAY
    require(len(set(games)) == len(games) == workers == 25 and
            template.resolve() == ROOT/"config/v22_public25_day.toml" and profile == baseline,
            "expected full, cold, one-day Public25")
    pool = sorted(set(cores))
    require(len(pool) >= workers, "insufficient native CPU affinity")
    return [",".join(map(str, pool[i*len(pool)//workers:(i+1)*len(pool)//workers]))
            for i in range(workers)]


def failed_slots(origin, selected, games, slots_by_game, official, profile, output, commit):
    """Select failed original workers only. Read no policy or cross-game learning."""
    origin = origin.resolve()
    require(selected and len(selected) == len(set(selected)) and set(selected) <= set(games),
            "specify distinct failed game versions")
    require(not output.resolve().is_relative_to(origin), "do not write inside the original campaign")
    original = read(origin, "manifest.json")
    require(original["scope"] in ("cold_public25_day", "cold_failed_retest") and
            original["execution_mode"] == "native_host" and original["transport_retry"] is False and
            original["shared_evidence"] is False and original["method_authority"] is False and
            original["official_sources"] == official and original["profile_sha256"] == digest(profile) and
            original["wall_clock_budget_seconds"] == DAY and original["commit"] != commit and
            original["ordinary_action_budget"] == original["command_budget"] == "unlimited",
            "expected a prior frozen one-day run with the same profile and sources")
    report = read(origin, "public25.json" if original["scope"] == "cold_public25_day" else "retest.json")
    previous = {r["game_id"]: r for r in report["games"]}
    failed = {}
    for game in selected:
        require(game in original["game_ids"] and slots_by_game[game] == original["cpu_assignment"][game],
                "changed game or CPU assignment")
        row = previous[game]
        require(row["verdict"] == "UNVERIFIED" and row.get("worker_exit") not in (0, None),
                "selected game has not failed")
        folder = origin/game
        closed = read(folder/"grade", "campaign-result.json")
        status = read(folder/"public", "supervision.json")
        require(status.get("state") == "FAILED" and status["implementation_commit"] == original["commit"] and
                closed["verified"] is False and closed["started"] is True and
                closed["worker_exit"] != 0 and closed["game_id"] == game and
                row == dict(closed, verdict="UNVERIFIED") and closed["timed"]["complete"] is False,
                "only a closed, failed worker may start a new independent session")
        failed[game] = dict(confirmed=closed["confirmed_actions"],
                            result_sha256=digest(folder/"grade/campaign-result.json"),
                            supervision_sha256=digest(folder/"public/supervision.json"))
    return dict(origin_manifest=digest(origin/"manifest.json"), commit=original["commit"], failures=failed)


def clean():
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)
    require(not dirty, "timed campaign needs a frozen worktree")
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=ROOT).strip()


def validate_clock(clock, result, seconds, first, observed):
    require(clock["version"] == 1 and clock["state"] == "closed" and "failure" not in clock and
            clock["seconds"] == seconds and clock["clock"] == "monotonic", "unclosed play")
    count = result["confirmed_actions"]
    require(type(count) is int and count > 0 and count == result["actions"] ==
            clock["issued"] == clock["paid"] and clock["admissions"] == count + result["resets"] - 1,
            "not every admitted action has one receipt")
    start, cap, last, stop = (clock[k] for k in ("start_ns", "deadline_ns", "last_admitted_ns", "stop_ns"))
    require(all(type(n) is int and n > 0 for n in (start, cap, last, stop)) and
            math.isfinite(clock["start_unix"]) and cap-start == seconds*10**9 and
            last < cap and first <= start <= observed <= stop and last <= stop and
            clock["elapsed_ns"] == stop-start, "inconsistent play interval")
    expected = ("win" if result["state"] == "WIN" else
                "elapsed" if stop >= cap else "solver_stopped")
    require(clock["reason"] == expected and
            (expected != "win" or result.get("scorecard_win") is True), "wrong stop reason")
    return expected in ("elapsed", "win")


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def intervals(folder, report):
    """Retain the verified reviews, their tail and measured (non-replayed) costs."""
    windows = []
    with (folder/"ledger.jsonl").open("rb") as stream:
        for line in stream:
            item = json.loads(line)
            if item["kind"] == "review":
                windows.append(dict(through=item["step"], scores=item["record"]))
    count = report["counts"]["commands"]
    require([row["through"] for row in windows] == list(range(5, count+1, 5)), "missing full review")
    if count % 5:
        windows.append(dict(through=count, scores=report["tail"]))
    total = Counter()
    for item in windows:
        item["cost"] = Counter()
        total.update(item["scores"])
    require(dict(total) == report["counts"], "incomplete method tail")
    first = confirmed = None
    peak = 0
    with (folder/"bindings.jsonl").open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            if row["kind"] == "reset":
                continue
            peak = max(peak, row["process_peak_kib"])
            if row["step"] == 1:
                if row["kind"] == "issue":
                    first = row["time_ns"]
                else:
                    confirmed = row["time_ns"]
            windows[(row["step"]-1)//5]["cost"][row["kind"]+"_ns"] += row["elapsed_ns"]
    # The profile is included in the measured receipt time. Do not add it again.
    with (folder/"costs.jsonl").open("rb") as stream:
        for line in stream:
            row = json.loads(line)
            require(1 <= row["step"] <= count and row["elapsed_ns"] >= 0, "unbound method cost")
            cost = windows[(row["step"]-1)//5]["cost"]
            arm = "retained" if row["retained"] else "displaced"
            cost[arm+"_generation_ns"] += row["elapsed_ns"]
            cost[arm+"_generation_rows"] += row["rows"]
    return first, confirmed, peak, windows


def review(case, result, seconds=DAY):
    public = case/"public"
    folder = public/"method-observer"
    clock = read(public, "play-clock.json")
    require(result["verified"] is True and result["worker_exit"] == 0 and
            result["cold_start"] is True and result["same_session"] is True and
            result["budget_ordinary_actions"] is None and result["budget_commands"] == "unlimited",
            "cold public receipts or replay not verified")
    with configured(runtime_config(ROOT).with_name("action-category.toml")) as gate:
        evidence = audit(public, gate)
        native = gate.report()
    first, observed, peak, windows = intervals(folder, evidence)
    complete = validate_clock(clock, result, seconds, first, observed)
    require(evidence["counts"]["commands"] == result["confirmed_actions"] and
            not evidence["authority"], "method observer scope drift")
    details = dict(windows=windows, transcript=evidence["transcript"], native=native,
                   files={path.name: digest(path) for path in folder.iterdir() if path.is_file()})
    destination = case/"grade"/"method-audit.json"
    atomic_json(destination, details)
    return dict(audited=True, complete=complete, clock=clock, counts=evidence["counts"],
                process_peak_kib=peak, audit_sha256=digest(destination))


def launch(case, row, identity):
    public = case/"public"
    state = original_run_status(public)
    require(state.get("state") == "FINISHED", f"campaign worker did not finish ({state.get('state')})")
    require(state.get("launch_identity") == "verified" and
            state["implementation_commit"] == identity["commit"] and
            state["learning_build"] == identity["learning_build"] and
            state["launch_mode"] == "fresh" and state["execution_mode"] == "native_host" and
            row["game_id"] == case.name == read(public, "arc-source.json")["game_id"],
            "unbound campaign launch")
    settings = tomllib.loads((public/"agent.toml").read_text())
    require(settings["execution"]["play_seconds"] == identity["wall_clock_budget_seconds"] and
            settings["execution"]["max_public_commands"] == "unlimited" and
            "max_ordinary_actions" not in settings["execution"] and "prior_evidence" not in settings["learning"],
            "limited or warm case")
    return state["config_sha256"]


def reflection(case, row, identity):
    from scripts.v19_reflection_audit import reflection_report

    report = reflection_report(case/"public")
    require(report["implementation"] == identity["commit"] and
            report["ordinary"] == row["confirmed_actions"] and report["resets"] == row["resets"],
            "introspection reviewed a different game prefix")
    target = case/"grade/introspection-audit.json"
    atomic_json(target, report)
    return dict(status=report["status"], structural=report["structural"], rechecked=report["rechecked"],
                windows=len(report["windows"]), audit_sha256=digest(target))


def finish(case, result, identity):
    # An inconclusive structural check must remain visible even when the
    # referee and both predictive transcripts verify independently.
    row = dict(result)
    try:
        config_hash = launch(case, row, identity)
        row["timed"] = dict(review(case, row), config_sha256=config_hash)
    except Exception as error:
        row["timed"] = dict(audited=False, complete=False, error=f"{type(error).__name__}: {error}")
        # Preserve the original cause and the last counts for diagnosis only.
        # An incomplete or malformed clock cannot enter summary() as evidence.
        if (case/"public/play-clock.json").is_file():
            try:
                clock = read(case/"public", "play-clock.json")
                if clock.get("state") == "failed":
                    row["timed"]["diagnostic"] = {key: clock.get(key) for key in
                                                   ("failure", "admissions", "issued", "paid", "stop_ns")}
            except Exception as exc:
                row["timed"]["diagnostic_error"] = f"{type(exc).__name__}: {exc}"
    try:
        row["introspection"] = reflection(case, row, identity)
    except Exception as error:
        row["introspection"] = dict(status="missing", error=f"{type(error).__name__}: {error}")
    atomic_json(case/"grade/campaign-result.json", row)
    return row


def summary(rows):
    counts = Counter()
    starts, ends = [], []
    audited = elapsed = wins = stopped = 0
    for result in rows:
        timed = result.get("timed", {})
        if not timed.get("audited"):
            continue
        audited += 1
        counts.update(timed["counts"])
        clock = timed["clock"]
        starts.append(clock["start_ns"])
        ends.append(clock["stop_ns"])
        elapsed += int(clock["reason"] == "elapsed")
        wins += int(clock["reason"] == "win")
        stopped += int(clock["reason"] == "solver_stopped")
    overlap = max(0, min(ends)-max(starts)) if audited else 0
    reviews = Counter(r.get("introspection", {}).get("status", "missing") for r in rows)
    return dict(audited=audited, elapsed=elapsed, wins=wins, stopped_early=stopped, introspection=reviews,
                unverified=len(rows)-audited, counts=dict(counts),
                overlap_ns=overlap, complete=elapsed+wins == 25 and overlap > 0)
