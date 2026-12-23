"""Collect each fixed game once, then verify its public files without another command."""
import argparse
import datetime
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

from tddesc_tools.resource_watch import watch_resources
from tests.bench.v21_cross_family_invention import MANIFEST, load
from tests.bench.v21_fresh_sources import FRESH_SEAL, checksum, preregistration

AGENT = Path("config/v14_public25.toml")
BUILD_FILES = (AGENT, Path("config/stitch.toml"), Path("julia/TddESCat/Manifest.toml"),
               Path("target/release/tddesc-stitch"), Path("target/release/factor-kernel"))
PYTHON = [sys.executable, "-B", "-u"]
ENTRY = [*PYTHON, "-m", "scripts.v14_public_validation"]


def timestamp():
    return datetime.datetime.now().astimezone().isoformat()


def write_new(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", *args], text=True).strip()


def identity():
    if git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Capture requires a clean worktree")
    return dict(sha=git("rev-parse", "HEAD"), machine=platform.node(),
                inputs={str(p): checksum(p) for p in BUILD_FILES}, python=sys.executable,
                julia=shutil.which("julia"))


def jobs(root, bundle):
    rule = preregistration()
    if checksum(AGENT) != rule["agent_sha256"]:
        raise ValueError("Agent config changed")
    sources = {e["game"]: e["source"] for e in load(MANIFEST)["groups"]}
    return [dict(stage=g["stage"], game=name, budget=rule["ordinary_budget"], source=sources[name],
                 bundle=str(bundle), path=str(root/"cases"/name)) for g in rule["groups"] for name in g["games"]]


def commands(job, logs):
    case, game = Path(job["path"]), job["game"]
    public = case/game/"public"
    return {
        "capture": [*ENTRY, "diagnostic", "--game", game, "--budget", str(job["budget"]), "--agent", AGENT,
                    "--bundle", job["bundle"], "--output", case, "--v19-report", logs/"v19.json"],
        "verified": [*ENTRY, "verify-diagnostic", "--capture", case, "--output", logs/"verified.json",
                     "--check-windows", "--recheck-context", "--recheck-categories", "--recheck-discovery"],
        "audit": [*PYTHON, "tests/bench/v21_effect_task_replay.py", public],
        "invention": [*PYTHON, "tests/bench/v21_effect_invention.py", public],
        "membership": [*PYTHON, "tests/bench/v21_member_live.py", public],
        "checkpoints": [*PYTHON, "-m", "scripts.v21_member_checkpoints", public],
    }


def launch(logs, job, name, command):
    args = ["/usr/bin/time", "-v", "-o", logs/(name+".usage"), *command]
    write_new(logs/(name+".command.json"), dict(start=timestamp(), argv=list(map(str, args))))
    with (logs/(name+".log")).open("xb") as stream:
        with subprocess.Popen(args, stdout=stream, stderr=subprocess.STDOUT) as proc:
            with watch_resources(logs, proc.pid, name) as watcher:
                status = proc.wait()
                if status and watcher is not None:
                    watcher.write("alert", reason="child_failed", code=status)
    write_new(logs/(name+".exit.json"), dict(stop=timestamp(), status=status))
    print(timestamp(), job["game"], name, status, flush=True)
    return status


def capture(root, job, build):
    logs = root/"logs"/job["game"]
    logs.mkdir()
    case = Path(job["path"])
    if identity() != build or case.exists():
        raise ValueError("Build changed or capture already attempted")
    (logs/"public-path").write_text(str(case/job["game"]/"public")+"\n")
    print(timestamp(), job["game"], "start", flush=True)
    result = {}
    for name, command in commands(job, logs).items():
        result[name] = launch(logs, job, name, command)
        if name == "capture" and result[name]:
            break
    same = identity() == build and (case/"identity.json").is_file()
    if same:
        actual = json.loads((case/"identity.json").read_bytes())
        source = case/job["game"]/"public"/"arc-source.json"
        same = (actual["git_commit"] == build["sha"] and actual["game"] == job["game"]
                and actual["ordinary_action_budget"] == job["budget"]
                and actual["agent_template"] == build["inputs"][str(AGENT)]
                and source.is_file() and checksum(source) == job["source"])
    write_new(logs/"result.json", dict(build=same, exit_codes=result))
    return same and not any(result.values())


def collect(root, bundle):
    task_list = jobs(root, bundle)
    build = identity()
    root.mkdir()
    (root/"logs").mkdir()
    (root/"cases").mkdir()
    write_new(root/"batch.json", dict(start=timestamp(), build=build, registration=FRESH_SEAL,
                                      slots=1, jobs=task_list))
    results = {}
    for task in task_list:
        game = task["game"]
        try:
            results[game] = capture(root, task, build)
        except Exception as exc:
            print(timestamp(), game, "interrupted", repr(exc), flush=True)
            results[game] = False
    write_new(root/"status.json", dict(stop=timestamp(), games=results))
    return all(results.values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    sys.exit(0 if collect(args.output.resolve(), args.bundle.resolve(strict=True)) else 1)
