"""Supervise the public solver and its offline learning jobs."""

import argparse
import fcntl
import json
import os
import re
import signal
import subprocess
import tomllib
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from .contracts import Contracts, schema_id
from .isolation import (
    NativeAccessUnavailable, check_launch_access, host_policy, host_public,
    native_access_evidence, native_process, optional_time, persist_private, prepare_native_case, public_bytes, public_stream, write_public_bytes,
    remote_access_evidence, stop_native_process, stop_native_unit,
)
from .run import julia_command, runtime_paths
from .toolchain import REPOSITORY, configured_host_python
from .stitch import build_identity, run_worker

BUILD_INPUTS = (
    "Cargo.lock",
    "rust-toolchain.toml",
    "third_party/egg-stitch/UPSTREAM.toml",
)
SUPERVISOR_BLOCKED = 3


def interrupted(_signal, _frame):
    raise SystemExit(143)


def atomic_json(path, payload):
    # Public receipts must be readable by the configured solver even when a
    # separate coordinator produced the file. Existing host permissions stay intact.
    temporary = path.parent / ("." + uuid4().hex + ".tmp")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def compute_paths(config, data, *, root=None):
    backends = data.get("compute", {})
    if root is None:
        root = next((directory for directory in Path(config).resolve().parents
                     if (directory / "config/toolchains.toml").is_file()), REPOSITORY)
    interpreters = {}
    paths = {}
    for name, path in backends.items():
        if name.endswith("_python"):
            if path not in interpreters:
                interpreters[path] = configured_host_python(root, value=path)
            paths[name] = interpreters[path]
        else:
            paths[name] = Path(os.path.abspath(config.parent / path))
    return paths


def absolute_compute_settings(config, data, text):
    # These paths must be absolute before relocating the profile beside evidence.
    for key, path in compute_paths(config, data).items():
        text = re.sub(
            rf"(?m)^{re.escape(key)}\s*=.*$", f"{key} = {json.dumps(str(path))}", text
        )
    return text


def public_settings(root, config, data, *, recovery=False):
    environment = data["environment"]
    paths = [config, *(root / name for name in BUILD_INPUTS)]
    if "learning" in data:
        policy = (config.parent / data["learning"]["policy_file"]).resolve()
        if not policy.is_file():
            raise FileNotFoundError("Configured learning policy is missing")
        paths.append(policy)
    for name, path in compute_paths(config, data).items():
        if not path.is_file() or not os.access(path, os.X_OK):
            raise FileNotFoundError(f"Configured compute executable is missing: {path}")
        paths.append(path)
    if (name := data.get("learning", {}).get("prior_evidence")) is not None:
        previous = (config.parent / name).resolve()
        if not previous.is_dir():
            raise ValueError("Prior evidence directory is missing")
        paths.append(previous)
    if not recovery and environment.get("credentials_file"):
        credential = (config.parent / environment["credentials_file"]).resolve()
        if not credential.is_file():
            raise FileNotFoundError("Configured public ARC credential file is missing")
        paths.append(credential)
    return tuple(paths)


def _solver_arguments(root, runtime, config, public, data, *, recovery):
    solver = julia_command(
        root, runtime, root / "scripts/run.jl", "--supervised",
        *(["--recover-learning"] if recovery else []),
        "--config", str(config), "--public-dir", str(public),
    )
    if data.get("compute") and not recovery:
        solver.insert(1, "--threads=2")
    heap_hint = data["execution"].get("solver_heap_hint_bytes")
    if heap_hint is not None:
        if type(heap_hint) is not int or heap_hint <= 0:
            raise ValueError("A solver heap hint must be a positive number of bytes")
        solver.insert(1, f"--heap-size-hint={heap_hint}")
    log = public / ("recovery-usage.txt" if recovery else "solver-usage.txt")
    return [*optional_time(log), *solver]


