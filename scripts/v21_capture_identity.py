"""Audit-only identity and debit records. Nothing here is passed to the solver."""
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import subprocess
import tomllib

from scripts.v14_public_validation import diagnostic_report_path, read_diagnostic_report
from scripts.v18_public_pair import installed_source, selected_public
from tddesc_tools.toolchain import runtime_config
from tddesc_tools.public_run import compute_paths
from tddesc_tools.run import runtime_paths
from tddesc_tools.suite import learning_build_identity
from tests.bench.check_public25 import source_manifest

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "config/v14_public25.toml"
COMMON_AGENT = ROOT / "config/v21_common_public25.toml"
SUITE = ROOT / "config/acceptance/arc_public25.toml"
PROFILE = ROOT / "config/v21_diagnostic.toml"
COMMON_PROFILE = ROOT / "config/v21_common_diagnostic.toml"
STAGES = ("diagnostic", "verify-diagnostic", "windows", "action-categories")


def budget(profile=None):
    settings = tomllib.loads((profile or PROFILE).read_text())
    if (set(settings) != {"schema_version", "scope", "ordinary_actions"}
            or type(settings["schema_version"]) is not int or settings["schema_version"] != 1
            or settings["scope"] != "bounded_diagnostics"
            or type(settings["ordinary_actions"]) is not int or settings["ordinary_actions"] < 1):
        raise ValueError("Invalid bounded diagnostic profile")
    return settings["ordinary_actions"]


def file_digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verifier_identity():
    return dict(commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                dirty=bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)),
                benchmarks={p.name: file_digest(p) for p in sorted([*(ROOT/"tests/bench").glob("v22_*"),
                    ROOT/"tests/bench/v21_probe_projection.py"])
                            if p.is_file() and p.suffix in (".py", ".jl")},
                scripts={f: file_digest(ROOT / "scripts" / f) for f in (
                    "v21_capture_identity.py", "v21_public25.py", "v21_collect.py", "v21_native_report.py",
                    "v14_public_validation.py", "v14_public_windows.py", "v21_action_category.py",
                    "v22_window_archive.py", "v22_health.py", "v22_step_readings.py", "v22_live_health.py",
                    "v22_health_review.py", "v22_health_catalog.py", "check_v13_process.py", "v21_scoped_claims.py",
                    "v21_projection.py", "v21_process_audit.py", "v14_public_prefix.py",
                    "v22_operational.py", "v22_reader_check.py", "v22_commitment.py", "v22_acceptance.py", "v22_regression.py",
                    "v22_receipts.py", "v22_timing.py", "v22_forks.py", "v22_projection.py", "v22_object_history.py",
                    "v22_fresh_readers.py", "v22_sdk_branches.py", "v22_cap_extensions.py", "v22_reader_receipts.py",
                    "v21_question_readings.py", "v14_public_diagnosis_audit.py", "v18_scalar_work.py",
                    "v22_scope_trials.py", "v22_agenda.py", "v22_authority.py", "v22_ranking.py",
                    "v22_methods.py", "v22_method_trials.py", "v22_publish_gain.py", "v22_transfer_seal.py",
                    "v22_transfer.py", "v22_transfer_seal.jl", "v22_notebook.py", "v22_notebook_bootstrap.py",
                    "v22_protocol.py", "v22_capabilities.py", "v22_transfer_target.py", "v21_transport_audit.py", "v21_viewport_audit.py")})


