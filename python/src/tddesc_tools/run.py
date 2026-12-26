"""Run the configured verification task and retain evidence for each assertion."""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from hashlib import file_digest, sha256
from pathlib import Path
from uuid import uuid4

from .contracts import Contracts, schema_id
from .resource_watch import watch_resources
from .toolchain import run_output_root

# Only tasks with a real public source and a native checker are executable.
# Coverage declarations have no checker or subprocess entry point.
M1_PROCESS_IDS = tuple(f"P{i:02}" for i in range(2,25)) + tuple(f"I{i:02}" for i in range(1,8)) + (
    "I15","I11.constraint_protocol","frozen_interventions","public_effect_discrimination","restored_scientific_state",
    "competing_mechanisms","program_query_feedback","inherited_exact_computation","association_kernel")
M2_PROCESS_IDS = tuple(f"P{i:02}" for i in range(25,43)) + tuple(f"I{i:02}" for i in range(8,15)) + (
    "I16","abstract_control","compression_preservation_and_cost","learned_probabilistic_state","public_circuit_choice",
    "public_history_choice","public_program_revision","public_domain_revision","open_definition_reuse","stitch_growth")
KIND_IDS = {
    "real_public": ("public_learning_loop",),
    "arc_offline": ("public_learning_loop","P01"),
    "v14_public_process": ("public_learning_loop","P01",*M1_PROCESS_IDS),
    "autonomous_offline": ("autonomous_public_win",),
    "v14_public_replay": ("P43",),
    "v14_public_win": ("P44","P45","P46",*M2_PROCESS_IDS),
}
MODULES = {
    "real_public": "tests.bench.check_real_public",
    "arc_offline": "tests.bench.check_real_public",
    "v14_public_process": "tests.bench.check_v14_process",
    "autonomous_offline": "tests.bench.check_real_public",
    "arc_public25": "tests.bench.check_public25",
    "v14_public_replay": "tests.bench.v14_public_acceptance",
    "v14_public_win": "tests.bench.v14_public_acceptance",
}


def now():
    return datetime.now(timezone.utc).isoformat()


def write_artifact_index(run_dir):
    """Index the exact public receipts and verification files of a run."""
    entries = []
    index = run_dir / "public/artifact-index.json"
    for folder in ("public", "grade"):
        for path in sorted((run_dir / folder).rglob("*")):
            if path == index or not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(run_dir)
            if any(
                part.startswith(".") or part.endswith(".lock")
                for part in relative.parts
            ):
                continue
            if not path.resolve().is_relative_to(run_dir.resolve()):
                raise ValueError(f"Artifact path escapes its run directory: {relative}")
            with path.open("rb") as stream:
                entries.append(
                    {
                        "path": relative.as_posix(),
                        "bytes": path.stat().st_size,
                        "sha256": file_digest(stream, "sha256").hexdigest(),
                    }
                )
    write_json(index, {"schema_version": 1, "files": entries})


def read_task(path):
    path = path.resolve()
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    common = {"schema_version", "kind", "output_name"}
    paths = {"agent_config", "environment_config"}
    kind = data.get("kind")
    if kind not in MODULES:
        raise ValueError(f"Task has no native checker for original public evidence: {kind}")
    required = common.copy()
    if kind in ("real_public", "arc_offline", "v14_public_process", "autonomous_offline"):
        required.add("agent_config")
    if kind in ("arc_offline", "v14_public_process", "autonomous_offline"):
        required.add("environment_config")
    if kind in ("arc_offline", "v14_public_process", "autonomous_offline", "arc_public25", "v14_public_replay", "v14_public_win"):
        required.add("offline_bundle")
    if kind in ("v14_public_replay", "v14_public_win"):
        field = "actions_per_game" if kind == "v14_public_replay" else "workers"
        required.update(("agent_config", field))
        if type(data.get(field)) is not int or data[field] <= 0 or field == "workers" and data[field] > 25:
            raise ValueError(f"Invalid {field} for {kind}")
    if kind == "arc_public25":
        required.update(("game_ids", "environment_config", "actions_per_game"))
    if not required <= data.keys() or data.keys() - required - paths - {
        "timeout_seconds"
    }:
        raise ValueError(f"Invalid acceptance configuration keys: {path}")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("Unsupported acceptance configuration version")
    if not isinstance(data["output_name"], str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]*", data["output_name"]
    ):
        raise ValueError("Invalid output_name")
    if "timeout_seconds" in data:
        if type(data["timeout_seconds"]) is not int or data["timeout_seconds"] <= 0:
            raise ValueError("Invalid timeout_seconds")
    for field in data.keys() & paths:
        value = data[field]
        if not isinstance(value, str) or not value:
            raise ValueError(f"Invalid {field}")
        data[field] = (path.parent / value).resolve()
        if not data[field].is_file():
            raise ValueError(f"Missing {field}: {data[field]}")
    if kind in ("arc_offline", "v14_public_process", "autonomous_offline", "arc_public25", "v14_public_replay", "v14_public_win"):
        if not isinstance(data["offline_bundle"], str) or not data["offline_bundle"]:
            raise ValueError("Invalid offline_bundle")
        setting = Path(data["offline_bundle"])
        bundle = (path.parent / setting).resolve()
        if not setting.is_absolute() and not bundle.exists() and path.parent.parts[-2:] == ("config","acceptance"):
            primary = subprocess.run(["git","rev-parse","--path-format=absolute","--git-common-dir"],
                                     cwd=path.parent,capture_output=True,text=True)
            if primary.returncode == 0:
                common = Path(primary.stdout.strip()).parent
                shared = (common/"config/acceptance"/setting).resolve()
                if shared.is_dir():
                    bundle = shared
        data["offline_bundle"] = bundle
    if kind == "arc_public25":
        if type(data["actions_per_game"]) is not int or data["actions_per_game"] < 10:
            raise ValueError("Public25 requires at least 10 concrete actions per game")
        ids = data["game_ids"]
        if (
            not isinstance(ids, list)
            or len(ids) != 25
            or not all(
                isinstance(item, str) and re.fullmatch(r"[a-z0-9]{4}-[a-f0-9]{8}", item)
                for item in ids
            )
            or len({item[:4] for item in ids}) != 25
        ):
            raise ValueError("Expected 25 distinct versioned public game IDs")
    return data


