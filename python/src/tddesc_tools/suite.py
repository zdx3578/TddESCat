"""Run acceptance tasks with checked dependencies and hash-linked reports."""

import json
import os
import re
import subprocess
import tomllib
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from hashlib import file_digest, sha256
from pathlib import Path

from jsonschema.exceptions import ValidationError

from .contracts import Contracts, schema_id
from .isolation import NativeAccessUnavailable, NativeAccessViolation, check_build_access
from .run import (MODULES, STATUS_EXIT, aggregate_status, expected_assertions, read_task,
                  run_task, worktree_digest, worktree_files, write_json)
from .stitch import LEARNING_PROTOCOL, build_identity
from .toolchain import native_python, native_python_path, runtime_identity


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
        launcher = root / "python/compute/src/tddesc_compute/launch.py"
        command = (str(path), "-I", str(launcher)) if name.endswith("_python") else (str(path),)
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
        "runtime_config": runtime_identity(root, runtime),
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


_RECEIPT_ERRORS = (OSError, ValueError, TypeError, KeyError, RecursionError, ValidationError)
_RUN_ERRORS = (*_RECEIPT_ERRORS, subprocess.SubprocessError)
_ASSERTION_REFS = ["grade/assertions.jsonl", "grade/evidence-index.json"]
# run_task writes these reports after it indexes the checker's evidence.
_AFTER_GRADING = {"public/acceptance.json", "public/report.md",
                  "public/artifact-index.json", "grade/evidence-index.json"}


def _digest(path):
    if not path.is_file():
        raise ValueError(f"Missing receipt file: {path}")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _read_bytes(path):
    if not path.is_file():
        raise ValueError(f"Missing receipt file: {path}")
    return path.read_bytes()


def _read_json(path):
    return json.loads(_read_bytes(path))


def _json_receipt(path):
    raw = _read_bytes(path)
    return json.loads(raw), sha256(raw).hexdigest()


def _registered_rows(rows):
    if not isinstance(rows, list):
        raise ValueError("Expected a list of assertion rows")
    by_id = {row["id"]: row for row in rows}
    if len(by_id) != len(rows):
        raise ValueError("Duplicate assertion ID")
    return by_id


def _receipt_path(directory, relative, *, evidence=False):
    if (not isinstance(relative, str) or not relative or "\\" in relative
            or "\x00" in relative or relative == "." or ".." in Path(relative).parts
            or Path(relative).is_absolute() or Path(relative).as_posix() != relative):
        raise ValueError("Invalid relative evidence path")
    path = directory / relative
    try:
        resolved = path.resolve()
    except RuntimeError as exc:  # Path.resolve reports symlink loops this way in Python 3.12.
        raise ValueError(f"Unresolvable receipt path: {relative}") from exc
    if not resolved.is_relative_to(directory) or not evidence and resolved != path:
        raise ValueError(f"Evidence path is not local to its recorded location: {relative}")
    return resolved


