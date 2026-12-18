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
from hashlib import file_digest, sha1, sha256
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

from .contracts import Contracts, schema_id
from .isolation import (
    NativeAccessUnavailable, check_launch_access, host_policy, host_public,
    native_access_evidence, native_process, optional_time, persist_private, prepare_native_case, public_bytes, public_parent, public_stream, write_public_bytes,
    remote_access_evidence, stop_native_process,
)
from .run import julia_command, runtime_paths
from .toolchain import REPOSITORY, configured_host_python, run_output_root
from .storage import record_disk_usage
from .resource_watch import watch_resources
from .review_service import review_service, settings as review_settings
from .stitch import build_identity, frozen_search_job, run_worker, verified_search_exit
from .window_observer import notice_projection, watch_public_windows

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


def _solver_arguments(root, runtime, config, public, data, *, recovery, resume=False):
    solver = julia_command(
        root, runtime, root / "scripts/run.jl", "--supervised",
        *(["--recover-learning"] if recovery else ["--resume-online"] if resume else []),
        "--config", str(config), "--public-dir", str(public),
    )
    if data.get("compute") and not recovery:
        solver.insert(1, "--threads=2")
    if "julia_opt_level" in data["execution"]:
        level = data["execution"]["julia_opt_level"]
        if type(level) is not int or level not in range(4):
            raise ValueError("Invalid execution.julia_opt_level")
        solver.insert(1, f"--optimize={level}")
    trace = data["execution"].get("julia_trace_compile", False)
    if type(trace) is not bool:
        raise ValueError("Invalid execution.julia_trace_compile")
    if trace and not (recovery or resume):
        solver[1:1] = ["--trace-compile=stderr", "--trace-compile-timing"]
    heap_hint = data["execution"].get("solver_heap_hint_bytes")
    if heap_hint is not None:
        if type(heap_hint) is not int or heap_hint <= 0:
            raise ValueError("A solver heap hint must be a positive number of bytes")
        solver.insert(1, f"--heap-size-hint={heap_hint}")
    log = public / ("recovery-usage.txt" if recovery else "solver-usage.txt")
    return [*optional_time(log), *solver]


def search_attempts(job):
    parent = job / "search-attempts"
    return sorted((p for p in parent.glob("attempt-*") if re.fullmatch(r"attempt-\d{6,}", p.name)),
                  key=lambda path: int(path.name[8:]))


def archive_search_attempt(public, job, identity, *, start=False):
    output, intent = job / "output", job / "worker-attempt-handoff.json"
    record = json.loads(public_bytes(public, intent)) if intent.is_file() else None
    if record is not None and record["identity"] != identity:
        raise ValueError("Search attempt handoff refers to a different frozen input")
    if not record or record["phase"] == "archived":
        if not start:
            return
        attempts = search_attempts(job)
        index = int(attempts[-1].name[8:]) + 1 if attempts else 1
        record = {"phase": "archiving", "identity": identity, "attempt": f"attempt-{index:06}"}
        write_public_bytes(public, intent, json.dumps(record).encode())
    if record["phase"] != "archiving" or not re.fullmatch(r"attempt-\d{6,}", record["attempt"]):
        raise ValueError("Invalid durable search attempt handoff")
    preserved = job / "search-attempts"
    with public_parent(public, preserved) as (parent, leaf):
        try:
            os.mkdir(leaf, dir_fd=parent)
            os.fsync(parent)
        except FileExistsError:
            pass
    target = preserved / record["attempt"]
    if not target.exists():
        with public_parent(public, output) as (origin, old), public_parent(public, target) as (destination, new):
            os.rename(old, new, src_dir_fd=origin, dst_dir_fd=destination)
            os.fsync(origin)
            os.fsync(destination)
    elif output.exists():
        raise ValueError("Two outputs claim the same interrupted search attempt")
    log = job / "output.worker.log"
    if log.is_file():
        with public_parent(public, log) as (origin, old), public_parent(public, target / "worker.log") as (destination, new):
            os.rename(old, new, src_dir_fd=origin, dst_dir_fd=destination)
            os.fsync(origin)
            os.fsync(destination)
    record["phase"] = "archived"
    write_public_bytes(public, intent, json.dumps(record).encode())


