"""Run acceptance tasks with checked dependencies and hash-linked reports."""

import json
import re
import subprocess
import tomllib
from hashlib import file_digest
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from hashlib import sha256
from pathlib import Path

from .contracts import Contracts, schema_id
from .isolation import NativeAccessUnavailable, NativeAccessViolation, check_build_access
from .run import STATUS_EXIT, aggregate_status, read_task, run_task, worktree_digest, worktree_files, write_json
from .stitch import LEARNING_PROTOCOL, build_identity
from .toolchain import native_python, native_python_path


def learning_source_digest(root):
    return worktree_digest(root, sources_only=True)


def learning_build_identity(root, runtime, *, compute_paths=None):
    python = Path(runtime["compute_python"]["executable"])
    backends = {"factor_kernel": root / "target/release/factor-kernel", "solver_python": python, "circuit_python": python}
    for name, supplied in (compute_paths or {}).items():
        if name not in backends:
            raise ValueError(f"Unknown compute backend: {name}")
        expected = backends[name]
        candidate = native_python_path(supplied) if name.endswith("_python") else Path(supplied)
        if not candidate.is_absolute() or not (
            candidate.resolve() == expected.resolve()
            or candidate.is_file() and expected.is_file() and candidate.samefile(expected)
        ):
            raise ValueError(f"Backend {name} differs from its configured host executable")
    # The evidence can identify a backend. Only launch the coordinator's own path.
    stitch = root / "target/release/tddesc-stitch"
    sources = list(worktree_files(root, sources_only=True))
    tools = {Path(runtime["python"]["executable"]), python, stitch, backends["factor_kernel"]}
    check_build_access(root, runtime, [*sources, *(path for path in tools if path.is_file())])
    pins = {}
    known = {}
    for name, path in sorted(backends.items()):
        path = Path(path)
        if not path.is_file():
            pins[name] = None
            continue
        command = (str(path), "-I", "-m", "tddesc_compute.worker") if name.endswith("_python") else (str(path),)
        if command not in known:
            if name.endswith("_python"):
                native_python(path, runtime["compute_python"]["version"])
            pin = subprocess.check_output([*command, "--identity"], text=True).strip()
            if not re.fullmatch(r"[0-9a-f]{64}", pin):
                raise ValueError(f"Invalid backend identity for {name}")
            known[command] = pin
        pins[name] = known[command]
    return {
        "compute_backends": pins,
        "source_sha256": learning_source_digest(root),
        "worker": build_identity(root, root / "target/release/tddesc-stitch")
        if (root / "target/release/tddesc-stitch").is_file() else None,
        "factor_kernel": sha256((root / "target/release/factor-kernel").read_bytes()).hexdigest()
        if (root / "target/release/factor-kernel").is_file() else None,
        "policy_sha256": sha256((root / "config/stitch.toml").read_bytes()).hexdigest(),
        "circuit_posterior_sha256": sha256((root / "config/circuit-posterior.toml").read_bytes()).hexdigest(),
        "protocol_version": LEARNING_PROTOCOL,
        "toolchains": {
            name: runtime[name]["version"]
            for name in ("julia", "python", "compute_python", "rustc", "cargo")
        },
        "locks": {
            name: sha256((root / name).read_bytes()).hexdigest()
            for name in ("Cargo.lock", "python/uv.lock", "python/compute/uv.lock", "julia/TddESCat/Manifest.toml")
        },
    }