def action_category_identity(path=None, *, probe=False):
    settings = path or runtime_config(ROOT).with_name("action-category.toml")
    if not settings.is_file():
        raise ValueError(f"Missing required native CAP configuration: {settings}")
    raw = settings.read_bytes()
    cfg = tomllib.loads(raw.decode("utf-8"))
    if (set(cfg) != {"schema_version", "executable", "package_roots", "versions"}
            or type(cfg["schema_version"]) is not int or cfg["schema_version"] != 1):
        raise ValueError("Invalid native CAP configuration")
    gap, roots, versions = cfg["executable"], cfg["package_roots"], cfg["versions"]
    if (not isinstance(gap, str) or not Path(gap).is_absolute() or not Path(gap).is_file()
            or not os.access(gap, os.X_OK)):
        raise ValueError(f"Missing native CAP executable: {gap}")
    if (not isinstance(roots, list) or not roots or not all(isinstance(r, str) and ";" not in r
            and Path(r).is_absolute() and Path(r).is_dir() for r in roots)
            or len({Path(r).resolve() for r in roots}) != len(roots)):
        raise ValueError(f"Missing or duplicate native CAP package roots in {settings}")
    names = ("gap", "cap", "finsets_for_cap")
    if (not isinstance(versions, dict) or set(versions) != set(names)
            or not all(isinstance(v, str) and re.fullmatch(r"[0-9]+([.-][0-9]+)+", v)
                       for v in versions.values())):
        raise ValueError(f"Invalid native CAP version identity in {settings}")
    from scripts.v21_action_category import ACTION_OPERATIONS, ACTION_PROTOCOL

    package = ROOT / "gap/ActionCognition"
    program = package / "bin/serve.g"
    expected = [versions[k] for k in names]
    paths = sorted(path for path in package.rglob("*") if path.is_file()
                   and path.suffix in (".g", ".gd", ".gi", ".proof", ".tsv") and path.relative_to(package).parts[0] != "tst")
    if program not in paths:
        raise ValueError("Missing ActionCognition package")
    contents = "".join(f"{path.relative_to(package)}={file_digest(path)}\n" for path in paths)
    if probe:
        from scripts.v22_protocol import generate
        generate(ROOT)
        if Path(roots[-1]).resolve() != Path(gap).resolve().parent:
            raise ValueError("Invalid GAP root order")
        result = subprocess.run([gap, "-l", ";".join(roots), "-b", "-q", "-r", "-A",
                                 "--quitonbreak", "--alwaystrace", str(program)],
                                input=f"{ACTION_PROTOCOL} 1 0 0 0\n{ACTION_PROTOCOL} 1 1 0 0\n", text=True, capture_output=True, timeout=120)
        ready = ["ready", str(ACTION_PROTOCOL), "1", "0", *expected, ",".join(ACTION_OPERATIONS)]
        if (result.returncode or result.stderr or
                result.stdout.split() != [*ready, "finished", str(ACTION_PROTOCOL), "1", "1", "0", "0"]):
            raise ValueError(f"Native CAP preflight failed, expected {expected}, "
                             f"loaded {result.stdout[:250]!r}, {result.stderr[:500]}")
    return dict(version=3, settings=sha256(raw).hexdigest(), binary=file_digest(Path(gap)),
                versions=expected, program=sha256(contents.encode()).hexdigest(),
                protocol=ACTION_PROTOCOL, operations=ACTION_OPERATIONS.copy())


def check_action_category(public, seal):
    if "native_action_category" not in seal:
        return  # historical collection schema
    session = json.loads((public / "learning/session.json").read_bytes())
    if ("native_action_category" not in session
            or session["native_action_category"] != seal["native_action_category"]):
        raise ValueError("Native action category differs from the sealed launch")


def runtime_template(profile):
    if profile == PROFILE:
        return AGENT
    if profile != COMMON_PROFILE:
        raise ValueError("Unknown diagnostic profile")
    old = tomllib.loads(AGENT.read_text())
    current = tomllib.loads(COMMON_AGENT.read_text())
    execution = current["execution"]
    options = (execution.pop("julia_opt_level", None), execution.pop("solver_heap_hint_bytes", None))
    if (options != (1, 8 << 30) or not all(type(v) is int for v in options) or current != old):
        raise ValueError("Changed common runtime options or solver policy")
    return COMMON_AGENT


def capture_identity(source, games, *, profile=PROFILE):
    agent = runtime_template(profile)
    review = verifier_identity()
    if review["dirty"]:
        raise RuntimeError("Capture requires a pinned clean build")
    suite = tomllib.loads(SUITE.read_text())
    if suite["game_ids"] != games:
        raise ValueError("Public suite changed")
    official = source_manifest(source / "offline_public_games_manifest.json", source / "environment_files", games)
    paths = compute_paths(agent, tomllib.loads(agent.read_text()))
    build = learning_build_identity(ROOT, runtime_paths(ROOT), compute_paths=paths)
    return dict(schema=1, scope="bounded_diagnostics", commit=review["commit"], games=games,
                budget=budget(profile), budget_source=str(profile.relative_to(ROOT)) + "#ordinary_actions",
                profile=file_digest(profile), suite=file_digest(SUITE), unused_suite_cap=suite["actions_per_game"],
                bundle=str(source), official=official, agent=file_digest(agent), launch_build=build,
                verifier=review, build_root=str(ROOT), native_action_category=action_category_identity())


