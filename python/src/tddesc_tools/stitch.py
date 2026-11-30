"""Run a native E-Stitch worker against its frozen learning policy."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path
from time import sleep
from uuid import uuid4

from .contracts import Contracts, schema_id
from .isolation import (
    NativeAccessUnavailable, NativeAccessViolation, host_public, native_process, optional_time,
    role_environment, credential_options, stop_native_process, stop_native_unit, check_launch_access,
    public_bytes, public_stream, write_public_bytes,
)
from .run import runtime_paths

LEARNING_PROTOCOL = "tddescat.learn.v3"


def build_identity(root, binary):
    result = subprocess.run(
        [str(binary), "--identity"],
        check=True,
        capture_output=True,
        text=True,
        timeout=8,
    )
    pin = json.loads(result.stdout)
    files = [
        root / name
        for name in (
            "Cargo.toml",
            "Cargo.lock",
            "rust-toolchain.toml",
            "rust/bridge/Cargo.toml",
            "rust/bridge/build.rs",
            "third_party/egg-stitch/Cargo.toml",
            "third_party/egg-stitch/UPSTREAM.toml",
            "third_party/egg/Cargo.toml",
        )
    ]
    for directory in (
        "rust/bridge/src",
        "third_party/egg-stitch/src",
        "third_party/egg/src",
    ):
        files.extend(path for path in (root / directory).rglob("*") if path.is_file())
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    with binary.open("rb") as stream:
        built = hashlib.file_digest(stream, "sha256").hexdigest()
    if pin != {"build_sha256": digest.hexdigest(), "binary_sha256": built}:
        raise ValueError("Configured worker was built from different local sources")
    return pin


def worker_cgroup(unit, runtime):
    try:
        result = subprocess.run(
            ["systemctl", "--user", "show", "--property=ControlGroup", "--value", unit],
            capture_output=True,
            check=False,
            text=True,
            env=role_environment(runtime, "solver"), **credential_options(runtime, "solver"),
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, None
    control = result.stdout.strip()
    if result.returncode or not control.startswith("/"):
        return None, None
    root = Path("/sys/fs/cgroup")
    group = root / control.lstrip("/")
    limits = []
    for directory in (group, *group.parents):
        if not directory.is_relative_to(root):
            break
        try:
            value = (directory / "memory.max").read_text().strip()
        except FileNotFoundError:
            continue
        if value != "max":
            limits.append(int(value))
    return min(limits, default=None), group if group.is_dir() else None


def memory_snapshot(group):
    if group is None:
        return None
    try:
        events = (group / "memory.events").read_text().splitlines()
        counters = {key: int(value) for key, value in map(str.split, events)}
    except FileNotFoundError:
        return None
    try:
        peak = int((group / "memory.peak").read_text())
    except FileNotFoundError:
        peak = None
    return {"events": counters, "peak_bytes": peak}


def frozen_search_job(public, directory, contracts):
    raw = public_bytes(public, directory / "manifest.json")
    manifest = json.loads(raw)
    contracts.validate(schema_id("v3", "learn_job"), manifest)
    refs = {key: manifest["engine_pin"][key + "_sha256"] for key in ("binary", "build")}
    policy = None
    for key, field in (
        ("signature", "signature"), ("programs", "programs"), ("origins", "origins"),
        ("semantic_context", "semantic_context"), ("base_library", "initial_library"),
        ("equations", "rules"), ("policy", "config"),
    ):
        descriptor = manifest[field + "_file"]
        path = Path(descriptor["path"])
        if len(path.parts) != 1 or path.name != descriptor["path"] or path.name == "..":
            raise ValueError(f"Invalid frozen {field} descriptor path")
        data = public_bytes(public, directory / path)
        digest = hashlib.sha256(data).hexdigest()
        if len(data) != descriptor["bytes"] or digest != descriptor["sha256"]:
            raise ValueError(f"Frozen worker {field} bytes differ from the manifest")
        refs[key] = digest
        if field in ("signature", "origins", "semantic_context"):
            contracts.validate(schema_id("v3", field), json.loads(data))
        elif field == "config":
            policy = tomllib.loads(data.decode())
    return manifest, hashlib.sha256(raw).hexdigest(), refs, policy


def verified_search_exit(public, output, frozen, contracts):
    manifest, digest, refs, policy = frozen
    summary = json.loads(public_bytes(public, output / "learning-summary.json"))
    contracts.validate(schema_id("v3", "learn_summary"), summary)
    if (summary["input_sha256"], summary["scope_refs"], summary["effective_policy"]) != (digest, refs, policy):
        raise ValueError("Worker summary differs from the frozen input, dependencies or build")
    metrics = json.loads(public_bytes(public, output / "metrics.json"))
    code, reason = metrics["exit_code"], summary["termination_reason"]
    if metrics["stop_reason"] != reason or type(code) is not int or code not in (0, 10, 20, 21, 22, 23):
        raise ValueError("Worker exit differs from its summary")
    parent = None
    last_result = None
    count = metrics["complete_rounds"]
    if type(count) is not int or count < 0 or count > summary["search_rounds"]:
        raise ValueError("Invalid number of committed search rounds")
    for index in range(1, count + 1):
        directory = output / f"round-{index:06}"
        blob = public_bytes(public, directory / "manifest.json")
        record = json.loads(blob)
        if (record["round_index"], record["input_sha256"], record["parent_checkpoint_sha256"]) != (index, digest, parent):
            raise ValueError("Committed round chain differs from the frozen input")
        data = public_bytes(public, directory / "result.json")
        if len(data) != record["result_bytes"] or hashlib.sha256(data).hexdigest() != record["result_sha256"]:
            raise ValueError("Committed round content differs")
        last_result = json.loads(data)
        if (last_result["job_id"], last_result["input_sha256"], last_result["round_index"],
            last_result["parent_checkpoint_sha256"], last_result["round_committed"]) != (
                manifest["job_id"], digest, index, parent, True):
            raise ValueError("Committed result differs from its round")
        if not all(last_result[k] is True for k in ("apply_complete", "match_support_exact", "saturation_complete", "search_exhausted")):
            raise ValueError("Committed round did not exhaust its declared search")
        parent = hashlib.sha256(blob).hexdigest()
    last = {"round_index": count, "sha256": parent} if count else None
    if (summary["last_checkpoint"] != last or (output / f"round-{count + 1:06}" / "manifest.json").is_file()):
        raise ValueError("Worker summary refers to a different committed frontier")
    fixed = reason == "verified_compression_fixed_point"
    if (summary["accepted_definitions"] != (len(last_result["definitions"]) if last_result else 0)
            or summary["fixed_point"] != fixed or (fixed and not (manifest["input_scope_complete"] and
            last_result and last_result["round_outcome"] == "no_positive_gain" and summary["search_rounds"] == count))
            or (reason == "no_eligible_corpus" and manifest["program_count"] != 0)
            or (code == 0) != (fixed or reason == "no_eligible_corpus") or (code == 10 and not count)):
        raise ValueError("Worker exit conflicts with its committed termination evidence")
    return code, reason


def run_worker(
    root,
    job,
    output,
    binary,
    *,
    hard_memory=None,
    expected_policy=None,
    solver_unit=None,
    resume_search=None,
    memory_enforcement="native_process",
    runtime=None,
    stop_requested=None,
):
    runtime = runtime or runtime_paths(root)
    public = next((path for path in job.parents if (path / "native-access.json").is_file()), None)
    if public is None:
        raise NativeAccessUnavailable("A frozen learning job requires the original native public access receipt")
    host_public(runtime, public)
    if not output.parent.resolve().is_relative_to(public) or not job.resolve().is_relative_to(public):
        raise NativeAccessViolation("Learning input and output must remain within the verified public session")
    roots = (resume_search,) if isinstance(resume_search, Path) else tuple(resume_search or ())
    if any(not path.resolve(strict=True).is_relative_to(public) for path in roots):
        raise NativeAccessViolation("Search recovery must read the verified public session")
    check_launch_access(root, runtime, public, trusted_paths=[binary])
    manifest_file = job / "manifest.json"
    contracts = Contracts(root / "protocol")
    frozen = frozen_search_job(public, job, contracts)
    _, _, refs, policy = frozen
    policy_sha = refs["policy"]
    if policy.get("schema_version") != 2 or ("budget" in policy):
        raise ValueError("Expected the schema 2 learning policy")
    if expected_policy is not None and policy_sha != expected_policy:
        raise ValueError("Frozen policy differs from the supervised session")
    if hard_memory is not None and (type(hard_memory) is not int or hard_memory <= 0):
        raise ValueError("Invalid declared worker hard memory limit")
    if output.exists():
        raise ValueError("Worker output directory already exists")
    if memory_enforcement not in {"native_process", "cgroup_v2"}:
        raise ValueError("Unknown native worker memory enforcement")
    using_cgroup = memory_enforcement == "cgroup_v2"
    if using_cgroup and (not shutil.which("systemd-run") or not Path("/sys/fs/cgroup/cgroup.controllers").is_file()):
        raise NativeAccessUnavailable("Configured host cgroup v2 supervision requires a systemd user manager")
    # Create new outputs as their actual owner so durable search frontiers can be reused.
    with native_process(runtime, "solver", ["/usr/bin/mkdir", "--", str(output)], cwd=public) as mkdir:
        if mkdir.wait():
            raise NativeAccessUnavailable(f"Configured solver cannot create the worker output: {output}")
    worker_args = [str(binary), "--manifest", str(manifest_file), "--output", str(output)]
    for path in roots:
        worker_args.extend(("--resume-search", str(path)))
    log = output.with_name(output.name + ".worker.log")
    exit_record = output / "worker-exit.txt"
    group = unit = measured = ending = resource_limit = prefix = None
    deferred = False
    if using_cgroup:
        unit = f"tddesc-stitch-{uuid4().hex}.service"
        props = ["-p", "MemorySwapMax=0", "-p", "NoNewPrivileges=yes", "-p", "KillMode=control-group"]
        cpus = sorted(os.sched_getaffinity(0))
        props += ["-p", "CPUAffinity=" + " ".join(map(str, cpus))]
        if hard_memory:
            props += ["-p", f"MemoryMax={hard_memory}"]
        if solver_unit:
            props += ["-p", f"BindsTo={solver_unit}", "-p", f"After={solver_unit}"]
        prefix = ["/usr/bin/systemd-run", "--user", "--quiet", "--wait", "--pipe", "--collect",
                  "--unit", unit, *props, "--"]
        command = ["/bin/sh", str(Path(__file__).with_name("worker_launch.sh")), str(output), *worker_args]
    else:
        command = [*optional_time(), *worker_args]
    def stop_worker(worker):
        try:
            if using_cgroup:
                stop_native_unit(runtime, unit)
        finally:
            stop_native_process(worker)

    with public_stream(public, log, "xb") as stream, native_process(
            runtime, "solver", command, cwd=public, memory=None if using_cgroup else hard_memory,
            cgroup_command=prefix, stdout=stream, stderr=subprocess.STDOUT) as worker:
        try:
            while worker.poll() is None:
                if stop_requested is not None and stop_requested():
                    deferred = True
                    stop_worker(worker)
                    break
                if using_cgroup:
                    if group is None:
                        resource_limit, group = worker_cgroup(unit, runtime)
                    measured = memory_snapshot(group) or measured
                    if exit_record.is_file():
                        ending = memory_snapshot(group)
                        measured = ending or measured
                        write_public_bytes(public, output / ".supervisor-sampled", b"")
                        try:
                            worker.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            stop_worker(worker)
                        break
                sleep(0.05)
            exit_code = worker.wait()
            if using_cgroup and exit_record.is_file():
                exit_code = int(public_bytes(public, exit_record).decode("ascii").strip())
            elif not using_cgroup:
                write_public_bytes(public, exit_record, f"{exit_code}\n".encode("ascii"))
        finally:
            if worker.poll() is None:
                stop_worker(worker)
            else:
                stop_native_process(worker)
    usage = {}
    with public_stream(public, log, "rb") as finished_log:
        length = finished_log.seek(0, os.SEEK_END)
        finished_log.seek(max(0, length - 65536))
        tail = finished_log.read().decode("utf-8", errors="replace")
    for line in tail.splitlines():
        key, separator, value = line.strip().partition(": ")
        if separator and key in ("Maximum resident set size (kbytes)", "User time (seconds)", "System time (seconds)"):
            usage[key] = value
    telemetry = {
        "policy_sha256": policy_sha,
        "schema_version": 2,
        "explicit_memory_bytes": hard_memory,
        "observed_cgroup_memory_bytes": resource_limit,
        "cgroup_observed": group is not None,
        "cgroup_memory": measured,
        "cgroup_sample_after_exit_record": bool(ending and exit_record.is_file()),
        "process_exit_code": exit_code,
        "termination_reason": (
            "cgroup_oom_kill"
            if exit_code and measured and measured["events"].get("oom_kill", 0)
            else "background_deferred"
            if deferred
            else "worker_exit"
            if exit_code in (0, 10, 20, 21, 22)
            else "unclassified_worker_exit"
        ),
        "host_memory_bytes": os.sysconf("SC_PAGE_SIZE")
        * os.sysconf("SC_PHYS_PAGES"),
        "runtime_deadline": None,
        "native_usage": usage,
        "unit": unit,
        "execution_mode": "native_host",
        "memory_enforcement": memory_enforcement,
        "memory_limit_kind": ("cgroup_v2_group" if using_cgroup else "process_address_space") if hard_memory else "none",
    }
    write_public_bytes(public, output / "worker-policy.json", json.dumps(telemetry).encode())
    if exit_code not in (0, 10, 20, 21, 22):
        exit_code = 23
    for folder in sorted(output.glob("round-*")):
        if folder.name.endswith(".tmp"):
            continue
        contracts.validate(
            schema_id("v3", "learn_result"), json.loads(public_bytes(public, folder / "result.json"))
        )
    summary_path = output / "learning-summary.json"
    if summary_path.is_file():
        summary = json.loads(public_bytes(public, summary_path))
        contracts.validate(schema_id("v3", "learn_summary"), summary)
        if exit_code in (0, 10) and verified_search_exit(public, output, frozen, contracts)[0] != exit_code:
            raise ValueError("Worker summary has a different exit code")
    elif exit_code in (0, 10):
        return 23
    return exit_code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--hard-memory", type=int)
    parser.add_argument("--resume-search", type=Path, action="append", default=[])
    parser.add_argument("--memory-enforcement", choices=("native_process", "cgroup_v2"), default="native_process")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    return run_worker(
        root,
        args.job.resolve(),
        args.output.resolve(),
        args.binary.resolve(),
        hard_memory=args.hard_memory,
        resume_search=[path.resolve() for path in args.resume_search],
        memory_enforcement=args.memory_enforcement,
    )


if __name__ == "__main__":
    raise SystemExit(main())
