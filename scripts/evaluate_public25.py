"""Evaluate the cold controller on all 25 versioned public games until completion."""

import argparse
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import nullcontext
from hashlib import file_digest, sha256
import fcntl
import os
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from time import monotonic
import tomllib

if __name__ == "__main__":
    source = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(source / "python/src"), str(source)]

from tddesc_tools.isolation import check_build_access, host_policy, prepare_native_case
from tddesc_tools.public_run import absolute_compute_settings, atomic_json, compute_paths
from tddesc_tools.run import (
    julia_command,
    julia_environment,
    read_task,
    runtime_paths,
    worktree_digest,
)
from tddesc_tools.stitch import build_identity
from tddesc_tools.storage import record_disk_usage
from tddesc_tools.suite import learning_build_identity
from tddesc_tools.toolchain import primary_checkout, run_output_root

from scripts.evaluate_public24 import ROOT, evaluate_native_case, unconfirmed_transport
from tests.bench.check_public25 import source_manifest


def prepare_cases(output, games, template, suite, bundle):
    runtime = runtime_paths(ROOT)
    settings = template.read_text(encoding="utf-8")
    data = tomllib.loads(settings)
    assert data["execution"]["max_public_commands"] == "unlimited"
    assert data["planning"]["autonomous"] is True
    assert data["environment"]["game_selection"] == "explicit"
    assert data["environment"]["competition_mode"] is False
    assert "prior_evidence" not in data["learning"]
    if data["execution"]["memory_enforcement"] != "native_process":
        raise ValueError("Formal gameplay requires an explicitly supervised native execution profile")
    engine_path = (template.parent / data["learning"]["engine"]).resolve()
    policy_path = (template.parent / data["learning"]["policy_file"]).resolve()

    settings = absolute_compute_settings(template, data, settings)
    settings = re.sub(
        r"(?m)^engine = .*$", f"engine = {json.dumps(str(engine_path))}", settings
    )
    settings = re.sub(
        r"(?m)^policy_file = .*$",
        f"policy_file = {json.dumps(str(policy_path))}",
        settings,
    )
    for game in games:
        case = output / game
        prepare_native_case(ROOT, runtime, case)
        if (case / "agent.toml").exists() or (case / "task.toml").exists():
            raise ValueError(f"Refusing to overwrite the configuration of an earlier case: {case}")
        (case / "agent.toml").write_text(
            re.sub(r"(?m)^game_id = .*$", f'game_id = "{game}"', settings),
            encoding="utf-8",
        )
        (case / "task.toml").write_text(
            'schema_version = 1\nkind = "autonomous_offline"\n'
            f'output_name = "{template.stem.replace("_", "-")}"\nagent_config = "agent.toml"\n'
            f"environment_config = {json.dumps(str(suite['environment_config']))}\n"
            f"offline_bundle = {json.dumps(str(bundle))}\n",
            encoding="utf-8",
        )
    return engine_path, policy_path


def game_verdict(row):
    verified = row.get("verified") is True and row.get("worker_exit") == 0
    if verified and row.get("state") == "WIN" and row.get("scorecard_win") is True:
        return "WIN"
    if verified:
        return "NOT_WON"
    return "UNVERIFIED" if row.get("started") else "BLOCKED"