def retained_search_roots(public, job, identity, *, current=False):
    roots = {}
    attempts = search_attempts(job)
    if current:
        attempts.append(job / "output")
    for attempt in attempts:
        path = attempt / "search-state"
        rows = []
        for pointer in sorted(path.glob("round-*/latest.json")):
            row = json.loads(public_bytes(public, pointer))
            if (row.get("schema_version") != 4 or row.get("input") != identity["manifest"]
                    or row.get("build") != identity["scope"]["build"] or type(row.get("round")) is not int
                    or row["round"] < 1 or pointer.parent.name != f"round-{row['round']:06}"
                    or type(row.get("heap_pops")) is not int or row["heap_pops"] < 1
                    or type(row.get("frontier")) is not int or row["frontier"] < 0
                    or not re.fullmatch(r"[0-9a-f]{64}", row.get("graph", ""))
                    or not re.fullmatch(r"[0-9a-f]{64}", row.get("sha256", ""))):
                raise ValueError("Search frontier differs in input, build or round")
            state_file = pointer.parent / f"state-{row['heap_pops']:012}.json.zst"
            with public_stream(public, state_file, "rb") as handle:
                if os.fstat(handle.fileno()).st_size != row["bytes"] or row["bytes"] < 1:
                    raise ValueError("Truncated search frontier")
            rows.append(str(pointer.relative_to(job)))
        if rows:
            roots[path] = rows
    return roots