def runtime_paths(root):
    from .toolchain import load_runtime

    return load_runtime(root)


def clean_environment():
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": str(Path.home()),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def julia_command(root, runtime, script, *args):
    return [
        runtime["julia"]["executable"],
        "--startup-file=no",
        f"--project={root / 'julia/TddESCat'}",
        script,
        *args,
    ]


def julia_environment(runtime, *, writable_depot=None):
    from .toolchain import julia_depot_path

    if writable_depot is not None:
        writable_depot.mkdir(parents=True, exist_ok=True)
    return {
        **clean_environment(),
        "JULIA_DEPOT_PATH": julia_depot_path(runtime, writable_depot),
        "JULIA_LOAD_PATH": "@:@stdlib",
    }


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


STATUS_EXIT = {"PASS": 0, "FAIL": 1, "BLOCKED": 3, "UNCOVERED": 4, "NOT_RUN": 5}


def aggregate_status(statuses):
    statuses = set(statuses)
    if not statuses or statuses - STATUS_EXIT.keys():
        return "FAIL"
    return next((s for s in ("FAIL","BLOCKED","UNCOVERED","NOT_RUN") if s in statuses), "PASS")


def append_status(run_dir, identifier, status, evidence, reason=None):
    if status not in STATUS_EXIT or status != "PASS" and not reason:
        raise ValueError(f"Invalid assertion status or missing reason for {identifier}")
    record = {"id":identifier,"status":status,"evidence":evidence,"reason":reason}
    with (run_dir / "grade/assertions.jsonl").open("a", encoding="utf-8") as output:
        output.write(json.dumps(record, ensure_ascii=False) + "\n")


def append_assertion(run_dir, identifier, passed, evidence, reason=None, *, uncovered=False):
    if uncovered and (passed is not None or not reason):
        raise ValueError("An uncovered obligation needs its actual observation gap")
    status = "UNCOVERED" if uncovered else "BLOCKED" if passed is None else "PASS" if passed else "FAIL"
    append_status(run_dir,identifier,status,evidence,reason or (None if passed else "worker_assertion"))


# The digest and the Git blob check enumerate the same production domain.
SOURCE_DIRECTORIES = ("config", "gap", "julia", "python", "protocol", "rust", "scripts", "tests", "third_party")
SOURCE_TOP_FILES = ("Cargo.lock", "Cargo.toml", "rust-toolchain.toml")
SOURCE_ROOTS = SOURCE_DIRECTORIES + SOURCE_TOP_FILES
_SOURCE_PREFIXES = tuple(os.fsencode(d)+b"/" for d in SOURCE_DIRECTORIES)
_SOURCE_NAMES = frozenset(map(os.fsencode, SOURCE_TOP_FILES))


def worktree_files(root, *, sources_only=False):
    names = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root,
    )
    for name in sorted(set(names.split(b"\0")) - {b""}):
        if sources_only and not (name.startswith(_SOURCE_PREFIXES) or name in _SOURCE_NAMES):
            continue
        path = root / os.fsdecode(name)
        if path.is_file():
            yield path


