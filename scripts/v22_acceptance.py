"""V22 native acceptance. Each invocation creates a new, sealed evidence directory."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from multiprocessing import get_context
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from time import sleep, time_ns
import tomllib
import traceback

if __name__ == "__main__":
    _root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(_root/"python/src"), str(_root), str(_root/"scripts")]

from scripts.v21_capture_identity import (COMMON_AGENT, COMMON_PROFILE, ROOT, SUITE, action_category_identity,
                                          capture_identity, file_digest, runtime_template, verifier_identity)
from scripts.v21_collect import collect_one, plan, save
from scripts.v21_public25 import batch
from scripts.v22_window_archive import FORMAT as WINDOW_STORAGE
from scripts.v22_regression import Checks
from scripts import v22_reflection, v22_search_config
from scripts import v22_health_review, v22_review_timing
from scripts.v22_health_catalog import load_catalog
from scripts.v22_receipts import aggregate, batch_horizon, inspect
from tddesc_tools.public_run import implementation_identity
from tddesc_tools.run import runtime_paths
from tddesc_tools.suite import learning_source_digest
from tddesc_tools.toolchain import runtime_config
from tests.bench.v21_quotient_live import verify_bundle

PROFILE = ROOT/"config/v22_public25.toml"
PUBLIC = ("public50", "public300")
STAGES = ("regression", "replay", "intervention", "readers", "derived", "constructions", "refine", "methods", "transfer", *PUBLIC)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return tomllib.loads(path.read_text(encoding="utf-8"))


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def resources():
    memory = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    return dict(available=int(memory["MemAvailable"].split()[0])*1024,
                cores=len(os.sched_getaffinity(0)), load=list(os.getloadavg()))


def capacity(policy, measured, requested, stage):
    require(requested is None or type(requested) is int and requested > 0, "Invalid parallel job count")
    cpu = max(1, measured["cores"]//(4 if stage in (*PUBLIC, "transfer") else 2))
    per_job = policy["per_game_gib"] if stage in (*PUBLIC, "transfer") else 4
    memory = (measured["available"]//(1 << 30) - policy["reserve_gib"])//per_job
    require(memory >= 1, "Insufficient free memory for one native process tree")
    return min(requested or policy["jobs"], policy["jobs"], cpu, memory)


def validate(profile, source):
    require(profile == PROFILE and source == read(PROFILE), "Use the checked-in profile from this build")
    main = runtime_template(COMMON_PROFILE)
    require(source["schema_version"] == 22 and (profile.parent/source["suite"]).resolve() == SUITE
            and (profile.parent/source["solver"]).resolve() == main == COMMON_AGENT
            and (profile.parent/source["pins"]).resolve() == ROOT/"config/official-public25-sources.json"
            and (profile.parent/source["kernel"]).resolve() == ROOT/"gap/ActionCognition/bin/serve.g",
            "Unidentified production path")
    solver = read(main)
    execution = solver["execution"]
    search = solver["search"]
    require(source["search"] == search and search["context_radii"] == [1, 2, 4]
            and search["history_lengths"] == [0, 1, 2, 4] and search["max_action_coordinates"] >= 512
            and search["allow_full_frame_context"] is True and solver["planning"]["autonomous"] is True
            and solver["learning"]["background_search"] is True, "Reduced solver search")
    require(execution["max_public_commands"] == "unlimited" and "max_ordinary_actions" not in execution
            and execution["one_inflight_per_guid"] and execution["post_retry"] is False
            and execution["memory_enforcement"] == source["resources"]["mode"] == "native_process",
            "Wrong native dispatch contract")
    require([source["stages"][k] for k in (*PUBLIC, "diagnosis", "transfer")] == [50, 300, 5, 50], "Wrong observation horizon")
    protocol = (ROOT/"julia/TddESCat/src/AdjacentIntake.jl").read_text()
    require(re.search(r"(?m)^const COMMON_ACTION_VERSION="+str(source["solver_protocol"])+"$", protocol),
            "Driver protocol differs from the profile")
    require(git("show", "-s", "--format=%P", source["merge"]).split() == source["parents"]
            and git("merge-base", source["merge"], "HEAD") == source["merge"], "Unidentified integration ancestry")


class Context:
    def __init__(self, args, *, control=None):
        self.stage = args.stage
        self.profile = args.profile.resolve(strict=True)
        self.config = read(self.profile)
        validate(self.profile, self.config)
        self.search_mode = v22_search_config.select(self.config, self.stage, control)
        self.tests = {key: (self.profile.parent/path).resolve(strict=True)
                      for key, path in self.config["tests"].items()}
        self.runtime = runtime_paths(ROOT)
        require(Path(sys.executable).samefile(self.runtime["python"]["executable"]), "Use the shared native Python")
        self.settings = runtime_config(ROOT).with_name("action-category.toml")
        self.backend = read(self.settings)
        require(self.backend["versions"] == self.config["versions"], "Unpinned native packages")
        self.games, default = plan()
        home = self.settings.parent
        self.bundle = (args.bundle or default).resolve()
        if self.stage in (*PUBLIC, "transfer", "intervention", "readers", "derived", "refine"):
            verify_bundle(self.bundle, self.games)
        self.start = resources()
        self.jobs = capacity(self.config["resources"], self.start, args.jobs, self.stage)
        default_output = home/"v22"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")+"-"+self.stage)
        self.output = (args.output or default_output).resolve()
        require(not self.output.is_relative_to(ROOT) and not self.output.is_relative_to(self.bundle),
                "Keep new evidence outside the source and bundle")
        self.output.mkdir(parents=True, exist_ok=False)
        self.start["free_disk"] = shutil.disk_usage(self.output).free
        require(self.start["free_disk"] >= self.config["resources"]["minimum_disk_gib"] << 30, "Insufficient disk")
        print(self.output, flush=True)

    def identity(self, probe=False):
        verifier = verifier_identity()
        require(not verifier["dirty"], "Launch requires a clean checkout")
        source_sha256 = learning_source_digest(ROOT)
        commit, status = implementation_identity(ROOT, dict(source_sha256=source_sha256))
        require(status == "verified" and commit == verifier["commit"],
                "Unverified source at preflight: "+status)
        data = dict(stage=self.stage, verifier=verifier, source_sha256=source_sha256, source_tree=git("rev-parse", "HEAD^{tree}"),
                    machine=platform.node(), uid=os.getuid(), build_root=str(ROOT), profile=file_digest(self.profile),
                    config=self.config, runtime=file_digest(runtime_config(ROOT)),
                    backend=action_category_identity(probe=probe),
                    agent=file_digest(COMMON_AGENT), suite=file_digest(SUITE), games=self.games,
                    tools={k: self.runtime[k]["version"] for k in ("python","julia","rustc","cargo")})
        if self.stage in ("readers", "derived", "refine"):
            from tests.bench.check_public25 import source_manifest
            data["official"] = source_manifest(self.bundle/"offline_public_games_manifest.json",
                                               self.bundle/"environment_files", self.games)
        if self.stage == "constructions":
            from scripts.v22_cap_extensions import identify
            data["extensions"] = identify()
        if self.stage in (*PUBLIC, "transfer"):
            launch = capture_identity(self.bundle, self.games, profile=COMMON_PROFILE)
            require(data["backend"] == launch["native_action_category"], "CAP changed between checks")
            require(launch["launch_build"]["source_sha256"] == source_sha256 and commit == launch["commit"],
                    "Launch differs from verified implementation")
            launch.update(profile=data["profile"], budget=self.config["stages"][self.stage], window_storage=WINDOW_STORAGE,
                          budget_source=str(self.profile.relative_to(ROOT))+"#stages."+self.stage)
            launch["fibre_invention_version"] = 1
            launch["step_review_version"] = 1
            launch["search_config_version"] = 1
            launch["unified_search_version"] = 2
            launch["unified_search_build"] = source_sha256
            launch["unified_search_mode"] = self.search_mode
            launch["search_experiment_version"] = 1
            launch["search_experiment_mode"] = self.search_mode
            launch["phase_region_version"] = 1
            launch["phase_projection_version"] = 1
            launch["phase_availability_version"] = 1
            if self.stage in PUBLIC:
                launch["review_verification"] = v22_reflection.VERSION
                launch["step_health_version"] = v22_health_review.VERSION
                launch["effect_review_version"] = 1
                launch["category_progress_version"] = 1
                launch["read_health_version"] = 1
                launch["health_reference_version"] = 1
                launch["step_health_contract"] = load_catalog()["digest"]
            data["launch"] = launch
        return data


def collectors(jobs):
    # Each independent monitor walks every task's children, start time and
    # I/O counters. Do not serialize concurrent /proc scans on one GIL.
    return ProcessPoolExecutor(max_workers=jobs, mp_context=get_context("spawn"))


def admission_limit(policy, available, jobs):
    """Allow one tree to peak at the measured high-water mark before starting peers."""
    ordinary, peak = policy["per_game_gib"], policy["peak_tree_gib"]
    require(peak >= ordinary > 0 and jobs > 0, "Invalid native process memory estimates")
    room = (available >> 30) - policy["reserve_gib"]
    if room < ordinary:
        return 0
    # A machine too small for the observed peak can still run one ordinary
    # tree. This is an admission estimate, not a limit on any running tree.
    return min(jobs, max(1, (room - (peak - ordinary)) // ordinary))


def dispatch_public(pool, work, jobs, policy, journal, *, reviewer=None, collector=None):
    """Recheck RAM before refilling the pool. A slow audit keeps its worker and its original budget."""
    require(reviewer is None or collector is None, "Ambiguous public worker")
    worker = reviewer or collector or run_game
    results, pending = [None] * len(work), {}
    index, previous = 0, None
    log = dict(version=1, jobs=jobs, policy=policy, decisions=[], completed=[])
    while index < len(work) or pending:
        if index < len(work) and len(pending) < jobs:
            available = resources()["available"]
            limit = admission_limit(policy, available, jobs)
            count = min(len(work)-index, max(0, limit-len(pending)))
            state = limit, len(pending), index
            if state != previous:
                log["decisions"].append(dict(time_ns=time_ns(), available=available, limit=limit,
                                             active=len(pending), start=[w[0] for w in work[index:index+count]]))
                if journal is not None:
                    save(journal, log)
                previous = state
            for i in range(index, index+count):
                pending[pool.submit(worker, work[i])] = i
            index += count
        if not pending:
            # No worker can signal memory returning from another batch.
            sleep(30)
            continue
        timeout = 30 if index < len(work) and len(pending) < jobs else None
        done, _ = wait(pending, timeout=timeout, return_when=FIRST_COMPLETED)
        for future in done:
            i = pending.pop(future)
            row = future.result()
            require(row["game"] == work[i][0], "Misrouted collection result")
            results[i] = row
            log["completed"].append(row["game"])
            if reviewer is not None:
                log.setdefault("review_costs", {})[row["game"]] = row["cost"]
        if done and journal is not None:
            save(journal, log)
    return results


def run_game(work):
    from scripts.v22_collection_io import referenced, save_health, save_large

    game, directory, report, bundle, seal, protocol = work
    row = collect_one(game, directory, report, bundle, seal=seal, agent=COMMON_AGENT)
    reference = None
    if row.get("public"):
        try:
            from scripts.v22_unified_search import verify_launch
            verify_launch(Path(row["public"]), seal)
            health = v22_health_review.Review(Path(row["public"]), read(PROFILE)["stages"]["diagnosis"])
            times = v22_review_timing.ReviewTimes()
            from scripts.v22_meta_session import Session, configured
            settings = runtime_config(ROOT).with_name("action-category.toml")
            methods = report/game/"method-audit.jsonl"
            with configured(settings) as gate, methods.open("xb") as journal:
                observer = Session.observer(gate, journal, live=False)
                detail = inspect(Path(row["public"]), report/game/"receipts", require_projections=True,
                                 require_native=True, health_review=health, review_times=times,
                                 strict_regions=True, strict_projection=True, strict_availability=True,
                                 meta_session=observer)
                audit = observer.report()
                require(audit["counts"].get("commands", 0) == detail["actions"], "method action count")
                row["method_audit"] = dict(audit, native=gate.report())
            require(file_digest(methods) == audit["transcript"], "changed method audit")
            require(detail["game"] == game and detail["protocol"] == protocol, "Wrong receipt attribution")
            if seal.get("category_progress_version") and row["status"] == "audited":
                measured = row["category_measurements"]
                require(measured["actions"] == detail["actions"]
                        and measured["events"] == detail["actions"] + detail["resets"],
                        "Category progress did not cover this attempt")
            row["receipts"] = detail
            row["health"] = health.finish(detail)
            reference = save_health(report/game/"health.json", row, seal, compact=True)
        except Exception:
            row["receipt_error"] = traceback.format_exc()
            print(game, "receipt_error", row["receipt_error"], flush=True)
    if row.get("status") == "audited" and "receipts" in row:
        try:
            row["reflection"] = v22_reflection.review(Path(row["public"]), report/game, seal,
                                                       row["receipts"], report/game/"reflection.json", health=row.get("health"))
            feedback = json.loads((report/game/"reflection.json").read_bytes()).get("feedback_effects")
            latency = v22_review_timing.measure(Path(row["public"]), row["health"]["evidence"],
                                                row["health"]["chain"], times.markers, feedback=feedback)
            save(report/game/"review-latency.json", latency)
            row["review_latency"] = file_digest(report/game/"review-latency.json")
        except Exception:
            row["reflection_error"] = traceback.format_exc()
            print(game, "reflection_error", row["reflection_error"], flush=True)
    if referenced(seal):
        row.pop("health", None)
        if reference is not None:
            row["health_reference"] = reference
    save_large(report/game/"status.json", row)
    return row


def summarize_laws(report, audited):
    from scripts.v22_object_history import law_stability
    shared = law_stability((r["game"], json.loads((report/r["game"]/"receipts"/"law_history.json").read_bytes()))
                           for r in audited)
    save(report/"stability.json", shared)
    return dict(shared_laws=shared["shared"], shared_observations=shared["opportunities"])


def launch_schedule(work, history):
    """只用独立启动器的起止时间排队。求解器接收原始任务，不接收旧时长或历史目录。"""
    games = [task[0] for task in work]
    require(len(games) == len(set(games)) and games, "Missing or repeated dispatch task")
    if history is None:
        return work, None
    elapsed = {}
    for game in games:
        path = history/game/"diagnostic.command.json"
        meta = json.loads(path.read_bytes())
        start, end = meta["start_ns"], meta["end_ns"]
        require(type(start) is type(end) is int and 0 < start < end, "Invalid prior dispatch interval")
        elapsed[game] = end - start
    ordered = sorted(work, key=lambda task: -elapsed[task[0]])
    return ordered, dict(policy="longest_processing_time_first", source=str(history.resolve()),
                         elapsed_ns=elapsed, order=[task[0] for task in ordered])


def collection_order(games, responses):
    by_game = {row["game"]: row for row in responses}
    require(len(responses) == len(by_game) == len(games) and set(by_game) == set(games),
            "Missing, foreign or repeated dispatch result")
    return [by_game[game] for game in games]


def open_collection(context, seal):
    directory = context.output/"captures"
    report = context.output/"checks"
    directory.mkdir()
    report.mkdir()
    save(report/"manifest.json", dict(seal, workers=context.jobs))
    save(directory/"collection-start.json", seal)

    return [(game, directory, report, context.bundle, seal, context.config["solver_protocol"])
            for game in context.games]


def public(context, seal, dispatch_history=None):
    work = open_collection(context, seal)
    report = context.output/"checks"
    ordered, schedule = launch_schedule(work, dispatch_history)
    if schedule is not None:
        save(report/"schedule.json", schedule)
    with collectors(context.jobs) as pool:
        completed = dispatch_public(pool, ordered, context.jobs, context.config["resources"], report/"dispatch.json")
    return finish_collection(context, seal, completed)


def finish_collection(context, seal, completed):
    from scripts.v22_collection_io import CollectionPublication, publish_rows, read_health, referenced

    directory, report = context.output/"captures", context.output/"checks"
    rows = collection_order(context.games, completed)
    publish_rows(context.output, rows)
    closing = context.identity()["launch"]
    publish_rows(context.output, rows, ending=closing)
    require(seal == closing, "Production build changed during collection")
    publication = CollectionPublication(context.output, seal, rows)
    passed = batch(directory, report/"batch", jobs=context.jobs, publication=publication)
    planned = len(rows)*seal["budget"]
    original = publication.read_batch()
    audited = [r["receipts"] for r in rows if "receipts" in r]
    totals = aggregate(audited) if audited else None
    if totals is not None:
        totals.update(summarize_laws(report, audited))
    save(report/"receipts.json", dict(planned=planned, verified=totals,
                                     unverified=[r["game"] for r in rows if "receipts" not in r]))
    reviewed = [r["reflection"] for r in rows if "reflection" in r]
    overview = v22_reflection.aggregate(reviewed)
    save(report/"reflection.json", dict(summary=overview, missing=[r["game"] for r in rows if "reflection" not in r],
                                        games={r["game"]: r["reflection"] for r in rows if "reflection" in r}))
    if not passed or len(audited) != len(rows) or len(reviewed) != len(rows):
        raise ValueError("Not all selected attempts passed the original and independent checks")
    field = "health_reference" if referenced(seal) else "health"
    require(all(field in row and "review_latency" in row for row in rows), "Missing per-step health verification")
    from scripts.v22_evidence_effects import verify_collection
    closing_evidence = verify_collection(context.output, rows, launch=seal, jobs=context.jobs,
                                         journal=report/"attempt-review.json")
    save(report/"collection-evidence.json", closing_evidence)
    require(closing_evidence["status"] == "verified", "Missing or incomplete official attempts")
    readings = ([dict(r, health=read_health(context.output, r, seal)) for r in rows]
                if referenced(seal) else rows)
    save(report/"review-latency.json", v22_review_timing.batch(report, readings))
    health = v22_health_review.batch_health(readings, formal=True)
    del readings
    save(report/"health.json", health)
    require(not overview["statuses"].get("violated") and not overview["counts"]["missing_windows"]
            and not overview["counts"]["terminal_pending"], "Unresolved review violations or missing checks")
    require(totals["actions"] == original["actions"] == overview["counts"]["actions"]
            and totals["peak_levels"] == original["peak_levels"],
            "The two audits disagree on recorded results")
    lengths = batch_horizon(context.games, seal["budget"], {
        game: dict(selected=r["actions"], earlier=r["diagnostic"]["earlier_charges"], win=r["win"])
        for game, r in original["games"].items()})
    require(not lengths["incomplete"] and lengths["charged"] == original["charged_actions"]
            and lengths["selected"] == totals["actions"], "Inconsistent per-game horizons")
    extra = {}
    if context.jobs > 1:
        extra["closed_reviews"] = dict(native=file_digest(report/"batch/native-review.json"),
                                       attempts=file_digest(report/"attempt-review.json"))
    return dict(summary="checks/batch/summary.json", games=len(rows), planned_actions=planned,
                actual=original["charged_actions"], selected=totals["actions"], wins=original["wins"],
                full_horizon=lengths["full_horizon"], lengths=lengths, opportunities=totals["plans"],
                comparison="checks/receipts.json", reflection=overview, window_archives=original["window_archives"],
                review_latency=file_digest(report/"review-latency.json"),
                collection_evidence=file_digest(report/"collection-evidence.json"),
                step_health=file_digest(report/"health.json"), **extra)


def run(args):
    context = Context(args)
    output = context.output
    receipt = dict(schema=22, stage=args.stage, started_ns=time_ns(), workers=context.jobs, start=context.start)
    save(output/"status.json", receipt)
    try:
        identity = context.identity(probe=True)
        save(output/"manifest.json", identity)
        if args.stage in PUBLIC:
            result = public(context, identity["launch"], getattr(args, "dispatch_history", None))
            if getattr(args, "dispatch_history", None) is not None:
                result["schedule"] = file_digest(output/"checks"/"schedule.json")
        elif args.stage in ("readers", "derived"):
            from scripts.v22_fresh_readers import execute
            result = execute(context)
        elif args.stage == "methods":
            from scripts.v22_method_trials import execute
            result = execute(context)
        elif args.stage == "refine":
            from scripts.v22_scope_trials import execute
            result = execute(context, args.source)
        elif args.stage == "constructions":
            from tests.bench.v22_constructions import run as constructions
            result = constructions(context, args.source)
        elif args.stage == "transfer":
            from scripts.v22_transfer import execute
            result = execute(context, args.source)
        elif args.stage == "intervention":
            from scripts.v22_forks import intervention
            result = intervention(context, args.source)
        else:
            result = getattr(Checks(context), args.stage)()
        require(identity == context.identity(), "Build or verifier changed during execution")
        receipt.update(complete=True, summary=result, manifest=file_digest(output/"manifest.json"))
    except BaseException:
        receipt.update(complete=False, error=traceback.format_exc())
        raise
    finally:
        receipt.update(ended_ns=time_ns(), end=resources())
        receipt["end"].update(free_disk=shutil.disk_usage(output).free)
        save(output/"status.json", receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, default=PROFILE)
    parser.add_argument("--stage", required=True, choices=STAGES)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--jobs", type=int)
    parser.add_argument("--source", type=Path, help="Sealed upstream evidence directory for the selected stage")
    parser.add_argument("--dispatch-history", type=Path, help="Previous checks directory, launcher timings only")
    args = parser.parse_args()
    if args.dispatch_history is not None and args.stage not in PUBLIC:
        parser.error("--dispatch-history only applies to public50 and public300")
    if args.source is not None and args.stage not in ("intervention", "constructions", "refine", "transfer"):
        parser.error("This stage takes no upstream evidence")
    if args.source is None and args.stage in ("constructions", "refine"):
        parser.error("Use --source with a sealed derived batch")
    run(args)