def checked_search_refutations(public, record, context):
    publication = record["counterexample_publication"]
    if not re.fullmatch(r"[0-9a-f]{64}", publication):
        raise ValueError("Invalid counterexample publication")
    bundle = public / "publication" / (publication + ".json")
    raw = public_bytes(public, bundle)
    prior = json.loads(raw)
    if sha256(raw).hexdigest() != publication or prior["input_sha256"] != record["from_manifest"]:
        raise ValueError("Counterexample lost its published search input")
    used = {r["definition_ref"] for r in prior["calls"]}
    for definition in reversed(prior["library"]):
        if definition["stable_id"] in used:
            used.update(definition["definition"]["dependencies"])
    scopes = {ref for program in context["programs"] for ref in program["event_refs"]}
    seen = set()
    for witness in record["counterexamples"]:
        event, command = witness["event"], witness["command"]
        if (event in seen or event not in scopes or event not in record["new_obligations"]
                or not re.fullmatch(r"e-[0-9a-f]+-c[0-9]{9,}", event) or not re.fullmatch(r"c[0-9]{9,}", command)):
            raise ValueError("Counterexample was outside the newly frozen search scope")
        seen.add(event)
        root = public / "learning" / "stitch-counterexamples" / (event + ".json")
        retained = json.loads(public_bytes(public, root))
        descriptor = json.loads(public_bytes(public, public / "events" / (event + ".json")))
        if (any(witness[field] != retained[field] for field in ("event", "command", "sequence", "decision", "check"))
                or (descriptor["event_id"], descriptor["command_ref"], descriptor["sequence"], descriptor["completion"])
                != (event, command, witness["sequence"], "confirmed")):
            raise ValueError("Search refutation differs from its confirmed receipt")
        for kind, key in (("decisions","decision"), ("checks","check")):
            path = public / kind / (command + ".json")
            with public_stream(public, path, "rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != witness[key]:
                    raise ValueError("Search refutation changed its original prediction or check")
        expected = {r["query"]: r for r in retained["reads"]}
        reads = {r["query"]: r for r in witness["reads"]}
        if not reads or len(reads) != len(witness["reads"]):
            raise ValueError("Missing or repeated frozen counterexample")
        for key, row in reads.items():
            saved = expected.get(key)
            definitions = set(row["definitions"])
            if (saved is None or not definitions or len(definitions) != len(row["definitions"])
                    or not definitions <= used.intersection(saved["definitions"])
                    or any(row[k] != saved[k] for k in ("withdrawn", "replacement"))):
                raise ValueError("Search refutation did not read a prior published definition")
    if not seen:
        raise ValueError("Empty counterexample search handoff")


def search_obligation_handoff(public, job, frozen, contracts):
    path = job / "search-obligation-handoff.json"
    if not path.is_file():
        return None
    raw = public_bytes(public, path)
    record = json.loads(raw)
    manifest, digest, _, _ = frozen
    source_name = record["from_job"]
    if (record["format"] != "stitch-obligation-handoff/v1" or record["to_job"] != job.name
            or record["to_manifest"] != digest or source_name == job.name
            or not re.fullmatch(r"job-\d{6,}", source_name)
            or record["prior_search_owner"] != source_name or record["search_state_transfer"] != "none"):
        raise ValueError("Invalid scientific search obligation handoff")
    prior_input = job.parent / source_name / "input"
    old, old_digest, _, _ = frozen_search_job(public, prior_input, contracts)
    if (old["job_id"], old_digest) != (source_name, record["from_manifest"]):
        raise ValueError("Scientific search obligation predecessor changed")
    old_context = json.loads(public_bytes(public, prior_input / old["semantic_context_file"]["path"]))
    context = json.loads(public_bytes(public, job / "input" / manifest["semantic_context_file"]["path"]))
    previous, current = set(old_context["obligation_refs"]), set(context["obligation_refs"])
    changed = sorted(key for key in manifest if old.get(key) != manifest[key])
    if (any(old_context[key] != record[key] or context[key] != record[key] for key in ("intent", "consumer")) or
            (record["continued_obligations"], record["previous_only_obligations"], record["new_obligations"],
             record["changed_dependencies"]) != (sorted(previous & current), sorted(previous - current),
                                                 sorted(current - previous), changed)):
        raise ValueError("Search handoff does not reproduce its frozen scientific obligations")
    if "counterexamples" in record:
        checked_search_refutations(public, record, context)
    return sha256(raw).hexdigest()


def process_jobs(
    root, public, binary, worker_sha, policy_sha, hard_memory, serviced, *,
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
        previous_status = job / "worker-status.json"
        if (job / "assessment.json").exists() and not previous_status.exists():
            continue
        serviced.add(job.name)
        if not (
            job.is_dir()
            and job.resolve() == job
            and (job / "input").resolve() == job / "input"
        ):
            raise ValueError("Unexpected job path")
        start = monotonic()
        code, failure, identity = 23, None, None
        resume = {}
        deferred = job / "worker-deferred.json"
        try:
            if sha256(binary.read_bytes()).hexdigest() != worker_sha:
                raise RuntimeError("Learning executable changed during the session")
            output = job / "output"
            contracts = Contracts(root / "protocol")
            frozen = frozen_search_job(public, job / "input", contracts)
            manifest, digest, refs, _ = frozen
            if (manifest["job_id"], refs["binary"], refs["policy"]) != (job.name, worker_sha, policy_sha):
                raise ValueError("Job, worker or policy differs from the frozen session")
            identity = {"manifest": digest, "scope": refs}
            handoff = search_obligation_handoff(public, job, frozen, contracts)
            if handoff:
                identity["obligation_handoff"] = handoff
            if previous_status.is_file():
                status = json.loads(public_bytes(public, previous_status))
                if ((status["binary_sha256"], status["policy_sha256"]) != (worker_sha, policy_sha)
                        or status.get("frozen_search", identity) != identity):
                    raise ValueError("A prior worker status refers to a different frozen job")
                if status["code"] in (0, 10) and verified_search_exit(public, output, frozen, contracts)[0] != status["code"]:
                    raise ValueError("A prior worker status conflicts with its committed output")
                continue
            if deferred.is_file():
                row = json.loads(public_bytes(public, deferred))
                if ((row["manifest"], row["binary"], row["policy"]) != (digest, worker_sha, policy_sha)
                        or row.get("scope", refs) != refs):
                    raise ValueError("Deferred search identity changed")
            archive_search_attempt(public, job, identity)
            if output.exists():
                summary_path = output / "learning-summary.json"
                reason = None
                if summary_path.is_file():
                    code, reason = verified_search_exit(public, output, frozen, contracts)
                if code != 0 and reason != "input_scope_incomplete" and code not in (20, 21):
                    archive_search_attempt(public, job, identity, start=True)
            if not output.exists():
                resume = retained_search_roots(public, job, identity)
                code = run_worker(
                    root,
                    job / "input",
                    output,
                    binary,
                    hard_memory=hard_memory,
                    expected_policy=policy_sha,
                    resume_search=tuple(resume),
                    memory_enforcement=memory_enforcement, runtime=runtime,
                    **({"stop_requested": stop_requested} if stop_requested is not None else {}),
                )
        except Exception as exc:
            failure = f"{type(exc).__name__}: {exc}"
            if previous_status.is_file():
                write_public_bytes(public, job / "worker-recovery-conflict.json", json.dumps({
                    "identity": identity, "reason": failure,
                }).encode())
                raise
        if failure is None and stop_requested is not None and stop_requested() and code != 0:
            # The public solver ended with a persisted backlog. Its worker may
            # have exited between checkpoints. Keep both the input and the
            # most recent complete frontier for the offline recovery process.
            frontiers = retained_search_roots(public, job, identity, current=True)
            write_public_bytes(public, deferred, json.dumps({
                **identity, "binary": worker_sha, "policy": policy_sha, "code": code,
                "frontiers": [p for rows in frontiers.values() for p in rows],
            }).encode())
            break
        resource = job / "output/worker-policy.json"
        telemetry = json.loads(public_bytes(public, resource)) if resource.is_file() else {}
        write_public_bytes(public, job / "worker-status.json", json.dumps({
                "code": code,
                "failure": failure,
                "frozen_search": identity,
                "resume_sources": [str(path.relative_to(job)) for path in resume],
                "wall_seconds": monotonic() - start,
                "binary_sha256": worker_sha,
                "policy_sha256": policy_sha,
                "hard_memory_bytes": hard_memory,
                "process_exit_code": telemetry.get("process_exit_code"),
                "termination_reason": telemetry.get("termination_reason"),
                "cgroup_memory": telemetry.get("cgroup_memory"),
        }).encode())


BUILD_SEAL_KEYS = ("config_sha256", "policy_sha256", "engine_identity", "learning_build")
ORIGIN_SEAL_KEYS = ("implementation_commit", "implementation_status", "native_access_sha256", "arc_source_sha256")


def implementation_identity(root, build):
    """Only a clean source tree matching the observed build can identify a repair."""
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True, stderr=subprocess.PIPE).strip()

    roots = ("config", "julia", "python", "protocol", "rust", "scripts", "tests", "third_party",
             "Cargo.lock", "Cargo.toml", "rust-toolchain.toml")
    try:
        head = git("rev-parse", "--verify", "HEAD")
        if not re.fullmatch(r"[0-9a-f]{40}", head):
            return None, "unavailable_commit"
        if git("status", "--porcelain=v1", "--untracked-files=normal", "--", *roots):
            return None, "uncommitted_sources"
        # Git status intentionally skips assume-unchanged / skip-worktree
        # entries. Compare the bytes contributing to the learning digest to
        # the named commit as well, independently of those index hints.
        listing = subprocess.check_output(["git", "ls-tree", "-rz", head, "--", *roots], cwd=root,
                                          stderr=subprocess.PIPE)
        entries = [line.split(b"\t", 1) for line in listing.split(b"\0") if line]
        digest = sha256()
        for metadata, name in sorted(entries, key=lambda row:row[1]):
            mode, kind, oid = metadata.split()
            path = root / os.fsdecode(name)
            if mode not in (b"100644", b"100755") or kind != b"blob" or path.is_symlink() or not path.is_file():
                return None, "uncommitted_sources"
            raw = path.read_bytes()
            blob = sha1(b"blob %d\0" % len(raw), usedforsecurity=False)
            blob.update(raw)
            if blob.hexdigest().encode() != oid:
                return None, "uncommitted_sources"
            digest.update(name + b"\0")
            digest.update(sha256(raw).digest())
        if digest.hexdigest() != build["source_sha256"] or git("rev-parse", "--verify", "HEAD") != head:
            return None, "changed_during_build"
    except (OSError, subprocess.CalledProcessError):
        return None, "unavailable_commit"
    return head, "verified"


@contextmanager
def supervised_solver(*args, **kwargs):
    # A failed monitor startup must not leave the solver waiting for jobs.
    with native_process(*args, **kwargs) as solver:
        try:
            yield solver
        finally:
            if solver.poll() is None:
                stop_native_process(solver)


@contextmanager
def supervisor_liveness(public, state, *, recovery):
    with public_stream(public, public / "supervisor.lock", "ab" if recovery else "xb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if recovery:
            previous = json.loads(public_bytes(public, public / "supervision.json"))
            source = previous.get("interrupted_supervision") if (previous.get("launch_mode")=="offline_recovery" or
                    previous.get("launch_mode")=="online_resume" and previous.get("state")=="BLOCKED") else None
            if source is None:
                source = {k:previous.get(k) for k in ("state","supervisor_pid","launcher_pid","config_sha256","launch_mode")}
            state["interrupted_supervision"] = source
            if state.get("launch_mode") == "online_resume":
                if source["state"] == "FINISHED" or (public / "public-run.json").exists():
                    raise ValueError("The recorded public session has already finished")
            if any(
                previous[key] != state[key]
                for key in BUILD_SEAL_KEYS
            ):
                raise ValueError(
                    "Recovery must use the original run configuration and worker"
                )
        identity = public.parent / "private/native-supervision.json"
        frozen = {k: state[k] for k in BUILD_SEAL_KEYS + ORIGIN_SEAL_KEYS}
        if recovery:
            original = json.loads(identity.read_bytes())
            if set(original) == set(BUILD_SEAL_KEYS):
                # A historical launch did not seal a commit. A restart cannot supply it.
                frozen = {k: frozen[k] for k in BUILD_SEAL_KEYS}
                state.update(implementation_commit=None, implementation_status="unsealed_origin")
            elif any(previous.get(k) != frozen[k] for k in ORIGIN_SEAL_KEYS):
                raise ValueError("Recovery changed the recorded implementation or original source")
            if original != frozen:
                raise ValueError("The recovered implementation or build differs from the private origin")
        else:
            if identity.exists():
                raise ValueError("The native run already has a private supervision receipt")
            persist_private(identity, frozen)
        if state.get("launch_mode") == "online_resume":
            stamp = uuid4().hex
            directory = public.parent / "private/online-resumes"
            directory.mkdir(mode=0o700, exist_ok=True)
            commands = sorted((public / "commands").glob("*.json"))
            last = json.loads(public_bytes(public,commands[-1])) if commands else {}
            original_events=[]
            for path in sorted((public/"events").glob("*.json")):
                raw=public_bytes(public,path)
                e=json.loads(raw)
                original_events.append({"sequence":e["sequence"],"event":e["event_id"],"command":e["command_ref"],
                                        "response":e["response_blob"],"descriptor_sha256":sha256(raw).hexdigest()})
            original_events.sort(key=lambda r:r["sequence"])
            head=public/"learning/cognitive-current.json"
            parent=json.loads(public_bytes(public,head))["manifest"] if head.exists() else None
            record = {"resume_id":stamp,"interrupted":state["interrupted_supervision"],
                      "cognitive_before":parent,"confirmed_before":original_events,
                      "supervisor":state["supervisor_pid"],"config_sha256":frozen["config_sha256"],
                      "native_access_sha256":sha256(public_bytes(public,public/"native-access.json")).hexdigest(),
                      "last_command":last.get("command_id"),"last_completion":last.get("completion")}
            persist_private(directory / (stamp+".json"),record)
            state["resume_id"] = stamp
        atomic_json(public / "supervision.json", state)
        try:
            yield
        except BaseException as exc:
            state.update(state="FAILED", reason=f"{type(exc).__name__}: {exc}")
            atomic_json(public / "supervision.json", state)
            raise


def supervise(root, config, public, *, expected_paths=None, recovery=False, resume=False, service_pid=None):
    existing = recovery or resume
    runtime = runtime_paths(root)
    public = host_public(runtime, public)
    data = tomllib.loads(config.read_text(encoding="utf-8"))
    review = review_settings(data)
    enforcement = data["execution"]["memory_enforcement"]
    if enforcement != "native_process":
        raise ValueError("Supervised runs require memory_enforcement=native_process")
    if not public.is_dir():
        raise NativeAccessUnavailable(f"Missing provisioned native public run directory: {public}")
    url = data["environment"]["base_url"].rstrip("/")
    if not existing and not (public / "native-access.json").is_file():
        if url.startswith("https://"):
            proof = remote_access_evidence(root, runtime, url, public)
        else:
            proof = native_access_evidence(root, runtime, url, public, service_pid=service_pid)
        atomic_json(public / "native-access.json", proof)
    private_identity = public.parent / "private/native-supervision.json"
    config_sha = sha256(config.read_bytes()).hexdigest()
    if existing and (not private_identity.is_file() or json.loads(private_identity.read_bytes())["config_sha256"] != config_sha):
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
    if existing:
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
    account = host_policy(runtime)["solver"]
    commit, implementation_status = implementation_identity(root, build)
    state = {
        "state": "RUNNING",
        "scope": None,
        "execution_mode": "native_host",
        "memory_enforcement": enforcement,
        "memory_limit_kind": "process_address_space" if solver_memory else "none",
        "solver_uid": account["uid"],
        "solver_gid": account["gid"],
        "supervisor_pid": os.getpid(),
        "launch_mode": "online_resume" if resume else "offline_recovery" if recovery else "fresh",
        "binary_sha256": worker_sha,
        "engine_identity": identity,
        "solver_source_sha256": build["source_sha256"],
        "learning_build": build,
        "implementation_commit": commit,
        "implementation_status": implementation_status,
        "native_access_sha256": sha256(public_bytes(public, public / "native-access.json")).hexdigest(),
        "arc_source_sha256": (sha256(public_bytes(public, public / "arc-source.json")).hexdigest()
                              if (public / "arc-source.json").is_file() else None),
        "solver_memory_bytes": solver_memory,
        "learning_memory_bytes": hard_memory,
        "config_sha256": config_sha,
        "policy_sha256": policy_sha,
        "runtime_deadline": None,
        "introspection": review,
        "introspection_log": "introspection-" + uuid4().hex + ".jsonl" if review else None,
    }
    feedback = None
    if "codex_feedback" in data:
        from scripts.v14_public_diagnosis_audit import native_window_feedback
        from .codex_feedback import FeedbackLedger, feedback_dir

        settings = data["codex_feedback"]
        directory = feedback_dir(config.parent / settings["audit_dir"], public)
        consumer = settings["consumer"]
        if not isinstance(consumer, str) or not consumer.strip():
            raise ValueError("Configure the Codex feedback execution session")
        ledger = FeedbackLedger(directory)
        state["codex_feedback"] = "configured"

        def feedback(notice):
            # An earlier terminal is still deliverable after a restart. The
            # new supervisor state cannot certify the earlier failure.
            if existing and notice["kind"] == "terminal" and notice["status"] != state["state"]:
                return ledger.publish(notice_projection(public, notice), (), consumer=consumer)
            return native_window_feedback(public, notice, ledger,
                                          build=state["implementation_commit"] or state["solver_source_sha256"],
                                          consumer=consumer)

    command = _solver_arguments(root, runtime, config, public, data, recovery=recovery, resume=resume)
    with (
        supervisor_liveness(public, state, recovery=existing),
        public_stream(public, public / ("recovery.log" if recovery else "solver.log"), "ab" if existing else "xb") as log,
        supervised_solver(runtime, "solver", command, cwd=public, memory=solver_memory,
                       stdout=log, stderr=subprocess.STDOUT) as solver,
        watch_resources(public.parent / "grade", os.getpid(), "supervisor", public=public,
                        max_gap=review["max_gap_seconds"] if review else None) as sampler,
        review_service(public, review, sampler, state),
        watch_public_windows(public, atomic_json, recovered=existing, feedback=feedback) as windows,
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
                    serviced,
                    memory_enforcement=enforcement, runtime=runtime,
                    **({"stop_requested": tail_deferred} if background else {}),
                )
                sleep(0.05)
        finally:
            try:
                stop_native_process(solver)
            finally:
                signal.signal(signal.SIGTERM, handler)
        code = solver.wait()
        state.update(
            state="FINISHED" if code == 0 else "BLOCKED" if resume and code==SUPERVISOR_BLOCKED else "FAILED",
            code=code,
            jobs=sorted(
                path.parent.name
                for path in public.glob("learning/job-*/worker-status.json")
            ),
        )
        atomic_json(public / "supervision.json", state)
        windows.final_state = state["state"]
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--public-dir", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--recover-learning", action="store_true")
    modes.add_argument("--resume-online", action="store_true", help="continue the original open scorecard from its confirmed prefix")
    parser.add_argument("--service-pid", type=int, help="verified original local service for a fresh public session")
    args = parser.parse_args()
    if (args.recover_learning or args.resume_online) and args.public_dir is None:
        parser.error("Recovery and resumption require --public-dir")
    root = Path(__file__).resolve().parents[3]
    config = args.config.resolve()
    if args.public_dir is None:
        data = tomllib.loads(config.read_text(encoding="utf-8"))
        run_root = run_output_root(root, config, data["run_root"])
        public = run_root / (data["run_name"] + "-" + uuid4().hex) / "public"
    else:
        public = args.public_dir.resolve()
    if not (args.recover_learning or args.resume_online):
        if public.name != "public":
            parser.error("The configured public directory must be the public subdirectory of its case")
        prepare_native_case(root, runtime_paths(root), public.parent)
    print(public, flush=True)
    with record_disk_usage(public.parent):
        return supervise(root, config, public, recovery=args.recover_learning, resume=args.resume_online, service_pid=args.service_pid)


if __name__ == "__main__":
    raise SystemExit(main())
