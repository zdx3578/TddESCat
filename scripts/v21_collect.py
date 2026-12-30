"""Run all official bounded captures through the native diagnostic entry, then audit the selected attempts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from time import time_ns
import tomllib
import zlib

if __name__ == "__main__":
    source = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(source / "python/src"), str(source)]

from scripts.v14_public_validation import diagnostic_report_path, read_diagnostic_report
from scripts.v18_public_pair import selected_public
from scripts.v21_capture_identity import (
    AGENT, COMMON_PROFILE, PROFILE, ROOT, STAGES, SUITE, attempt_ledger, budget, capture_identity, runtime_template,
    original_case, require_original, action_category_identity,
)
from scripts.v21_public25 import batch
from scripts import v22_window_archive as windows
from tddesc_tools.resource_watch import watch_resources

BUDGET = budget()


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


def arguments(stage, game, capture, reports, *, bundle=None, public=None, limit=BUDGET, agent=AGENT, seal=None):
    common = [sys.executable, "-B", "-u", "-m", "scripts.v14_public_validation", stage]
    if stage == "diagnostic" and bundle is not None:
        from scripts.v22_search_config import arguments as search_args
        return [*common, "--game", game, "--budget", str(limit), "--agent", str(agent),
                "--bundle", str(bundle), "--output", str(capture), *search_args(capture, agent, seal)]
    dest = str(reports / f"{stage}.json")
    if stage == "verify-diagnostic":
        return [*common, "--capture", str(capture), "--output", dest, "--check-windows",
                "--recheck-context", "--recheck-categories", "--recheck-discovery"]
    if stage in ("windows", "action-categories") and public is not None:
        if stage == "windows" and windows.report_name(seal) == windows.ARCHIVE:
            return [*common, "--public", str(public), "--seal-windows", "--output", str(reports/windows.ARCHIVE)]
        if stage == "action-categories" and (seal or {}).get("category_progress_version") == 1:
            return [*common, "--public", str(public), "--audit-progress", str(reports/"action-categories.progress.jsonl"),
                    "--output", dest]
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


def collect_one(game, directory, report, bundle, *, execute=invoke, seal=None, agent=AGENT):
    capture = directory / game
    out = report / game
    out.mkdir()
    limit = seal["budget"] if seal is not None else BUDGET
    row = dict(game=game, capture=str(capture), budget=limit, stages={})
    receipt = out / "status.json"

    def run(stage, public=None):
        if capture.exists() and stage == "diagnostic":
            raise FileExistsError("Retain existing capture without sending commands")
        row.update(status="running", stage=stage)
        save(receipt, row)
        cmd = arguments(stage, game, capture, out, bundle=bundle, public=public, limit=limit, agent=agent, seal=seal)
        code = execute(stage, cmd, out)
        row["stages"][stage] = code
        if stage == "windows" and code == 0 and windows.report_name(seal) == windows.ARCHIVE:
            row["window_archive"] = windows.verify(out, seal)
        if stage == "action-categories" and code == 0 and (seal or {}).get("category_progress_version") == 1:
            from tests.bench.v22_action_category_progress import measured_run
            row["category_measurements"] = measured_run(public, out, game)
        save(receipt, row)

    try:
        run("diagnostic")
        data = read_diagnostic_report(capture) if diagnostic_report_path(capture).is_file() else None
        row["original"] = original_case(capture, game, seal, report=data)
        save(receipt, row)
        if not diagnostic_report_path(capture).is_file():
            row["status"] = "unsealed"
        else:
            env = data.get("environment_run")
            if not env:
                row.update(status="failed", failure=data.get("v18_origin"))
            else:
                identity = json.loads((capture / "identity.json").read_bytes())
                if (identity["game"] != game or identity["ordinary_action_budget"] != limit
                        or identity.get("diagnostic_overrides")):
                    raise ValueError("Wrong game, altered profile or budget")
                public = selected_public(capture, identity, env)
                row.update(public=str(public), commit=identity["git_commit"])
                del data, env
                for stage in STAGES[1:]:
                    run(stage, public)
                row["status"] = "failed" if any(row["stages"].values()) else "audited"
                if row["status"] == "audited":
                    require_original(original_case(capture, game, seal), game, limit, row)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, AssertionError, EOFError, zlib.error,
            subprocess.SubprocessError) as exc:
        row.update(status="failed", failure=f"{type(exc).__name__}: {exc}")
        if "original" not in row and "diagnostic" in row["stages"]:
            try:
                row["observed_attempts"] = attempt_ledger(capture, game)
            except (ValueError, KeyError, TypeError, OSError) as error:
                row["unread_attempts"] = str(error)
    save(receipt, row)
    print(game, row["status"], flush=True)
    return row


def collect(directory, report, bundle=None, jobs=1, *, profile=PROFILE):
    games, default_bundle = plan()
    if jobs < 1 or jobs > len(games):
        raise ValueError("Invalid worker count")
    directory, report = directory.resolve(), report.resolve()
    if directory.is_relative_to(report) or report.is_relative_to(directory) or directory.exists() or report.exists():
        raise ValueError("Use separate fresh output directories")
    source = (bundle or default_bundle).resolve()
    if not (source / "offline_public_games_manifest.json").is_file():
        raise FileNotFoundError(source)
    limit = budget(profile)
    agent = runtime_template(profile)
    backend = action_category_identity(probe=True)
    seal = capture_identity(source, games, profile=profile)
    if seal["native_action_category"] != backend:
        raise ValueError("Native CAP backend changed after preflight")
    if seal["budget"] != limit:
        raise ValueError("Budget changed during startup")
    report.mkdir(parents=True)
    directory.mkdir(parents=True)
    save(report / "manifest.json", dict(seal, workers=jobs))
    save(directory / "collection-start.json", seal)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        rows = list(pool.map(lambda game: collect_one(game, directory, report, source, seal=seal, agent=agent), games))
    save(report / "collection.json", rows)
    ending = capture_identity(source, games, profile=profile)
    save(directory / "collection-end.json", dict(ending=ending, rows=rows))
    if ending != seal:
        raise ValueError("Native collection identity changed before aggregation")
    return batch(directory, report / "batch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--common-actions", action="store_true",
                        help="Use the shared longer budget including room for isolated actions")
    parser.add_argument("--native-cap", action="store_true",
                        help="Check action-category.toml immediately (native CAP is required for all live learners)")
    args = parser.parse_args()
    if args.native_cap:
        try:
            action_category_identity()
        except (ValueError, OSError) as exc:
            parser.error(str(exc))
    selected = COMMON_PROFILE if args.common_actions else PROFILE
    raise SystemExit(0 if collect(args.directory, args.report, args.bundle, args.jobs, profile=selected) else 1)