def worktree_digest(root, *, sources_only=False):
    digest = sha256()
    for path in worktree_files(root, sources_only=sources_only):
        digest.update(os.fsencode(path.relative_to(root)) + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def prepare_run_directory(path):
    """Accept a fresh directory or an empty tree with host-provisioned ACLs."""
    if path.is_symlink():
        raise ValueError("Acceptance directory cannot be a symlink")
    path.mkdir(parents=True,exist_ok=True)
    if any(entry.is_symlink() or not entry.is_dir() and entry.name != ".native-layout.lock"
           for entry in path.rglob("*")):
        raise ValueError(f"Acceptance directory contains artifacts from another run: {path}")


def expected_assertions(task):
    kind = task["kind"]
    expected = task["game_ids"] if kind == "arc_public25" else KIND_IDS[kind]
    if kind == "autonomous_offline":
        agent = tomllib.loads(task["agent_config"].read_text())
        if agent.get("planning", {}).get("relation_goals", False):
            expected = (*expected, "autonomous_learned_task")
        if agent["learning"].get("sequences", False):
            expected = (*expected, "autonomous_goal_program")
            if agent.get("planning", {}).get("relation_goals", False):
                expected = (*expected, "autonomous_learned_policy")
    return tuple(expected)


def run_task(root, config_path, task, run_dir, runtime):
    kind = task["kind"]
    if kind not in MODULES:
        raise ValueError(f"No native original-source checker for {kind}")
    expected = expected_assertions(task)
    from .isolation import prepare_native_case
    prepare_native_case(root,runtime,run_dir)
    environment = "real_public" if kind == "real_public" else "official_offline_http"
    contracts = Contracts(root / "protocol/v1")
    locks = {
        language: sha256((root / path).read_bytes()).hexdigest()
        for language, path in (
            ("python", "python/uv.lock"),
            ("julia", "julia/TddESCat/Manifest.toml"),
            ("rust", "Cargo.lock"),
        )
    }
    manifest = {
        "schema_version": 1,
        "suite_id": task["output_name"],
        "run_id": run_dir.name,
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True
        ).strip(),
        "worktree_sha256": worktree_digest(root),
        "config_sha256": sha256(config_path.read_bytes()).hexdigest(),
        "locks": locks,
        "environment": environment,
        "execution_mode": "native_host",
        "runner": {
            "pid": os.getpid(), "effective_uid": os.geteuid(), "effective_gid": os.getegid(),
            "python": str(Path(sys.executable).resolve()),
            "checker_python": str(Path(runtime["python"]["executable"]).resolve()),
            "checker": MODULES[kind],
        },
        "started_at": now(),
    }
    contracts.validate(schema_id("v1", "manifest"), manifest)
    write_json(run_dir / "public/manifest.json", manifest)
    from .suite import learning_build_identity

    build = learning_build_identity(root, runtime)
    write_json(run_dir / "public/source-identity.json", {
        "solver_source_sha256": build["source_sha256"], "learning_build": build,
    })
    write_json(run_dir/"grade/manifest.json",manifest)
    write_json(run_dir/"grade/source-identity.json",build)
    command = [
        runtime["python"]["executable"],
        "-m",
        MODULES[task["kind"]],
        str(config_path),
        str(run_dir),
    ]
    with (run_dir / "grade/process.log").open("wb") as log:
        with subprocess.Popen(
            command,
            cwd=root,
            env={**clean_environment(), "PYTHONPATH": str(root / "python/src"),
                 "TDDESC_STORAGE_PARENT": str(run_dir)},
            stdout=log,
            stderr=log,
            start_new_session=True,
        ) as proc, watch_resources(run_dir / "grade", proc.pid, "checker") as resources:
            try:
                exit_code = proc.wait(task.get("timeout_seconds"))
            except subprocess.TimeoutExpired:
                if resources is not None:
                    resources.write("alert", reason="checker_timeout", limit_seconds=task["timeout_seconds"])
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(8)
                except subprocess.TimeoutExpired:
                    if resources is not None:
                        resources.write("alert", reason="shutdown_timeout", limit_seconds=8)
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                exit_code = 124

    assertions = run_dir / "grade/assertions.jsonl"
    measurements = {}
    digests = {}
    if assertions.exists():
        for line in assertions.read_text(encoding="utf-8").splitlines():
            entry = json.loads(line)
            if entry["id"] in measurements:
                raise ValueError(f"Duplicate assertion: {entry['id']}")
            for evidence in entry["evidence"]:
                resolved = (run_dir / evidence).resolve()
                if not resolved.is_relative_to(run_dir):
                    entry.update(
                        status="FAIL",
                        reason="assertion_evidence_missing_or_outside_run",
                    )
                    continue
                files = (
                    sorted(path for path in resolved.rglob("*") if path.is_file())
                    if resolved.is_dir()
                    else [resolved]
                )
                if not files or any(
                    not path.is_file() or not path.resolve().is_relative_to(run_dir)
                    for path in files
                ):
                    entry.update(
                        status="FAIL",
                        reason="assertion_evidence_missing_or_outside_run",
                    )
                    continue
                for path in files:
                    name = path.relative_to(run_dir).as_posix()
                    if name not in digests:
                        with path.open("rb") as stream:
                            digests[name] = file_digest(stream, "sha256").hexdigest()
            measurements[entry["id"]] = entry
        write_json(run_dir / "grade/evidence-index.json", digests)
    verdicts = [
        {
            "id": member,
            "status": measurements.get(member, {}).get("status", "NOT_RUN"),
            "assertion_refs": ["grade/assertions.jsonl", "grade/evidence-index.json"]
            if member in measurements
            else [],
            "reason": measurements.get(member, {}).get(
                "reason", None if member in measurements else f"worker_exit_{exit_code}"
            ),
        }
        for member in expected
    ]
    frozen_valid = (json.loads((run_dir/"public/manifest.json").read_bytes()) == manifest
                    and json.loads((run_dir/"public/source-identity.json").read_bytes()).get("learning_build")==build)
    if not frozen_valid or build != learning_build_identity(root, runtime):
        for verdict in verdicts:
            verdict.update(status="FAIL", reason="build_or_public_manifest_changed_during_run")
    status = aggregate_status(v["status"] for v in verdicts)
    if set(measurements) != set(expected) or exit_code != STATUS_EXIT[status]:
        status = "FAIL"
    acceptance = {
        "schema_version": 1,
        "run_id": run_dir.name,
        "suite_id": task["output_name"],
        "status": status,
        "evidence_scope": "environment",
        "tasks": verdicts,
    }
    contracts.validate(schema_id("v1", "acceptance"), acceptance)
    write_json(run_dir / "public/acceptance.json", acceptance)
    report = [
        f"# {task['output_name']} 验证",
        "",
        f"总体状态为 {acceptance['status']}。执行退出码为 `{exit_code}`。",
        "",
        *[f"- `{entry['id']}` {entry['status']}" + (f" · {entry['reason']}" if entry["reason"] else "")
          for entry in verdicts],
    ]
    (run_dir / "public/report.md").write_text(
        "\n".join(report) + "\n", encoding="utf-8"
    )
    write_artifact_index(run_dir)
    print(f"{acceptance['status']} {run_dir}", flush=True)
    return STATUS_EXIT[status]