def parse_suite(path):
    definition = tomllib.loads(path.read_text(encoding="utf-8"))
    fields = {"schema_version", "suite_id", "artifact_root", "tasks"}
    if (
        not fields <= definition.keys()
        or definition.keys() - fields - {"prerequisite_suite", "uncovered", "observation_tasks"}
        or type(definition["schema_version"]) is not int
        or definition["schema_version"] != 1
        or not re.fullmatch(r"[A-Za-z0-9_.-]+", definition["suite_id"])
    ):
        raise ValueError("Malformed suite")
    tasks = {}
    for task in definition["tasks"]:
        identifier = task["id"]
        if (
            set(task) != {"id", "config", "required", "depends_on"}
            or identifier in tasks
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", identifier)
            or type(task["required"]) is not bool
            or not isinstance(task["depends_on"], list)
        ):
            raise ValueError("Malformed or duplicate task")
        config_path = (path.parent / task["config"]).resolve()
        if config_path.parent != path.parent or not config_path.is_file():
            raise ValueError(
                "Suite task config must be a member of this config directory"
            )
        tasks[identifier] = {**task, "config": config_path}
    uncovered, observations = definition.get("uncovered", []), definition.get("observation_tasks", {})
    if (not isinstance(uncovered, list) or not isinstance(observations, dict)
            or not all(isinstance(k,str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*",k)
                       for k in (*uncovered,*observations))
            or len(uncovered) != len(set(uncovered))
            or set(uncovered) & (set(observations) | set(tasks)) or set(observations) & set(tasks)
            or any(owner not in tasks for owner in observations.values())
            or not (tasks or uncovered)):
        raise ValueError("Malformed coverage responsibilities")
    prior = definition.get("prerequisite_suite")
    if prior is not None and (
        not isinstance(prior, str)
        or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", prior)
        or prior == definition["suite_id"]
    ):
        raise ValueError("Invalid prerequisite suite")
    remaining = dict(tasks)
    order = []
    ready = set()
    while remaining:
        available = [
            identifier
            for identifier, task in remaining.items()
            if set(task["depends_on"]) <= ready
        ]
        if not available:
            raise ValueError("Unknown dependency or cycle in the suite")
        for identifier in available:
            ready.add(identifier)
            order.append(remaining.pop(identifier))
    return definition, order


def verified_prerequisite(
    contracts, suite_path, previous_path, identifier, active_build
):
    if previous_path is None or not previous_path.is_file():
        return False
    previous = json.loads(previous_path.read_bytes())
    contracts.validate(schema_id("v1", "acceptance"), previous)
    if previous["suite_id"] != identifier or previous["status"] != "PASS":
        return False
    definition_path = suite_path.parent / (identifier + ".toml")
    previous_suite, expected = parse_suite(definition_path)
    if previous_suite.get("uncovered"):
        return False
    grades = {task["id"]: task for task in previous["tasks"]}
    root = previous_path.resolve().parent.parent
    provenance_path = root / "public/provenance.json"
    if not provenance_path.is_file():
        return False
    provenance = json.loads(provenance_path.read_bytes())
    if (
        not active_build
        or provenance.get("learning_build") != active_build
        or provenance.get("suite_config_sha256")
        != sha256(definition_path.read_bytes()).hexdigest()
    ):
        return False
    for task in expected:
        if not task["required"]:
            continue
        name = task["id"]
        result = grades.get(name, {})
        if result.get("status") != "PASS":
            return False
        child = root / "tasks" / name / "public"
        report, manifest = child / "acceptance.json", child / "manifest.json"
        if not report.is_file() or not manifest.is_file():
            return False
        if report.relative_to(root).as_posix() not in result["assertion_refs"]:
            return False
        report_bytes = report.read_bytes()
        if provenance.get(name) != {
            "acceptance_sha256": sha256(report_bytes).hexdigest(),
            "manifest_sha256": sha256(manifest.read_bytes()).hexdigest(),
        }:
            return False
        frozen = json.loads(manifest.read_bytes())
        contracts.validate(schema_id("v1", "manifest"), frozen)
        if (frozen["execution_mode"] != "native_host"
                or frozen["config_sha256"] != sha256(task["config"].read_bytes()).hexdigest()):
            return False
        source = child / "source-identity.json"
        if not source.is_file() or json.loads(source.read_bytes()).get("learning_build") != active_build:
            return False
        sealed = child.parent/"grade"
        if (not (sealed/"manifest.json").is_file() or json.loads((sealed/"manifest.json").read_bytes()) != frozen
                or not (sealed/"source-identity.json").is_file()
                or json.loads((sealed/"source-identity.json").read_bytes()) != active_build):
            return False
        index = sealed/"evidence-index.json"
        assertions = sealed/"assertions.jsonl"
        if not index.is_file() or not assertions.is_file():
            return False
        evidence = json.loads(index.read_bytes())
        if not evidence:
            return False
        for relative, digest in evidence.items():
            file = (child.parent/relative).resolve()
            if not file.is_relative_to(child.parent) or not file.is_file():
                return False
            with file.open("rb") as stream:
                if file_digest(stream,"sha256").hexdigest()!=digest:
                    return False
        grade = json.loads(report_bytes)
        contracts.validate(schema_id("v1", "acceptance"), grade)
        if (grade["status"] != "PASS" or not grade["tasks"]
                or any(row["status"] != "PASS" for row in grade["tasks"])):
            return False
    return True


def run_suite(root, path, run, runtime, prerequisite=None, *, jobs=1):
    if type(jobs) is not int or jobs<1:
        raise ValueError("Suite jobs must be a positive integer")
    suite, ordered = parse_suite(path)
    contracts = Contracts(root / "protocol/v1")
    required_previous = suite.get("prerequisite_suite")
    active_build = None
    build_failure = None
    if ordered:
        try:
            active_build = learning_build_identity(root, runtime)
        except (NativeAccessUnavailable, NativeAccessViolation) as exc:
            build_failure = exc
    upstream_pass = required_previous is None or verified_prerequisite(
        contracts, path, prerequisite, required_previous, active_build
    )
    origin = {
        "worktree_sha256": worktree_digest(root),
        "learning_build": active_build,
        "suite_config_sha256": sha256(path.read_bytes()).hexdigest(),
        "prerequisite_sha256": None
        if prerequisite is None or not prerequisite.is_file()
        else sha256(prerequisite.read_bytes()).hexdigest(),
    }

    def run_entry(entry, missing):
        identifier = entry["id"]
        result = {"id": identifier, "assertion_refs": [], "reason": None}
        provenance = None
        if build_failure is not None:
            result.update(status="BLOCKED" if isinstance(build_failure, NativeAccessUnavailable) else "FAIL",
                          reason=str(build_failure))
        elif missing:
            result.update(status="BLOCKED", reason="requires_pass:" + ",".join(missing))
        else:
            child = run / "tasks" / identifier
            child.mkdir(parents=True,exist_ok=True)
            task = read_task(entry["config"])
            try:
                run_task(root, entry["config"], task, child, runtime)
                report = child / "public" / "acceptance.json"
                report_bytes = report.read_bytes()
                accepted = json.loads(report_bytes)
                contracts.validate(schema_id("v1", "acceptance"), accepted)
                result.update(
                    status=accepted["status"],
                    assertion_refs=[report.relative_to(run).as_posix()],
                )
                provenance = {
                    "acceptance_sha256": sha256(report_bytes).hexdigest(),
                    "manifest_sha256": sha256(
                        (child / "public/manifest.json").read_bytes()
                    ).hexdigest(),
                }
                if accepted["status"] != "PASS":
                    reasons = [
                        v["reason"]
                        for v in accepted["tasks"]
                        if v["reason"] is not None
                    ]
                    result["reason"] = ",".join(reasons) or accepted["status"]
            except (NativeAccessUnavailable,NativeAccessViolation) as exc:
                result.update(status="BLOCKED" if isinstance(exc,NativeAccessUnavailable) else "FAIL",reason=str(exc))
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                result.update(
                    status="FAIL", reason=f"runner_error:{type(exc).__name__}"
                )
        return result, provenance

    ledger, running = {}, {}
    pending = dict((entry["id"], entry) for entry in ordered)
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        while pending or running:
            for identifier, entry in list(pending.items()):
                if len(running) == jobs:
                    break
                deps = entry["depends_on"]
                if all(dep in ledger for dep in deps):
                    missing = [dep for dep in deps if ledger[dep]["status"] != "PASS"]
                    running[pool.submit(run_entry, entry, missing)] = identifier
                    del pending[identifier]
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                identifier = running.pop(future)
                result, provenance = future.result()
                ledger[identifier] = result
                if provenance is not None:
                    origin[identifier] = provenance
    graded = [ledger[entry["id"]] for entry in ordered]
    mandatory = {ledger[x["id"]]["status"] for x in ordered if x["required"]}
    for identifier in suite.get("uncovered", []):
        graded.append({"id":identifier, "status":"UNCOVERED", "assertion_refs":[],
                       "reason":"no_checker_for_this_obligation_on_original_public_evidence"})
        mandatory.add("UNCOVERED")
    for identifier, owner in suite.get("observation_tasks", {}).items():
        child = run / "tasks" / owner / "public/acceptance.json"
        item = None
        if child.is_file():
            report = json.loads(child.read_bytes())
            item = next((row for row in report["tasks"] if row["id"] == identifier), None)
        if item is None:
            owner_status = ledger[owner]["status"]
            status = owner_status if owner_status in ("BLOCKED","NOT_RUN","FAIL") else "UNCOVERED"
            obligation = {"id":identifier,"status":status,"assertion_refs":[],
                          "reason":"official_checker_has_no_evidence_for_obligation"}
        else:
            obligation = {**item, "assertion_refs":[(child.parent.parent / ref).relative_to(run).as_posix()
                                                   for ref in item["assertion_refs"]]}
        graded.append(obligation)
        mandatory.add(obligation["status"])
    if not upstream_pass:
        graded.append({"id":"prerequisite." + required_previous, "status":"BLOCKED",
                       "assertion_refs":[],"reason":"requires_pass_with_matching_build:" + required_previous})
        mandatory.add("BLOCKED")
    status = aggregate_status(mandatory) if mandatory else "PASS"
    if active_build is not None:
        try:
            if learning_build_identity(root, runtime) != active_build:
                origin["integrity_failure"] = "learning_build_changed_during_suite"
                status = "FAIL"
        except (NativeAccessUnavailable, NativeAccessViolation) as exc:
            origin["integrity_failure"] = str(exc)
            status = "FAIL"
    report = {
        "schema_version": 1,
        "run_id": run.name,
        "suite_id": suite["suite_id"],
        "status": status,
        "evidence_scope": "evidence",
        "tasks": graded,
    }
    contracts.validate(schema_id("v1", "acceptance"), report)
    write_json(run / "public/provenance.json", origin)
    write_json(run / "public/acceptance.json", report)
    print(f"{status} {run}", flush=True)
    return STATUS_EXIT[status]
