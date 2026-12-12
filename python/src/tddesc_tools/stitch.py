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

from .contracts import Contracts, schema_id
from .isolation import (
    NativeAccessUnavailable, NativeAccessViolation, host_public, native_process, optional_time,
    stop_native_process, check_launch_access,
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
    if memory_enforcement != "native_process":
        raise ValueError("Learning workers require memory_enforcement=native_process")
    # Create new outputs as their actual owner so durable search frontiers can be reused.
    mkdir_path = shutil.which("mkdir", path="/usr/bin:/bin")
    if mkdir_path is None:
        raise NativeAccessUnavailable("No native mkdir in /usr/bin or /bin")
    with native_process(runtime, "solver", [mkdir_path, "--", str(output)], cwd=public) as mkdir:
        if mkdir.wait():
            raise NativeAccessUnavailable(f"Configured solver cannot create the worker output: {output}")
    worker_args = [str(binary), "--manifest", str(manifest_file), "--output", str(output)]
    for path in roots:
        worker_args.extend(("--resume-search", str(path)))
    log = output.with_name(output.name + ".worker.log")
    exit_record = output / "worker-exit.txt"
    deferred = False
    with public_stream(public, log, "xb") as stream, native_process(
            runtime, "solver", [*optional_time(), *worker_args], cwd=public, memory=hard_memory,
            stdout=stream, stderr=subprocess.STDOUT) as worker:
        try:
            while worker.poll() is None:
                if stop_requested is not None and stop_requested():
                    deferred = True
                    stop_native_process(worker)
                    break
                sleep(0.05)
            exit_code = worker.wait()
            write_public_bytes(public, exit_record, f"{exit_code}\n".encode("ascii"))
        finally:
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
        "observed_cgroup_memory_bytes": None,
        "cgroup_observed": False,
        "cgroup_memory": None,
        "cgroup_sample_after_exit_record": False,
        "process_exit_code": exit_code,
        "termination_reason": (
            "background_deferred"
            if deferred
            else "worker_exit"
            if exit_code in (0, 10, 20, 21, 22)
            else "unclassified_worker_exit"
        ),
        "host_memory_bytes": os.sysconf("SC_PAGE_SIZE")
        * os.sysconf("SC_PHYS_PAGES"),
        "runtime_deadline": None,
        "native_usage": usage,
        "unit": None,
        "execution_mode": "native_host",
        "memory_enforcement": memory_enforcement,
        "memory_limit_kind": "process_address_space" if hard_memory else "none",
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
    parser.add_argument("--memory-enforcement", choices=("native_process",), default="native_process")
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