def _member_receipt(contracts, child, config_path, report, report_digest, build, required_ids):
    """Reconcile a task's public verdicts with its frozen identity and raw checker evidence."""
    task = read_task(config_path)
    kind = task["kind"]
    rows = _registered_rows(report["tasks"])
    if (report["run_id"] != child.name or report["suite_id"] != task["output_name"]
            or report["evidence_scope"] != "environment" or set(rows) != set(expected_assertions(task))
            or (report["status"] == "PASS" and any(row["status"] != "PASS" for row in rows.values()))):
        raise ValueError("Task verdicts differ from the registered task")

    manifest, manifest_digest = _json_receipt(_receipt_path(child, "public/manifest.json"))
    contracts.validate(schema_id("v1", "manifest"), manifest)
    locks = {key: build["locks"][path] for key, path in (
        ("python", "python/uv.lock"), ("julia", "julia/TddESCat/Manifest.toml"), ("rust", "Cargo.lock"))}
    source = _read_json(_receipt_path(child, "public/source-identity.json"))
    if (manifest != _read_json(_receipt_path(child, "grade/manifest.json"))
            or manifest["run_id"] != child.name or manifest["suite_id"] != task["output_name"]
            or manifest["config_sha256"] != _digest(config_path) or manifest["locks"] != locks
            or manifest["runner"]["checker"] != MODULES[kind]
            or manifest["environment"] != ("real_public" if kind == "real_public" else "official_offline_http")
            or source != {"solver_source_sha256":build["source_sha256"], "learning_build":build}
            or _read_json(_receipt_path(child, "grade/source-identity.json")) != build):
        raise ValueError("Task manifest or frozen learning build differs")

    assertions = _receipt_path(child, _ASSERTION_REFS[0])
    index = _receipt_path(child, _ASSERTION_REFS[1])
    assertion_bytes = _read_bytes(assertions)
    raw = _registered_rows([json.loads(line) for line in assertion_bytes.splitlines()])
    digests, index_digest = _json_receipt(index)
    if not isinstance(digests, dict) or not digests or set(raw) - set(rows):
        raise ValueError("Unregistered assertions or missing evidence index")
    if report["status"] == "PASS" and set(rows) != set(raw):
        raise ValueError("Missing registered assertions")

    all_files = set()
    leaves = {}
    for name, assertion in raw.items():
        if not isinstance(assertion["evidence"], list):
            raise ValueError("Expected a list of evidence references")
        files_for_assertion = set()
        for relative in assertion["evidence"]:
            if relative not in leaves:
                location = _receipt_path(child, relative, evidence=True)
                if location.is_dir():
                    leaves[relative] = {file.relative_to(child).as_posix()
                                        for file in location.rglob("*") if file.is_file()} - _AFTER_GRADING
                else:
                    leaves[relative] = {location.relative_to(child).as_posix()} if location.is_file() else set()
            if name in required_ids and not leaves[relative]:
                raise ValueError(f"Missing evidence for {name}")
            files_for_assertion.update(leaves[relative])
        if name in required_ids and (not files_for_assertion or assertion["status"] != "PASS"
                or rows[name] != {"id":name, "status":"PASS", "assertion_refs":_ASSERTION_REFS,
                                  "reason":assertion["reason"]}):
            raise ValueError(f"Unsubstantiated positive assertion {name}")
        all_files.update(files_for_assertion)
    if not required_ids <= raw.keys() or set(digests) != all_files:
        raise ValueError("Evidence index differs from the raw assertion references")
    for relative, digest in digests.items():
        if relative in _AFTER_GRADING or _digest(_receipt_path(child, relative, evidence=True)) != digest:
            raise ValueError(f"Changed evidence artifact: {relative}")
    return {
        "acceptance_sha256": report_digest,
        "manifest_sha256": manifest_digest,
        "assertions_sha256": sha256(assertion_bytes).hexdigest(),
        "evidence_index_sha256": index_digest,
    }


def _project_assertion(row, owner):
    return {**row, "assertion_refs":[f"tasks/{owner}/{ref}" for ref in row["assertion_refs"]]}