def process_jobs(
    root, public, binary, worker_sha, policy_sha, hard_memory, unit, serviced, *,
    memory_enforcement="native_process", runtime=None, stop_requested=None,
):
    queue = public / "learning"
    for job in sorted(queue.glob("job-*")):
        if stop_requested is not None and stop_requested():
            break
        if not re.fullmatch(r"job-\d{6,}", job.name) or job.name in serviced:
            continue
        if not (job / "input/manifest.json").is_file():
            continue
        if (job / "worker-status.json").exists() or (job / "assessment.json").exists():
            continue
        serviced.add(job.name)
        if not (
            job.is_dir()
            and job.resolve() == job
            and (job / "input").resolve() == job / "input"
        ):
            raise ValueError("Unexpected job path")
        start = monotonic()
        code, failure = 23, None
        try:
            if sha256(binary.read_bytes()).hexdigest() != worker_sha:
                raise RuntimeError("Learning executable changed during the session")
            output = job / "output"
            resume = None
            deferred = job / "worker-deferred.json"
            digest = sha256(public_bytes(public, job / "input/manifest.json")).hexdigest()
            if deferred.is_file():
                row = json.loads(public_bytes(public, deferred))
                if (row["manifest"], row["binary"], row["policy"]) != (digest, worker_sha, policy_sha):
                    raise ValueError("Deferred search identity changed")
            if output.exists():
                summary_path = output / "learning-summary.json"
                if summary_path.is_file():
                    summary = json.loads(public_bytes(public, summary_path))
                    Contracts(root / "protocol").validate(schema_id("v3", "learn_summary"), summary)
                    if (
                        summary["scope_refs"]["binary"] != worker_sha
                        or summary["scope_refs"]["policy"] != policy_sha
                    ):
                        raise ValueError(
                            "Interrupted attempt has a different worker or policy"
                        )
                    code = json.loads(public_bytes(public, output / "metrics.json"))[
                        "exit_code"
                    ]
                frontier = any((output / "search-state").glob("round-*/latest.json"))
                if code != 0 and (frontier or deferred.is_file()):
                    preserved = job / "search-attempts"
                    preserved.mkdir(exist_ok=True)
                    prior = (
                        preserved / f"attempt-{len(list(preserved.iterdir())) + 1:06}"
                    )
                    output.rename(prior)
                    old_log = job / "output.worker.log"
                    if old_log.is_file():
                        old_log.rename(prior / "worker.log")
                    resume = prior / "search-state" if frontier else None
            if not output.exists():
                code = run_worker(
                    root,
                    job / "input",
                    output,
                    binary,
                    hard_memory=hard_memory,
                    expected_policy=policy_sha,
                    solver_unit=unit,
                    resume_search=resume,
                    memory_enforcement=memory_enforcement, runtime=runtime,
                    **({"stop_requested": stop_requested} if stop_requested is not None else {}),
                )
        except Exception as exc:
            failure = f"{type(exc).__name__}: {exc}"
        if failure is None and stop_requested is not None and stop_requested() and code not in (0, 10):
            # The public solver ended with a persisted backlog. Its worker may
            # have exited between checkpoints. Keep both the input and the
            # most recent complete frontier for the offline recovery process.
            frontiers = sorted((job / "output/search-state").glob("round-*/latest.json"))
            write_public_bytes(public, deferred, json.dumps({
                "manifest": digest, "binary": worker_sha, "policy": policy_sha, "code": code,
                "frontiers": [str(path.relative_to(job)) for path in frontiers],
            }).encode())
            break
        resource = job / "output/worker-policy.json"
        telemetry = json.loads(public_bytes(public, resource)) if resource.is_file() else {}
        write_public_bytes(public, job / "worker-status.json", json.dumps({
                "code": code,
                "failure": failure,
                "wall_seconds": monotonic() - start,
                "binary_sha256": worker_sha,
                "policy_sha256": policy_sha,
                "hard_memory_bytes": hard_memory,
                "process_exit_code": telemetry.get("process_exit_code"),
                "termination_reason": telemetry.get("termination_reason"),
                "cgroup_memory": telemetry.get("cgroup_memory"),
        }).encode())