def main(*, root=None):
    root = Path.cwd() if root is None else root
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--jobs", type=int, default=1, help="Maximum independent suite tasks in flight")
    parser.add_argument(
        "--prerequisite", type=Path, help="The upstream run's public/acceptance.json"
    )
    args = parser.parse_args()
    config_path = args.config.resolve()
    header = tomllib.loads(config_path.read_text(encoding="utf-8"))
    suite = "tasks" in header
    if args.jobs < 1 or (not suite and args.jobs!=1):
        parser.error("--jobs requires a suite and a positive concurrency limit")
    task = read_task(config_path) if not suite else None
    if not suite and task["kind"] not in MODULES:
        parser.error(f"Unsupported task kind: {task['kind']}")
    runtime = runtime_paths(root) if not suite or header["tasks"] else None
    name = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_dir = (
        args.run_dir
        or run_output_root(root, config_path, header["artifact_root"] if suite else None)
        / f"{name}-{header['suite_id'] if suite else task['output_name']}-{uuid4().hex[:8]}"
    ).resolve()
    prepare_run_directory(run_dir)
    from .isolation import NativeAccessUnavailable, NativeAccessViolation
    from .storage import record_disk_usage

    with record_disk_usage(run_dir):
        if suite:
            from .suite import run_suite

            return run_suite(root, config_path, run_dir, runtime, args.prerequisite, jobs=args.jobs)
        try:
            return run_task(root, config_path, task, run_dir, runtime)
        except (NativeAccessUnavailable, NativeAccessViolation) as error:
            blocked = isinstance(error, NativeAccessUnavailable)
            print(f"{'BLOCKED' if blocked else 'FAIL'} {run_dir} · {error}", file=sys.stderr)
            return 3 if blocked else 1


if __name__ == "__main__":
    raise SystemExit(main())