def backend_receipts(public):
    counts = Counter()
    for path in (public / "learning").glob("job-*/worker-status.json"):
        status = json.loads(path.read_bytes())
        counts["stitch_jobs"] += 1
        if status["failure"] or status["code"] not in (0, 10, 22):
            counts["stitch_errors"] += 1
        elif status["code"] == 0:
            counts["stitch_completed"] += 1
        else:
            counts["stitch_partial"] += 1
    for path in (public / "learning/circuits").glob("*.json"):
        artifact = json.loads(path.read_bytes())
        counts["circuit_candidates"] += 1
        counts["circuit_calibrated"] += (
            artifact["applicable"] and artifact["calibration"]["accepted"]
        )
        counts["history_candidates"] += artifact.get("history") is not None
    for path in (public / "learning/circuit-jobs").glob("*.json"):
        pointer = json.loads(path.read_bytes())
        ref = pointer["ref"]
        if not re.fullmatch("[0-9a-f]{64}", ref):
            raise ValueError("Invalid circuit job reference")
        data = (public / "blobs" / ref).read_bytes()
        report = json.loads(data)
        if (sha256(data).hexdigest() != ref or report.get("format") != "circuit-job/v3"
                or pointer["id"] != path.stem or report["id"] != path.stem):
            raise ValueError("Circuit job does not match its published identity")
        counts["circuit_jobs"] += 1
        for member in report["members"].values():
            counts["circuit_fitted_members"] += member["status"] == "fitted"
            counts["circuit_unfinished_members"] += member["status"] == "unfinished"
            counts["circuit_conflicting_members"] += member["status"] == "conflict"
    for path in (public / "learning/histories").glob("*.json"):
        artifact = json.loads(path.read_bytes())
        counts["history_candidates"] += artifact["model"] is not None
        counts["history_published"] += artifact["applicable"] is True
    for path in (public / "decisions").glob("*.json"):
        decision = json.loads(path.read_bytes())
        if proof := decision.get("factor_role_proof"):
            counts["factor_binding_proofs"] += (
                proof.get("execution_status", proof.get("execution")) == "completed"
                and (proof["value"] or {}).get("entailed") is True
            )
        task = decision.get("public_relation_task") or {}
        obligation = task.get("obligation") or {}
        if decision.get("circuit_experiment"):
            command_file = public / "commands" / path.name
            command = json.loads(command_file.read_bytes()) if command_file.is_file() else {}
            if command.get("kind") == "action" and command.get("completion") == "confirmed":
                event = json.loads((public / "events" / (command["event_id"] + ".json")).read_bytes())
                if (event["command_ref"] != decision["command_id"] or event["action"] != decision["action"]
                        or event["before_ref"] != decision["before_ref"]):
                    raise ValueError("Circuit experiment and original intervention differ")
                from tests.bench.v14_program_process import circuit_dispatch_changed
                counts["circuit_confirmed_experiments"] += 1
                counts["statistical_dispatch_changes"] += circuit_dispatch_changed(decision)
        history = obligation.get("history") if isinstance(obligation, dict) else None
        # Concrete experiments also quote their observed action prefix under "history".
        if isinstance(history, dict) and isinstance(history.get("changed_action"), bool):
            counts["history_dispatches"] += 1
            counts["history_dispatch_changes"] += history["changed_action"]
    return dict(counts)


def campaign_report(games, finished):
    rows = [
        finished.get(game, {"game_id": game, "verdict": "PENDING"}) for game in games
    ]
    won = sum(row["verdict"] == "WIN" for row in rows)
    compute = Counter()
    for row in rows:
        compute.update(row.get("compute_receipts", {}))
    return {
        "status": "PASS"
        if won == len(games)
        else ("FAIL" if len(finished) == len(games) else "IN_PROGRESS"),
        "required_wins": len(games),
        "wins": won,
        "finished": len(finished),
        "peak_levels": sum(
            row.get("peak_levels", 0) for row in rows if row.get("verified")
        ),
        "compute_receipts": dict(compute),
        "games": rows,
    }


