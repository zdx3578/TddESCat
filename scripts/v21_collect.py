"""Run all official bounded captures through the native diagnostic entry, then audit the selected attempts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import time_ns
import tomllib

from scripts.v14_public_validation import diagnostic_report_path, read_diagnostic_report
from scripts.v18_public_pair import selected_public
from scripts.v21_public25 import SUITE, batch
from tddesc_tools.resource_watch import watch_resources

ROOT = SUITE.parents[2]
AGENT = ROOT / "config/v14_public25.toml"
BUDGET = 300


def plan():
    suite = tomllib.loads(SUITE.read_text())
    games = suite["game_ids"]
    if len(games) != 25 or len(set(games)) != 25 or any(Path(g).name != g or not g for g in games):
        raise ValueError("Invalid public suite")
    source = (SUITE.parent / suite["offline_bundle"]).resolve()
    if not source.is_dir() and (ROOT / ".git").is_file():
        common = subprocess.check_output(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                         cwd=ROOT, text=True).strip()
        source = (Path(common).parent / SUITE.parent.relative_to(ROOT) / suite["offline_bundle"]).resolve()
    return games, source


def arguments(stage, game, capture, reports, *, bundle=None, public=None):
    common = [sys.executable, "-B", "-u", "-m", "scripts.v14_public_validation", stage]
    if stage == "diagnostic" and bundle is not None:
        return [*common, "--game", game, "--budget", str(BUDGET), "--agent", str(AGENT),
                "--bundle", str(bundle), "--output", str(capture)]
    dest = str(reports / f"{stage}.json")
    if stage == "verify-diagnostic":
        return [*common, "--capture", str(capture), "--output", dest, "--check-windows",
                "--recheck-context", "--recheck-categories", "--recheck-discovery"]
    if stage in ("windows", "action-categories") and public is not None:
        return [*common, "--public", str(public), "--output", dest]
    raise ValueError("Invalid stage or missing selected attempt")


def save(path, value):
    pending = path.with_suffix(".part")
    pending.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    pending.replace(path)


def invoke(stage, argv, report):
    record = {"start_ns": time_ns(), "argv": argv}
    save(report / f"{stage}.command.json", record)
    with (report / f"{stage}.log").open("xb") as stream:
        process = subprocess.Popen(argv, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
        with watch_resources(report, process.pid, stage):
            code = process.wait()
    record.update(returncode=code, end_ns=time_ns())
    save(report / f"{stage}.command.json", record)
    return code


def collect_one(game, directory, report, bundle, *, execute=invoke):
    capture = directory / game
    out = report / game
    out.mkdir()
    row = dict(game=game, capture=str(capture), budget=BUDGET, stages={})
    receipt = out / "status.json"

    def run(stage, public=None):
        if capture.exists() and stage == "diagnostic":
            raise FileExistsError("Retain existing capture without sending commands")
        row.update(status="running", stage=stage)
        save(receipt, row)
        cmd = arguments(stage, game, capture, out, bundle=bundle, public=public)
        code = execute(stage, cmd, out)
        row["stages"][stage] = code
        save(receipt, row)

    try:
        run("diagnostic")
        if not diagnostic_report_path(capture).is_file():
            row["status"] = "unsealed"
        else:
            data = read_diagnostic_report(capture)
            env = data.get("environment_run")
            if not env:
                row.update(status="failed", failure=data.get("v18_origin"))
            else:
                identity = json.loads((capture / "identity.json").read_bytes())
                if (identity["game"] != game or identity["ordinary_action_budget"] != BUDGET
                        or identity.get("diagnostic_overrides")):
                    raise ValueError("Wrong game, altered profile or budget")
                public = selected_public(capture, identity, env)
                row.update(public=str(public), commit=identity["git_commit"])
                for stage in ("verify-diagnostic", "windows", "action-categories"):
                    run(stage, public)
                row["status"] = "failed" if any(row["stages"].values()) else "audited"
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, AssertionError, subprocess.SubprocessError) as exc:
        row.update(status="failed", failure=f"{type(exc).__name__}: {exc}")
    save(receipt, row)
    print(game, row["status"], flush=True)
    return row


def collect(directory, report, bundle=None, jobs=1):
    games, default_bundle = plan()
    if jobs < 1 or jobs > len(games):
        raise ValueError("Invalid worker count")
    directory, report = directory.resolve(), report.resolve()
    if directory.is_relative_to(report) or report.is_relative_to(directory) or directory.exists() or report.exists():
        raise ValueError("Use separate fresh output directories")
    source = (bundle or default_bundle).resolve()
    if not (source / "offline_public_games_manifest.json").is_file():
        raise FileNotFoundError(source)
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT):
        raise RuntimeError("Capture requires a pinned clean build")
    report.mkdir(parents=True)
    directory.mkdir(parents=True)
    seal = dict(commit=commit, games=games, budget=BUDGET, bundle=str(source), workers=jobs,
                agent=hashlib.sha256(AGENT.read_bytes()).hexdigest(), build_root=str(ROOT))
    save(report / "manifest.json", seal)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        rows = list(pool.map(lambda game: collect_one(game, directory, report, source), games))
    save(report / "collection.json", rows)
    complete = batch(directory, report / "batch")
    return complete and all(r["status"] == "audited" and r["commit"] == commit for r in rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    raise SystemExit(0 if collect(args.directory, args.report, args.bundle, args.jobs) else 1)