@contextmanager
def supervisor_liveness(public, state, *, recovery):
    with public_stream(public, public / "supervisor.lock", "ab" if recovery else "xb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if recovery:
            previous = json.loads(public_bytes(public, public / "supervision.json"))
            if any(
                previous[key] != state[key]
                for key in ("config_sha256", "engine_identity", "policy_sha256", "learning_build")
            ):
                raise ValueError(
                    "Recovery must use the original run configuration and worker"
                )
        identity = public.parent / "private/native-supervision.json"
        frozen = {k: state[k] for k in ("config_sha256", "policy_sha256", "engine_identity", "learning_build")}
        if recovery:
            if json.loads(identity.read_bytes()) != frozen:
                raise ValueError("The recovered engine or policy differs from the private origin")
        else:
            if identity.exists():
                raise ValueError("The native run already has a private supervision receipt")
            persist_private(identity, frozen)
        atomic_json(public / "supervision.json", state)
        try:
            yield
        except BaseException as exc:
            state.update(state="FAILED", reason=f"{type(exc).__name__}: {exc}")
            atomic_json(public / "supervision.json", state)
            raise


def supervise(root, config, public, *, expected_paths=None, recovery=False, service_pid=None):
    runtime = runtime_paths(root)
    public = host_public(runtime, public)
    data = tomllib.loads(config.read_text(encoding="utf-8"))
    enforcement = data["execution"]["memory_enforcement"]
    if enforcement not in ("native_process", "cgroup_v2"):
        raise ValueError("A supervised run requires native_process or cgroup_v2 enforcement")
    if not public.is_dir():
        raise NativeAccessUnavailable(f"Missing provisioned native public run directory: {public}")
    url = data["environment"]["base_url"].rstrip("/")
    if not recovery and not (public / "native-access.json").is_file():
        if url.startswith("https://"):
            proof = remote_access_evidence(root, runtime, url, public)
        else:
            proof = native_access_evidence(root, runtime, url, public, service_pid=service_pid)
        atomic_json(public / "native-access.json", proof)
    private_identity = public.parent / "private/native-supervision.json"
    config_sha = sha256(config.read_bytes()).hexdigest()
    if recovery and (not private_identity.is_file() or json.loads(private_identity.read_bytes())["config_sha256"] != config_sha):
        raise ValueError("Frozen recovery config differs from the coordinator's private original")
    binary = (config.parent / data["learning"]["engine"]).resolve()
    compute = compute_paths(config, data, root=root)
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise RuntimeError(
            "Build the configured E-Stitch executable before running the solver"
        )
    try:
        paths = (
            public_settings(root, config, data, recovery=recovery)
            if expected_paths is None
            else expected_paths
        )
    except FileNotFoundError as exc:
        if not public.is_dir():
            public.mkdir(parents=True)
        atomic_json(
            public / "supervision.json", {"state": "BLOCKED", "reason": str(exc)}
        )
        return SUPERVISOR_BLOCKED
    check_launch_access(root, runtime, public, url=None if recovery else url,
                        trusted_paths=[binary, *compute.values()], readable=paths)
    if enforcement == "cgroup_v2" and not Path("/sys/fs/cgroup/cgroup.controllers").is_file():
        raise RuntimeError("The learning solver requires cgroup v2")
    execution = data["execution"]
    solver_memory, hard_memory = (
        execution.get("solver_memory_bytes"),
        execution.get("learning_memory_bytes"),
    )
    if not all(
        value is None or (type(value) is int and value > 0)
        for value in (solver_memory, hard_memory)
    ):
        raise ValueError("Invalid hard memory cap")
    if recovery:
        if not (public / "learning/session.json").is_file():
            raise ValueError("No recorded learning session to recover")
    elif (public / "commands").exists() or (public / "supervision.json").exists():
        raise ValueError("A supervised session needs a fresh public directory")
    from .suite import learning_build_identity

    build = learning_build_identity(root, runtime, compute_paths=compute)
    identity = build_identity(root, binary)
    worker_sha = identity["binary_sha256"]
    policy = (config.parent / data["learning"]["policy_file"]).resolve()
    policy_sha = sha256(policy.read_bytes()).hexdigest()
    unit = f"tddesc-solver-{uuid4().hex}.scope" if enforcement == "cgroup_v2" else None
    account = host_policy(runtime)["solver"]
    state = {
        "state": "RUNNING",
        "scope": unit,
        "execution_mode": "native_host",
        "memory_enforcement": enforcement,
        "memory_limit_kind": ("cgroup_v2_group" if unit else "process_address_space") if solver_memory else "none",
        "solver_uid": account["uid"],
        "solver_gid": account["gid"],
        "supervisor_pid": os.getpid(),
        "binary_sha256": worker_sha,
        "engine_identity": identity,
        "solver_source_sha256": build["source_sha256"],
        "learning_build": build,
        "solver_memory_bytes": solver_memory,
        "learning_memory_bytes": hard_memory,
        "config_sha256": config_sha,
        "policy_sha256": policy_sha,
        "runtime_deadline": None,
    }
    prefix = None
    if unit:
        prefix = ["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect", "--unit", unit,
                  *(["-p", f"MemoryMax={solver_memory}"] if solver_memory else []),
                  "-p", "MemorySwapMax=0", "-p", "TasksMax=128", "--"]
    command = _solver_arguments(root, runtime, config, public, data, recovery=recovery)
    with (
        supervisor_liveness(public, state, recovery=recovery),
        public_stream(public, public / ("recovery.log" if recovery else "solver.log"), "ab" if recovery else "xb") as log,
        native_process(runtime, "solver", command, cwd=public, memory=None if unit else solver_memory,
                       cgroup_command=prefix, stdout=log, stderr=subprocess.STDOUT) as solver,
    ):
        state["launcher_pid"] = solver.pid
        atomic_json(public / "supervision.json", state)
        serviced = set()
        handler = signal.signal(signal.SIGTERM, interrupted)
        try:
            background = not recovery and data.get("learning", {}).get("background_search", False)

            def tail_deferred():
                return solver.poll() is not None or (public / "learning/deferred-tail.json").is_file()

            while solver.poll() is None:
                process_jobs(
                    root,
                    public,
                    binary,
                    worker_sha,
                    policy_sha,
                    hard_memory,
                    unit,
                    serviced,
                    memory_enforcement=enforcement, runtime=runtime,
                    **({"stop_requested": tail_deferred} if background else {}),
                )
                sleep(0.05)
        finally:
            try:
                try:
                    if unit and solver.poll() is None:
                        stop_native_unit(runtime, unit)
                finally:
                    stop_native_process(solver)
            finally:
                signal.signal(signal.SIGTERM, handler)
        code = solver.wait()
        state.update(
            state="FINISHED" if code == 0 else "FAILED",
            code=code,
            jobs=sorted(
                path.parent.name
                for path in public.glob("learning/job-*/worker-status.json")
            ),
        )
        atomic_json(public / "supervision.json", state)
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--public-dir", type=Path)
    parser.add_argument("--recover-learning", action="store_true")
    parser.add_argument("--service-pid", type=int, help="verified original local service for a fresh public session")
    args = parser.parse_args()
    if args.recover_learning and args.public_dir is None:
        parser.error("--recover-learning requires --public-dir")
    root = Path(__file__).resolve().parents[3]
    config = args.config.resolve()
    if args.public_dir is None:
        data = tomllib.loads(config.read_text(encoding="utf-8"))
        run_root = (config.parent / data["run_root"]).resolve()
        public = run_root / (data["run_name"] + "-" + uuid4().hex) / "public"
    else:
        public = args.public_dir.resolve()
    if not args.recover_learning:
        if public.name != "public":
            parser.error("The configured public directory must be the public subdirectory of its case")
        prepare_native_case(root, runtime_paths(root), public.parent)
    print(public, flush=True)
    return supervise(root, config, public, recovery=args.recover_learning, service_pid=args.service_pid)


if __name__ == "__main__":
    raise SystemExit(main())