def sha256_file(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify_compute_profile(template, runtime):
    profile = tomllib.loads(template.read_text())
    check_build_access(ROOT, runtime, [template, ROOT / "scripts/run.jl", *compute_paths(template, profile).values()])
    command = julia_command(
        ROOT, runtime, ROOT / "scripts/run.jl", "--check-compute", str(template)
    )
    capabilities = json.loads(
        subprocess.check_output(command, cwd=ROOT, env=julia_environment(runtime))
    )
    settings = tomllib.loads(template.read_text(encoding="utf-8"))
    factor = (template.parent / settings["compute"]["factor_kernel"]).resolve()
    return {
        "capabilities": capabilities,
        "factor_kernel_sha256": sha256_file(factor),
        "compute_lock_sha256": sha256_file(ROOT / "python/compute/uv.lock"),
    }


def prepare_online_runtime(runtime):
    check_build_access(ROOT, runtime, [ROOT / "scripts/prepare_online.jl", Path(runtime["julia"]["executable"])])
    command = julia_command(ROOT, runtime, ROOT / "scripts/prepare_online.jl")
    started = monotonic()
    metadata = json.loads(
        subprocess.check_output(command, cwd=ROOT, env=julia_environment(runtime))
    )
    return {**metadata, "prepare_seconds": monotonic() - started}


def charged_ordinary_actions(public):
    count = 0
    for path in (public / "commands").glob("*.json"):
        command = json.loads(path.read_bytes())
        if command["kind"] == "action" and command["completion"] in ("sent", "outcome_unknown", "confirmed"):
            count += 1
    return count


def evaluate_game(case, game, runtime, *, cpu=None):
    result = evaluate_native_case(case, game, runtime, cpu=cpu)
    failure = None if result.get("verified") else unconfirmed_transport(case)
    if failure is None:
        return {**result, "compute_receipts": backend_receipts(case / "public")}
    first = {**result, "verdict": game_verdict(result), "transport_failure": failure}
    first["compute_receipts"] = backend_receipts(case / "public")
    # The previous GUID stays quarantined. Start a cold case and retain both
    # sets of public transactions independently.
    settings = (case / "agent.toml").read_text(encoding="utf-8")
    limit = tomllib.loads(settings)["execution"].get("max_ordinary_actions")
    if limit is not None:
        remaining = limit - charged_ordinary_actions(case / "public")
        if remaining <= 0:
            return first
        settings, changed = re.subn(
            r"(?m)^max_ordinary_actions\s*=.*$", f"max_ordinary_actions = {remaining}", settings
        )
        if changed != 1:
            raise ValueError("Cannot set the remaining ordinary action budget")
    retry = case / "transport-retry"
    prepare_native_case(ROOT, runtime, retry)
    (retry / "agent.toml").write_text(settings, encoding="utf-8")
    shutil.copyfile(case / "task.toml", retry / "task.toml")
    result = evaluate_native_case(retry, game, runtime, cpu=cpu)
    return {
        **result,
        "selected_attempt": retry.name,
        "discarded_transport_attempt": first,
        "compute_receipts": backend_receipts(retry / "public"),
    }


def official_bundle(root, suite, explicit=None):
    bundle = (explicit or suite["offline_bundle"]).resolve()
    if explicit is None and not bundle.is_dir():
        common = Path(subprocess.check_output(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=root, text=True).strip()).parent
        setting = tomllib.loads((root / "config/acceptance/arc_public25.toml").read_text())["offline_bundle"]
        bundle = (common / "config/acceptance" / setting).resolve()
    return bundle


def public_run_roots(root):
    return tuple(dict.fromkeys((run_output_root(root), root / "runs", primary_checkout(root) / "runs")))


def campaign_registries(root):
    return tuple(path / "v14-public25-registry" for path in public_run_roots(root))


def evaluated_campaign(args, context=None, *, verify=False):
    directory = args.output.resolve()
    report = directory / "public25.json"
    completed = context is not None and report.is_file() and "ending_build" in json.loads(report.read_bytes())
    # Reattaching to a closed campaign must not scan or modify its existing
    # disk accounting. A fresh campaign publishes after the optional audit.
    usage = nullcontext() if completed or (context is None and directory.exists()) else record_disk_usage(directory)
    with usage:
        result = evaluate_campaign(args, shared=context)
        if verify and context is not None:
            from scripts.v14_public_validation import audit
            from types import SimpleNamespace

            result = audit(ROOT, SimpleNamespace(campaign=directory, output=directory / "p44-verified.json",
                                                  agent=args.agent, bundle=args.bundle))
    return result, directory


def shared_public_campaign(args, *, verify=False):
    """Reserve the same formal session for both suite and standalone invocations."""
    agent = (getattr(args, "agent", None) or ROOT / "config/v14_public25.toml").resolve()
    if agent.stem != "v14_public25":
        if args.output is None:
            raise ValueError("This controller requires an explicit campaign directory")
        return evaluated_campaign(args)
    suite = read_task(ROOT / "config/acceptance/arc_public25.toml")
    bundle = official_bundle(ROOT, suite, args.bundle)
    settings = tomllib.loads(agent.read_text())
    if settings["execution"]["max_public_commands"] != "unlimited" or "max_ordinary_actions" in settings["execution"]:
        raise ValueError("Formal V14 P44 requires unlimited public commands and ordinary actions")
    context = {"commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
               "build": learning_build_identity(ROOT, runtime_paths(ROOT), compute_paths=compute_paths(agent, settings)),
               "profile": sha256_file(agent), "execution_mode": "native_host", "host_access": host_policy(runtime_paths(ROOT)),
               "official": source_manifest(bundle / "offline_public_games_manifest.json", bundle / "environment_files", suite["game_ids"])}
    key = sha256(json.dumps(context, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    shared_registry, *historical = campaign_registries(ROOT)
    registry = shared_registry / key
    registry.mkdir(parents=True, exist_ok=True)
    with (registry / "campaign.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pointer = registry / "location.json"
        records = (candidate / key / "location.json" for candidate in historical)
        existing = pointer if pointer.is_file() else next((p for p in records if p.is_file()), None)
        if existing is not None:
            record = json.loads(existing.read_bytes())
            if record["context"] != context:
                raise ValueError("Formal public campaign identity changed")
            directory = Path(record["directory"])
            if existing != pointer:
                if not (directory / "manifest.json").is_file():
                    raise ValueError(f"Historical campaign output is unavailable: {directory}")
                atomic_json(pointer, record)
        else:
            directory = (args.output or run_output_root(ROOT) / "v14-public25" / key).resolve()
            if directory.exists():
                manifest = json.loads((directory / "manifest.json").read_bytes())
                if (manifest.get("learning_build") != context["build"] or manifest.get("agent_sha256") != context["profile"]
                        or manifest.get("official_sources") != context["official"] or manifest["commit"] != context["commit"]):
                    raise ValueError("The requested public directory belongs to a different campaign")
            atomic_json(pointer, {"context": context, "directory": str(directory)})
        args.output, args.bundle, args.agent = directory, bundle, agent
        print(f"Formal public campaign {directory}", flush=True)
        return evaluated_campaign(args, context, verify=verify)


def campaign(args):
    result, _directory = shared_public_campaign(args, verify=True)
    return result


def evaluate_campaign(args, *, shared=None):
    runtime = runtime_paths(ROOT)
    catalog_config = ROOT / "config/acceptance/arc_public25.toml"
    suite = read_task(catalog_config)
    games = tuple(suite["game_ids"])
    bundle = official_bundle(ROOT, suite, args.bundle)
    catalog = bundle / "offline_public_games_manifest.json"
    if not catalog.is_file() or not (bundle / "environment_files").is_dir():
        raise ValueError(f"Official offline bundle missing: {bundle}")
    if not 1 <= args.workers <= len(games):
        raise ValueError("workers must be between 1 and 25")

    cpus = sorted(os.sched_getaffinity(0))[:args.workers]
    cpu_assignment = {game: cpus[i % len(cpus)] for i, game in enumerate(games)}
    output = args.output.resolve()
    template = getattr(args, "agent", None) or ROOT / "config/v14_public25.toml"
    template = template.resolve()
    settings = tomllib.loads(template.read_text())
    timed = "play_seconds" in settings["execution"]
    origin = getattr(args, "failed_from", None)
    selected = getattr(args, "failed_game", None)
    retest = None
    if origin or selected:
        if not timed or not origin or not selected or len(selected) != args.workers:
            raise ValueError("A cold retest needs the failed batch and one worker per selected game")
    if timed:
        from scripts import v22_day
        if shared or output.exists():
            raise ValueError("Timed play requires a new, independent directory")
        cpus = v22_day.slots(games, len(games) if origin else args.workers,
                             os.sched_getaffinity(0), settings, template)
        cpu_assignment = dict(zip(games, cpus, strict=True))
        frozen = v22_day.clean()
        suite_games = games
        official = source_manifest(catalog, bundle/"environment_files", suite_games)
        if origin:
            retest = v22_day.failed_slots(origin, selected, games, cpu_assignment, official, template, output, frozen)
            games = tuple(game for game in games if game in selected)
            cpu_assignment = {game: cpu_assignment[game] for game in games}
            cpus = list(cpu_assignment.values())
    if template.stem == "v14_public25" and (settings["execution"]["max_public_commands"] != "unlimited" or
                                            "max_ordinary_actions" in settings["execution"]):
        raise ValueError("Formal V14 P44 requires an unbounded action and command count")
    report_file = output / ("retest.json" if retest else "public25.json")
    previous = None
    if shared and (output / "manifest.json").is_file():
        previous = json.loads((output / "manifest.json").read_bytes())
        if (previous["learning_build"] != shared["build"] or previous["agent_sha256"] != shared["profile"]
                or previous["official_sources"] != shared["official"] or previous["commit"] != shared["commit"]):
            raise ValueError("Refusing to reuse a different formal campaign")
        if report_file.exists():
            report = json.loads(report_file.read_bytes())
            if "ending_build" in report:
                return 0 if report["status"] == "PASS" else 1
        if previous["cpu_assignment"] != cpu_assignment:
            raise ValueError("The resumed native CPU assignment differs from the original campaign")
    online_runtime = (
        prepare_online_runtime(runtime)
        if getattr(args, "precompile_online", False)
        else None
    )
    compute = verify_compute_profile(template, runtime)
    if previous is None:
        output.mkdir(parents=True)
        engine, policy = prepare_cases(output, games, template, suite, bundle)
    else:
        engine = (template.parent / settings["learning"]["engine"]).resolve()
        policy = (template.parent / settings["learning"]["policy_file"]).resolve()
    binaries = compute_paths(template, settings)
    build = learning_build_identity(ROOT, runtime, compute_paths=binaries)
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    manifest = {
        "schema_version": 1,
        "commit": commit,
        "learning_build": build,
        "agent_sha256": sha256_file(template),
        "worktree_sha256": worktree_digest(ROOT),
        "solver_source_sha256": worktree_digest(ROOT, sources_only=True),
        "engine": build_identity(ROOT, engine),
        "compute": compute,
        "online_runtime": online_runtime,
        "policy_sha256": sha256_file(policy),
        "profile_sha256": sha256_file(template),
        "catalog_sha256": sha256_file(catalog),
        **({"official_sources": shared["official"]} if shared else {}),
        "game_ids": games,
        "command_budget": "unlimited",
        "ordinary_action_budget": settings["execution"].get("max_ordinary_actions", "unlimited"),
        "wall_clock_budget_seconds": settings["execution"].get("play_seconds"),
        "workers": len(cpus),
        "execution_mode": "native_host", "cpu_assignment": cpu_assignment,
    }
    if timed:
        if frozen != commit or frozen != v22_day.clean():
            raise ValueError("Changed controller during timed preparation")
        manifest.update(official_sources=official, time_origin="per_game_first_ordinary_issue",
                        transport_retry=False, shared_evidence=False, method_authority=False,
                        scope="cold_public25_day")
        if retest:
            manifest.update(scope="cold_failed_retest", prior_failure=retest)
    if shared and (build != shared["build"] or commit != shared["commit"]):
        raise ValueError("Controller changed while preparing the public campaign")
    if previous is None:
        atomic_json(output / "manifest.json", manifest)
    finished = {}
    if previous and report_file.exists():
        finished = {row["game_id"]: row for row in json.loads(report_file.read_bytes())["games"] if row["verdict"] != "PENDING"}
    def run_game(game):
        case = output / game
        receipt = case / "grade/campaign-result.json"
        if shared:
            if receipt.is_file():
                return json.loads(receipt.read_bytes())
            # A process loss must not resend a potentially successful real command.
            try:
                with (case / "grade/campaign-dispatch").open("x") as marker:
                    marker.write(shared["commit"])
                    marker.flush()
                    os.fsync(marker.fileno())
            except FileExistsError:
                return {"game_id": game, "verified": False, "error": "previous_dispatch_has_no_completed_worker_receipt"}
        if timed:
            result = evaluate_native_case(case, game, runtime, cpu=cpu_assignment[game])
            result["compute_receipts"] = backend_receipts(case/"public")
            return v22_day.finish(case, result, manifest)
        result = evaluate_game(case, game, runtime, cpu=cpu_assignment[game])
        if shared:
            atomic_json(receipt, result)
        return result
    report = campaign_report(games, finished)
    atomic_json(report_file, report)
    queues = {cpu: deque(game for game in games if game not in finished and cpu_assignment[game] == cpu)
              for cpu in cpus}
    with ThreadPoolExecutor(max_workers=len(cpus)) as pool:
        tasks = {}

        def dispatch(cpu):
            if queues[cpu]:
                game = queues[cpu].popleft()
                tasks[pool.submit(run_game, game)] = (game, cpu)

        for cpu in cpus:
            dispatch(cpu)
        while tasks:
            completed, _ = wait(tasks, return_when=FIRST_COMPLETED)
            for task in completed:
                game, cpu = tasks.pop(task)
                try:
                    row = task.result()
                except Exception as error:
                    row = {"game_id": game, "error": str(error)}
                row["verdict"] = game_verdict(row)
                finished[game] = row
                report = campaign_report(games, finished)
                atomic_json(report_file, report)
                print(
                    f"{game} {row['verdict']} "
                    f"({report['wins']}/{len(games)} WIN, {report['finished']} finished)",
                    flush=True,
                )
                dispatch(cpu)
    end = learning_build_identity(ROOT, runtime, compute_paths=binaries)
    report["stable_build"] = end == build
    report["ending_build"] = end
    if timed:
        report["timed"] = v22_day.summary(report["games"])
        try:
            report["stable_build"] &= (
                commit == v22_day.clean() and worktree_digest(ROOT) == manifest["worktree_sha256"]
                and source_manifest(catalog, bundle/"environment_files", suite_games) == official
            )
        except (ValueError, OSError, subprocess.CalledProcessError) as error:
            report.update(stable_build=False, closing_error=str(error))
        complete = report["timed"]["complete"]
        if retest:
            complete = (all(row.get("timed", {}).get("complete") for row in report["games"])
                        and report["timed"]["overlap_ns"] > 0)
            report.update(scope="cold_failed_retest", retest_complete=complete)
            report["timed"]["complete"] = False  # never a substitute for the full Public25 batch
        if not complete:
            report.update(status="FAIL", reason="timed_observation_incomplete")
    if not report["stable_build"]:
        report["status"] = "FAIL"
        report["reason"] = "build_changed_during_campaign"
    atomic_json(report_file, report)
    return 0 if report["status"] == "PASS" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="first formal invocation may choose the shared campaign destination")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--agent", type=Path, help="source controller configuration for this full campaign")
    parser.add_argument("--workers", type=int, default=25)
    parser.add_argument("--failed-from", type=Path, help="closed failures from a prior one-day campaign")
    parser.add_argument("--failed-game", action="append", help="exact failed game version for an independent retest")
    parser.add_argument(
        "--precompile-online",
        action="store_true",
        help="prepare the Julia online control method before launching the games",
    )
    return campaign(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
