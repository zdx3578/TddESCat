"""Run the two Public25 comparison games from the prepared baseline checkout."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys

if __name__ == "__main__":
    source = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(source / "python/src"), str(source)]

from scripts import evaluate_public25 as api
from tddesc_tools.storage import record_disk_usage


GAMES = ("lf52-271a04aa", "wa30-ee6fef47")



def main():
    with ExitStack() as scope:
        run_pair(scope)


def run_pair(scope):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bundle", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--candidate", required=True, type=Path)
    cli.add_argument("--baseline-revision", required=True, help="the exact native-capable baseline checkout commit")
    args = cli.parse_args()
    bundle, output, candidate = (p.resolve() for p in (args.bundle, args.output, args.candidate))
    ref = json.loads((candidate / "manifest.json").read_bytes())
    root = api.ROOT
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    if revision != args.baseline_revision or ref["execution_mode"] != "native_host":
        raise ValueError("Expected the pinned native baseline and native host candidate")
    suite = api.read_task(root / "config/acceptance/arc_public25.toml")
    if not set(GAMES) <= set(suite["game_ids"]) & set(ref["game_ids"]):
        raise ValueError("Paired game is missing")
    template = root / "config/v14_public25.toml"
    if (
        api.sha256_file(template) != ref["profile_sha256"]
        or api.sha256_file(bundle / "offline_public_games_manifest.json") != ref["catalog_sha256"]
    ):
        raise ValueError("Candidate and baseline inputs differ")
    available = sorted(os.sched_getaffinity(0) - set(ref["cpu_assignment"].values()))
    if len(available) < len(GAMES):
        raise ValueError("The two baseline cases need two additional CPUs")
    cpus = dict(zip(GAMES, available[: len(GAMES)], strict=True))
    runtime = api.runtime_paths(root)
    output.mkdir(parents=True, exist_ok=False)
    scope.enter_context(record_disk_usage(output))
    engine, policy = api.prepare_cases(output, GAMES, template, suite, bundle)
    if api.build_identity(root, engine) != ref["engine"] or api.sha256_file(policy) != ref["policy_sha256"]:
        raise ValueError("Candidate and baseline learning settings differ")
    api.atomic_json(
        output / "manifest.json",
        {
            "commit": revision,
            "execution_mode": "native_host",
            "game_ids": GAMES,
            "cpu_assignment": cpus,
            "command_budget": "unlimited",
            "ordinary_action_budget": ref.get("ordinary_action_budget"),
            "paired_candidate": str(candidate),
            "worktree_sha256": api.worktree_digest(root),
            "online_runtime": api.prepare_online_runtime(runtime),
            "profile_sha256": ref["profile_sha256"],
            "catalog_sha256": ref["catalog_sha256"],
        },
    )
    report = output / "public25.json"
    results = {}
    api.atomic_json(report, api.campaign_report(GAMES, results))
    with ThreadPoolExecutor(max_workers=len(GAMES)) as pool:
        pending = {
            pool.submit(
                api.evaluate_game, output / game, game, runtime, cpu=cpus[game]
            ): game
            for game in GAMES
        }
        for task in as_completed(pending):
            game = pending[task]
            try:
                row = task.result()
            except Exception as exc:
                row = {"game_id": game, "error": f"{type(exc).__name__}: {exc}"}
            row["verdict"] = api.game_verdict(row)
            results[game] = row
            api.atomic_json(report, api.campaign_report(GAMES, results))
            print(game, row["verdict"], flush=True)


if __name__ == "__main__":
    main()