def attempt_ledger(capture, game, selected=None):
    """Count sent but unconfirmed requests too, even if evaluation never returned."""
    rows = []
    for name in ("initial", "transport-retry"):
        public = capture / game / ("" if name == "initial" else name) / "public"
        if not public.is_dir():
            continue
        h = sha256()
        count = paid = resets = pending = 0
        directory = public / "commands"
        for path in sorted(directory.glob("*.json")):
            data = path.read_bytes()
            cmd = json.loads(data)
            if cmd["command_id"] != path.stem:
                raise ValueError("Command identity differs from its journal path")
            h.update(sha256(data).digest())
            count += 1
            if cmd["completion"] in ("confirmed", "sent", "outcome_unknown"):
                paid += cmd["kind"] == "action"
                resets += cmd["kind"] == "reset"
                pending += cmd["completion"] != "confirmed" and cmd["kind"] in ("action", "reset")
        rows.append(dict(attempt=name, selected=name == selected, commands=count, command_chain=h.hexdigest(),
                         charged_actions=paid if directory.is_dir() else None, resets=resets if directory.is_dir() else None,
                         unconfirmed=pending if directory.is_dir() else None))
    return rows


def original_case(capture, game, seal=None, *, report=None):
    """Retain the original outcome independently of the later verifier's exit."""
    path = diagnostic_report_path(capture)
    identity = capture / "identity.json"
    result = dict(identity=file_digest(identity) if identity.is_file() else None, report=None, selected=None,
                  origin=None, completed=False)
    if path.is_file():
        result["report"] = file_digest(path)
        data = read_diagnostic_report(capture) if report is None else report
        result.update(origin=data.get("v18_origin"), completed=data.get("budget_completed_or_won") is True)
        run = data.get("environment_run")
        if run:
            pin = json.loads(identity.read_bytes())
            public = selected_public(capture, pin, run)
            if pin["game"] != game:
                raise ValueError("Foreign capture")
            if seal is not None and (
                pin["ordinary_action_budget"] != seal["budget"] or pin["git_commit"] != seal["commit"]
                or pin.get("diagnostic_overrides") or pin["agent_template"] != seal["agent"]
                or pin["official_source"] != installed_source(seal["official"], game)
                or pin["launch_build"] != seal["launch_build"] or data.get("ending_build") != seal["launch_build"]
            ):
                raise ValueError("Capture differs from the sealed launch")
            if seal is not None:
                check_action_category(public, seal)
            result["selected"] = run.get("selected_attempt") or "initial"
    result["attempts"] = attempt_ledger(capture, game, result["selected"])
    return result


def require_original(original, game, limit, status):
    """Rechecking must never turn a failed publication into a successful collection."""
    stages = status["stages"]
    if (status["game"] != game or status["budget"] != limit or status["status"] != "audited"
            or set(stages) != set(STAGES) or any(type(code) is not int or code != 0 for code in stages.values())
            or status["original"] != original or original["completed"] is not True
            or (original["origin"] or {}).get("status") != "verified_bounded_launch"):
        raise ValueError("Original collection failed, changed or lacks a mandatory stage")
    attempts = original["attempts"]
    expected = ["initial"] + (["transport-retry"] if original["selected"] == "transport-retry" else [])
    if (original["selected"] not in ("initial", "transport-retry")
            or [a["attempt"] for a in attempts] != expected or not attempts[-1]["selected"]
            or attempts[-1]["unconfirmed"] != 0
            or any(type(a["charged_actions"]) is not int for a in attempts)
            or sum(a["charged_actions"] for a in attempts) > limit
            or sum(a["charged_actions"] for a in attempts[:-1]) != original["origin"]["earlier_charges"]):
        raise ValueError("Incomplete or inconsistent payment history")
