"""Run P43 and P44 through the same public capture, replay and campaign gate."""

import json
from pathlib import Path
import subprocess
import sys
import tomllib
from types import SimpleNamespace

from scripts.evaluate_public25 import official_bundle, shared_public_campaign
from scripts.v14_public_validation import audit, audit_game, diagnostic
from scripts.check_v13_process import audit_case
from tddesc_tools.run import append_assertion, read_task, runtime_paths, write_json


def run_replay(root, task, run, bundle):
    settings = tomllib.loads(task["agent_config"].read_text())
    game = settings["environment"]["game_id"]
    trace = run / "capture"
    args = SimpleNamespace(game=game, budget=task["actions_per_game"], agent=task["agent_config"], bundle=bundle, output=trace)
    if diagnostic(root, args) != 0:
        raise RuntimeError("Official bounded reference trace contains no ordinary confirmed event")
    capture = json.loads((trace / "diagnostic.json").read_bytes())
    identity = json.loads((trace / "identity.json").read_bytes())
    assert identity["solver_sources"] == capture["solver_sources_at_end"]
    row = capture["environment_run"]
    public = trace / game / row.get("selected_attempt", "") / "public"
    independent = audit_case(public, game, row)
    assert independent["replay_verified"] and independent["states"].get("decisions_checked", 0) > 0
    report = audit_game(public, game)
    source = json.loads((public / "arc-source.json").read_bytes())
    assert source["game_id"] == game and source["environment"] == "official_offline_http"
    comparison = run / "grade/physical-replay"
    cmd = [runtime_paths(root)["python"]["executable"], "-m", "scripts.v14_public_replay", "--public", str(public),
           "--output", str(comparison), "--warm-repeats", "1", "--controller"]
    subprocess.run(cmd, cwd=root, check=True)
    result = json.loads((comparison / "comparison.json").read_bytes())
    assert result["H1_workload_equivalence"] and result["frozen_build"] and result["integration_tree_stable"]
    assert result["production_feedback_and_frozen_arbitration"]
    assert all(r["replayed_decisions"] == report["ordinary_actions"] for r in result["arms"].values())
    assert "supervisor_lock_to_first_confirmed_action_seconds" in report["startup"]
    assert all(s.get("durable_receipt_to_receipt_seconds") is not None for s in report["per_action"])
    summary = {"scope":"complete retained public prefix", "game":game, "source":source,
               "capture_seconds":row["capture_seconds"], "ordinary_actions":report["ordinary_actions"],
               "cold_supervisor_start":report["startup"],"per_action":report["per_action"], "online_stages":report["timing_seconds"],
               "learning_and_control":independent, "physical_replay":result}
    write_json(run / "grade/P43.json", summary)
    return True, ["grade/P43.json", "grade/physical-replay/comparison.json", "capture/identity.json", "capture/diagnostic.json"]


def run_wins(root, task, run, bundle):
    args = SimpleNamespace(agent=task["agent_config"], output=None, bundle=bundle, workers=task["workers"])
    _, campaign = shared_public_campaign(args)
    report = run / "grade/P44.json"
    result = audit(root, SimpleNamespace(campaign=campaign, output=report, agent=task["agent_config"], bundle=bundle))
    write_json(run / "public/campaign.json", {"directory":str(campaign), "manifest":"manifest.json",
                                            "scope":"per-game replayed transactions and scorecards"})
    evidence = ["grade/P44.json", "public/campaign.json"]
    audited = json.loads(report.read_bytes())
    for identifier in ("P45","P46"):
        passed = audited[identifier] == "PASS"
        append_assertion(run, identifier, passed, evidence, None if passed else "required_public_process_evidence_unverified")
    return result == 0, evidence


def main(config, run):
    root = Path(__file__).resolve().parents[2]
    task = read_task(config)
    suite = read_task(root / "config/acceptance/arc_public25.toml")
    declared = task["offline_bundle"]
    bundle = official_bundle(root, suite, declared if declared.is_dir() else None)
    win = task["kind"] == "v14_public_win"
    identifier = "P44" if win else "P43"
    try:
        success, evidence = (run_wins if win else run_replay)(root, task, run, bundle)
    except (AssertionError, OSError, KeyError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        path = run / "grade/verification-error.json"
        write_json(path, {"type":type(exc).__name__, "message":str(exc)})
        append_assertion(run, identifier, False, ["grade/verification-error.json"], "independent_public_verification_failed")
        raise
    append_assertion(run, identifier, success, evidence, None if success else "insufficient_independently_verified_public_wins")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main(*(Path(s).resolve() for s in sys.argv[1:])))