def _prerequisite_digest(contracts, suite_path, previous_path, identifier, active_build):
    """Untrusted, stale or incomplete receipts never grant an upstream qualification."""
    if (not active_build or previous_path is None or not isinstance(identifier, str)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", identifier)):
        return None
    try:
        previous_path = Path(previous_path)
        seen = set()
        top_digest = None
        expected_digest = None
        while identifier:
            if identifier in seen:
                return None
            seen.add(identifier)
            if previous_path.parts[-2:] != ("public", "acceptance.json"):
                return None
            root = previous_path.parent.parent.resolve()
            previous_path = _receipt_path(root, "public/acceptance.json")
            previous, receipt_digest = _json_receipt(previous_path)
            if expected_digest is not None and receipt_digest != expected_digest:
                return None
            if top_digest is None:
                top_digest = receipt_digest
            contracts.validate(schema_id("v1", "acceptance"), previous)
            definition_path = suite_path.parent / (identifier + ".toml")
            definition, entries = parse_suite(definition_path)
            observations = definition.get("observation_tasks", {})
            grades = _registered_rows(previous["tasks"])
            if (definition["suite_id"] != identifier or definition.get("uncovered")
                    or previous["suite_id"] != identifier or previous["run_id"] != root.name
                    or previous["status"] != "PASS" or previous["evidence_scope"] != "evidence"
                    or set(grades) != {e["id"] for e in entries} | set(observations)):
                return None
            origin = _read_json(_receipt_path(root, "public/provenance.json"))
            if (not isinstance(origin, dict) or origin.get("learning_build") != active_build
                    or origin.get("suite_config_sha256") != _digest(definition_path)
                    or "integrity_failure" in origin):
                return None
            for entry in entries:
                owner = entry["id"]
                registered = grades[owner]
                owned = {name for name, task_id in observations.items() if task_id == owner}
                if entry["required"] and registered["status"] != "PASS":
                    return None
                if any(grades[name]["status"] != "PASS" for name in owned):
                    return None
                if registered["status"] == "PASS" and (registered["reason"] is not None
                        or any(grades[dep]["status"] != "PASS" for dep in entry["depends_on"])):
                    return None
                if registered["status"] != "PASS" and not owned:
                    continue
                if registered["assertion_refs"] != [f"tasks/{owner}/public/acceptance.json"]:
                    return None
                child = _receipt_path(root, f"tasks/{owner}")
                report, report_digest = _json_receipt(_receipt_path(child, "public/acceptance.json"))
                contracts.validate(schema_id("v1", "acceptance"), report)
                rows = _registered_rows(report["tasks"])
                if report["status"] != registered["status"] or not owned <= rows.keys():
                    return None
                required_ids = set(rows) if report["status"] == "PASS" else owned
                receipt = _member_receipt(contracts, child, entry["config"], report, report_digest,
                                          active_build, required_ids)
                if receipt != origin.get(owner):
                    return None
                if any(grades[name] != _project_assertion(rows[name], owner) for name in owned):
                    return None
            identifier = definition.get("prerequisite_suite")
            if identifier:
                relative = origin["prerequisite_report"]
                expected_digest = origin["prerequisite_sha256"]
                if (not isinstance(relative, str) or Path(relative).is_absolute()
                        or not isinstance(expected_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_digest)):
                    return None
                previous_path = Path(os.path.abspath(root / relative))
        return top_digest
    except (*_RECEIPT_ERRORS, RuntimeError):
        return None


def verified_prerequisite(contracts, suite_path, previous_path, identifier, active_build):
    return _prerequisite_digest(contracts, suite_path, previous_path, identifier, active_build) is not None


def run_suite(root, path, run, runtime, prerequisite=None, *, jobs=1):
    if type(jobs) is not int or jobs<1:
        raise ValueError("Suite jobs must be a positive integer")
    run = run.resolve()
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
    origin = {
        "worktree_sha256": worktree_digest(root),
        "learning_build": active_build,
        "suite_config_sha256": sha256(path.read_bytes()).hexdigest(),
        "prerequisite_sha256": None,
    }

    def run_entry(entry, missing):
        identifier = entry["id"]
        result = {"id": identifier, "assertion_refs": [], "reason": None}
        provenance = None
        observations = {}
        if build_failure is not None:
            result.update(status="BLOCKED" if isinstance(build_failure, NativeAccessUnavailable) else "FAIL",
                          reason=str(build_failure))
        elif missing:
            result.update(status="BLOCKED", reason="requires_pass:" + ",".join(missing))
        else:
            try:
                child = _receipt_path(run, f"tasks/{identifier}")
                child.mkdir(parents=True, exist_ok=True)
                task = read_task(entry["config"])
                run_task(root, entry["config"], task, child, runtime)
                report = _receipt_path(child, "public/acceptance.json")
                accepted, report_digest = _json_receipt(report)
                contracts.validate(schema_id("v1", "acceptance"), accepted)
                rows = _registered_rows(accepted["tasks"])
                owned = {name for name, owner in suite.get("observation_tasks", {}).items()
                         if owner == identifier and name in rows}
                required_ids = (set(rows) if accepted["status"] == "PASS" else
                                {name for name in owned if rows[name]["status"] == "PASS"})
                if required_ids:
                    provenance = _member_receipt(contracts, child, entry["config"], accepted, report_digest,
                                                 active_build, required_ids)
                else:
                    provenance = {"acceptance_sha256":report_digest,
                                  "manifest_sha256":_digest(_receipt_path(child, "public/manifest.json"))}
                result.update(status=accepted["status"], assertion_refs=[report.relative_to(run).as_posix()])
                if accepted["status"] != "PASS":
                    reasons = [row["reason"] for row in rows.values() if row["reason"]]
                    result["reason"] = ",".join(reasons) or accepted["status"]
                observations = {name:_project_assertion(rows[name], identifier) for name in owned}
            except (NativeAccessUnavailable, NativeAccessViolation) as exc:
                result.update(status="BLOCKED" if isinstance(exc, NativeAccessUnavailable) else "FAIL", reason=str(exc))
            except _RUN_ERRORS as exc:
                result.update(status="FAIL", reason=f"runner_error:{type(exc).__name__}:{exc}")
        return result, provenance, observations

    ledger, running, observed = {}, {}, {}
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
                result, provenance, observations = future.result()
                observed.update(observations)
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
        obligation = observed.get(identifier)
        if obligation is None:
            owner_status = ledger[owner]["status"]
            status = owner_status if owner_status in ("BLOCKED", "NOT_RUN", "FAIL") else "UNCOVERED"
            obligation = {"id":identifier, "status":status, "assertion_refs":[],
                          "reason":"official_checker_has_no_evidence_for_obligation"}
        graded.append(obligation)
        mandatory.add(obligation["status"])
    if required_previous:
        origin["prerequisite_sha256"] = _prerequisite_digest(
            contracts, path, prerequisite, required_previous, active_build
        )
    if origin["prerequisite_sha256"]:
        origin["prerequisite_report"] = os.path.relpath(prerequisite, run)
    elif required_previous:
        graded.append({"id":"prerequisite." + required_previous, "status":"BLOCKED",
                       "assertion_refs":[], "reason":"requires_pass_with_matching_build:" + required_previous})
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
