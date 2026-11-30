"""Confirm public actions while a real learning task is queued."""

import json
import sys
from dataclasses import replace
from functools import partial
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from time import monotonic
from unittest.mock import patch

from tddesc_env.bench.build import materialize, read_plan, scenes
from tddesc_tools import public_run
from tddesc_tools.isolation import environment_server
from tddesc_tools.run import append_assertion, read_task, runtime_paths, write_json
from tests.bench.check_association_recovery import verify_ledger
from tests.bench.check_core_learning import captured_rows
from tests.bench.check_online import online_config


def verify_worker_frontier(root, episode, public):
    def read(path):
        return json.loads(path.read_bytes())

    # Use a real frozen corpus from this run and the worker's explicit search
    # yield. Both attempts run the same binary in its production sandbox.
    candidates = sorted((episode / "learning").glob("job-*/output/learning-summary.json"))
    summary_file = max(candidates, key=lambda file: read(file)["total_heap_pops"])
    reference = read(summary_file)
    assert reference["total_heap_pops"] > 1
    source = summary_file.parent.parent
    job = public / "learning" / source.name
    copytree(source / "input", job / "input")
    identity = read(episode / "supervision.json")
    args = (root, public, root / "target/release/tddesc-stitch", identity["binary_sha256"],
            identity["policy_sha256"], identity["learning_memory_bytes"], None)

    def at_frontier():
        return any((job / "output/search-state").glob("round-*/latest.json"))

    paused_worker = partial(public_run.run_worker, pause_search_after=1)
    with patch.object(public_run, "run_worker", paused_worker):
        public_run.process_jobs(*args, set(), stop_requested=at_frontier)
    deferred = read(job / "worker-deferred.json")
    assert deferred["frontiers"] and not (job / "worker-status.json").exists()
    frozen = sha256((source / "input/manifest.json").read_bytes()).hexdigest()
    assert deferred["manifest"] == frozen
    public_run.process_jobs(*args, set())
    status = read(job / "worker-status.json")
    assert status["code"] in (0, 10), status
    assert sha256((job / "input/manifest.json").read_bytes()).hexdigest() == frozen
    restored = read(job / "output/learning-summary.json")
    for key in ("total_heap_pops", "termination_reason", "fixed_point"):
        assert restored[key] == reference[key]
    rounds = sorted((source / "output").glob("round-*/result.json"))
    assert rounds
    assert [q.parent.name for q in rounds] == [
        q.parent.name for q in sorted((job / "output").glob("round-*/result.json"))
    ]
    for result in rounds:
        previous = read(result)
        resumed = read(job / "output" / result.relative_to(source / "output"))
        for key in ("proofs", "calls", "definitions", "rewritten_programs", "cost", "round_metrics"):
            assert resumed[key] == previous[key]
    archived = list((job / "search-attempts").glob("attempt-*/search-state/round-*/latest.json"))
    assert archived
    return {"manifest": frozen, "rounds": len(rounds), "heap_pops": reference["total_heap_pops"],
            "frontier": archived[0].relative_to(public).as_posix()}


def main(config, run):
    root = Path.cwd()
    runtime = runtime_paths(root)
    task = read_task(config)
    plan = read_plan(task["judge_config"])
    base = next(
        scene
        for scene in scenes(plan, plan["training_seeds"][0])
        if scene.variant == "open-wide"
    )
    scene = replace(base, moves=((1, 1, 0),))
    games = run / "private/games"
    materialize(games, [scene])
    public = run / "public"
    path = public / "episode"
    path.mkdir()
    process_jobs = public_run.process_jobs
    evidence = {}
    held_since = None

    def hold_first_job(*args, **options):
        nonlocal held_since
        ready = path / "learning/job-000001/input/manifest.json"
        status = path / "learning/job-000001/worker-status.json"
        if ready.is_file() and not status.exists():
            if held_since is None:
                held_since = monotonic()
            events = captured_rows(path, "events")
            if len(events) < 4 and monotonic() - held_since < 15:
                return
            evidence["confirmed_before_worker"] = len(events) - 1
        process_jobs(*args, **options)

    with environment_server(
        root,
        runtime,
        task["environment_config"],
        games,
        run / "private/server",
        run / "grade/environment.log",
    ) as (url, _):
        cfg = path / "agent.toml"
        online_config(cfg, root, url, scene, budget=7, batch=2, background_search=True)
        with patch.object(public_run, "process_jobs", hold_first_job):
            assert public_run.supervise(root, cfg, path) == 0, (
                path / "solver.log"
            ).read_text()
    # The live action run returns before closing pure learning work.
    backlog = json.loads((path / "learning/deferred-tail.json").read_bytes())
    assert backlog["reason"] == "public_action_limit" and backlog["event"]
    files = [item for directory in ("commands", "events") for item in (path / directory).glob("*.json")]
    frozen_receipts = {item: item.read_bytes() for item in files}
    assert public_run.supervise(root, cfg, path, recovery=True) == 0, (path / "recovery.log").read_text()
    closed = json.loads((path / "learning/deferred-tail.json").read_bytes())
    assert closed["status"] == "settled" and closed["event"] == backlog["event"]
    assert not closed["pending_events"] and not closed["jobs"]
    assert frozen_receipts == {item: item.read_bytes() for directory in ("commands", "events")
                               for item in (path / directory).glob("*.json")}
    evidence["completed_offline"] = {
        "cutoff": closed["event"], "pending_at_end": backlog["pending_events"],
        "frozen_jobs": backlog["jobs"], "unchanged_commands": len(list((path / "commands").glob("*.json"))),
    }
    evidence.update(verify_ledger(path, scene, 6))
    evidence["restored_search"] = verify_worker_frontier(root, path, public / "recovery-search")
    assert evidence["confirmed_before_worker"] >= 3
    assert evidence["batch_sizes"] == [2, 2, 2]
    decisions = captured_rows(path, "decisions")
    assert decisions[2]["pending_learning_job"] == "job-000001"
    evidence["decision"] = decisions[2]["command_id"]
    write_json(public / "background.json", evidence)
    append_assertion(run, "background_learning", True, ["public/background.json"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*(Path(arg) for arg in sys.argv[1:])))
