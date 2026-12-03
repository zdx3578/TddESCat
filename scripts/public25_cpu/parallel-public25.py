#!/usr/bin/env python3
"""Operator launcher. All game actions, transport recovery and verification use the pinned checkout."""

import argparse
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import time
import tomllib
from uuid import uuid4

HERE = Path(__file__).resolve()
REPOSITORY = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
import native_dispatch
PAIR = ("lf52-271a04aa", "wa30-ee6fef47")
GIB = 1024**3
FLAGS = ("candidate", "baseline")
GUARDS = {
    "memory_gib": 8,
    "disk_gib": 16,
    "cold_slots": 27,
    "case_cpu_count": 27,
    "slow_start_seconds": 60,
    "poll_seconds": 3,
    "startup_grace_seconds": 240,
}


def need(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
    os.replace(tmp, path)


def file_sha(path):
    return sha256(path.read_bytes()).hexdigest()


def native_checkout(revision):
    need(re.fullmatch(r"[0-9a-f]{40}", revision), "Expected a full native checkout revision")
    worktrees = subprocess.check_output(["git", "-C", REPOSITORY, "worktree", "list", "--porcelain"], text=True)
    for entry in worktrees.strip().split("\n\n"):
        fields = dict(line.split(" ", 1) for line in entry.splitlines() if " " in line)
        if fields.get("HEAD") != revision:
            continue
        tree = Path(fields["worktree"]).resolve(strict=True)
        # Reject old checkouts before importing their launchers or invoking a configured interpreter.
        policy = tree / "python/src/tddesc_tools/isolation.py"
        if (policy.is_file() and "def native_access_evidence(" in policy.read_text()
                and (tree / "python/src/tddesc_tools/native_child.py").is_file()
                and (tree / "config/official-public25-sources.json").is_file()):
            return tree
    raise ValueError(f"No native-capable checked-out worktree for {revision}")


def api_for(tree):
    sys.path[:0] = [str(tree), str(tree / "python/src")]
    os.chdir(tree)
    from scripts import evaluate_public25 as api
    import tddesc_tools.run as run
    import tddesc_tools.stitch as stitch

    from scripts import evaluate_public24 as evaluator
    from tests.bench import check_real_public as bench

    need(
        api.evaluate_game.__globals__["evaluate_native_case"] is evaluator.evaluate_native_case
        and callable(bench.native_access_evidence)
        and evaluator.evaluate_one.__globals__["offline_capture"]
        is bench.offline_capture
        and bench.offline_capture.__globals__["environment_server"]
        is bench.environment_server,
        "Frozen public evaluator chain differs",
    )
    for mod in (api, run, stitch, evaluator, bench):
        need(
            Path(mod.__file__).resolve().is_relative_to(tree),
            "Imported module outside checkout",
        )
    need(api.ROOT.resolve() == tree, "Evaluation root differs")
    for name in ("prepare_cases", "evaluate_game", "game_verdict", "campaign_report"):
        need(callable(getattr(api, name)), name)
    return api


def checked(arm, rev, bundle):
    need(arm in FLAGS and re.fullmatch(r"[0-9a-f]{40}", rev), "Expected exact commit")
    tree = native_checkout(rev)

    def git(*args):
        return subprocess.check_output(["git", "-C", tree, *args], text=True).strip()

    need(
        git("rev-parse", "HEAD") == rev and not git("status", "--porcelain"),
        "Checkout differs or is dirty",
    )
    api = api_for(tree)
    template = tree / "config/v14_public25.toml"
    data = tomllib.loads(template.read_text())
    need(
        data["execution"]["max_public_commands"] == "unlimited"
        and data["execution"]["memory_enforcement"] == "native_process",
        "Wrong profile",
    )
    suite = api.read_task(tree / "config/acceptance/arc_public25.toml")
    games = list(suite["game_ids"]) if arm == "candidate" else list(PAIR)
    catalog = read(bundle / "offline_public_games_manifest.json")
    need(
        len(set(suite["game_ids"])) == len(suite["game_ids"]) == 25
        and sorted(g.split("-")[0] for g in suite["game_ids"])
        == sorted(catalog["available_games"])
        and all(g in suite["game_ids"] for g in games),
        "Invalid game list",
    )
    for g in suite["game_ids"]:
        prefix, version = g.split("-")
        need(
            (
                bundle / "environment_files" / prefix / version / "metadata.json"
            ).is_file(),
            f"Missing {g}",
        )
    model = (template.parent / data["learning"]["engine"]).resolve()
    policy = (template.parent / data["learning"]["policy_file"]).resolve()
    factor = (template.parent / data["compute"]["factor_kernel"]).resolve()
    official = api.source_manifest(bundle / "offline_public_games_manifest.json", bundle / "environment_files", suite["game_ids"])
    pin = dict(
        execution_mode="native_host", arm=arm,
        commit=rev,
        root=str(tree),
        game_ids=games,
        command_budget="unlimited",
        precompile_online=True,
        bundle=str(bundle),
        catalog_sha256=official["catalog_sha256"],
        bundle_tree_sha256=sha256(json.dumps(official["games"], sort_keys=True).encode()).hexdigest(),
        profile_sha256=file_sha(template),
        suite_sha256=file_sha(tree / "config/acceptance/arc_public25.toml"),
        policy_sha256=file_sha(policy),
        engine_sha256=file_sha(model),
        factor_kernel_sha256=file_sha(factor),
    )
    return tree, api, template, suite, pin


def child_command(arm, rev, bundle, output, mode, game=None):
    tree = native_checkout(rev)
    # Keep the archived checkout's imports independent of the host admission check.
    host = runpy.run_path(str(HERE.parents[2] / "python/src/tddesc_tools/toolchain.py"))
    host["check_launcher"]()
    cmd = [
        str(host["configured_host_python"](tree, "python")),
        "-u",
        str(HERE),
        mode,
        arm,
        rev,
        str(bundle),
        str(output),
    ]
    return cmd + ([game] if game else [])


def launch_slots(campaign):
    locks = campaign / "sdk-slots"
    locks.mkdir(exist_ok=True)
    for index in range(GUARDS["cold_slots"]):
        (locks / f"slot-{index}").touch(exist_ok=True)
    if not (locks / "policy.json").exists():
        write(locks / "policy.json", {"capacity": GUARDS["cold_slots"]})


def cpu_assignment(pins, cpus):
    games = [(arm, game) for arm in FLAGS for game in pins[arm]["game_ids"]]
    # Leave the lowest available IDs to the OS and driver. Order is the suite's
    # fixed list, identical for all games. Each baseline also has its own core.
    need(
        len(games) == GUARDS["case_cpu_count"],
        "Expected all 25 candidate and 2 baseline cases",
    )
    cpus = sorted(cpus)
    need(
        len(cpus) >= len(games),
        f"{len(games)} dedicated game CPUs required, saw {len(cpus)}",
    )
    return {
        f"{arm}/{game}": cpu
        for (arm, game), cpu in zip(games, cpus[-len(games) :], strict=True)
    }


def process_masks(root):
    # Inspect already-running descendants and never delay or pause the SDK.
    rows = []
    todo = [root]
    while todo:
        pid = todo.pop()
        task = Path(f"/proc/{pid}")
        try:
            children = (task / "task" / str(pid) / "children").read_text().split()
            rows.append(
                dict(
                    pid=pid,
                    comm=(task / "comm").read_text().strip(),
                    cpus=sorted(os.sched_getaffinity(pid)),
                )
            )
            todo.extend(map(int, children))
        except (ProcessLookupError, FileNotFoundError, PermissionError):
            continue
    return rows


def native_game(tree, case, campaign):
    from contextlib import ExitStack

    api_for(tree)
    import scripts.evaluate_public24 as evaluator
    import tests.bench.check_real_public as bench

    allowed = sorted(os.sched_getaffinity(0))
    need(len(allowed) == 1, "Evaluator must have its dedicated CPU")
    cpu = allowed[0]
    owned_case = case.parent if case.name == "transport-retry" else case
    intent = read(owned_case / "grade/native-intent.json")
    need(os.environ.get("TDDESC_PUBLIC25_LAUNCH_ID") == intent["launch_id"] and intent["assigned_cpu"] == cpu,
         "Evaluator has no matching native dispatch")
    need(tomllib.loads((case / "agent.toml").read_text())["execution"]["memory_enforcement"] == "native_process",
         "The paired native campaign requires direct process supervision")
    original = bench.environment_server

    @contextmanager
    def admitted(*args, **kwargs):
        name = Path(args[4]).name
        record = case / "grade" / f"sdk-admission-{name}.json"
        waiting = time.time()
        write(record, {"state": "WAITING", "since": waiting})
        locks = campaign / "sdk-slots"
        initial = name == "server" and case.name != "transport-retry"
        slot = None
        while not initial and slot is None:
            capacity = read(locks / "policy.json")["capacity"]
            for n in range(capacity):
                candidate = (locks / f"slot-{n}").open("rb")
                try:
                    fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    candidate.close()
                    continue
                slot = candidate
                break
            if slot is None:
                time.sleep(1)
        started = time.time()
        metadata = {
            "slot": "dedicated_initial" if initial else slot.name,
            "assigned_cpu": cpu,
            "first_sdk_for_case": initial,
            "admitted": started,
            "wait_seconds": started - waiting,
            "timeout": kwargs.get("startup_timeout"),
        }
        # ExitStack owns the live SDK beyond admission. Its teardown and exceptions
        # are the original context manager's, including shutdown on solver failure.
        with ExitStack() as stack:
            try:
                write(record, dict(metadata, state="STARTING"))
                endpoint = stack.enter_context(original(*args, **kwargs))
                write(
                    record,
                    dict(
                        metadata,
                        state="READY",
                        startup_seconds=time.time() - started,
                        ready_at=time.time(),
                        live_cpu_masks=process_masks(endpoint[1]),
                    ),
                )
            except Exception as exc:
                write(
                    record,
                    dict(
                        metadata,
                        state="FAILED",
                        startup_seconds=time.time() - started,
                        error=str(exc),
                    ),
                )
                raise
            finally:
                if slot is not None:
                    slot.close()
            yield endpoint

    bench.environment_server = admitted
    try:
        return int(not evaluator.evaluate_one(case).get("verified", False))
    finally:
        bench.environment_server = original


def with_admission(api, tree, campaign, case, game, runtime):
    # Keep the production evaluator and attach admission only to its coordinator process.
    import scripts.evaluate_public24 as evaluator

    original = api.evaluate_native_case

    def admitted(directory, identifier, configured, *, cpu=None):
        need(directory in (case, case / "transport-retry"), "Unexpected native evaluator path")
        command = [configured["python"]["executable"], "-u", str(HERE), "_native_case",
                   str(tree), str(directory), str(campaign)]
        return evaluator.native_case_process(directory, identifier, command, cpu=cpu)

    api.evaluate_native_case = admitted
    try:
        return api.evaluate_game(case, game, runtime)
    finally:
        api.evaluate_native_case = original


def retained_baseline(source, stage, pin, identity, runtime):
    # Only immutable qualification/configuration records are read. Fresh
    # per-game settings were just generated independently by prepare_cases.
    source = Path(source).resolve(strict=True)
    need(
        source.name == "manifest.json" and source.parent.name == "baseline",
        "Expected baseline manifest",
    )
    old_plan = read(source.parents[1] / "plan.json")
    current_runner = file_sha(HERE)
    snapshot = source.parents[1] / "runner" / current_runner / HERE.name
    old = read(source)
    need(
        pin["arm"] == "baseline" and old_plan["arms"]["baseline"] == pin,
        "Baseline pin differs",
    )
    need(
        old_plan["runner_sha256"]
        == old["runner_sha256"]
        == file_sha(snapshot)
        == current_runner
        and Path(old_plan["runner_path"]).resolve(strict=True) == snapshot,
        "Qualification runner differs",
    )
    helper_sha = file_sha(Path(native_dispatch.__file__))
    need(old_plan.get("native_dispatch_sha256") == old.get("native_dispatch_sha256") ==
         file_sha(snapshot.with_name("native_dispatch.py")) == helper_sha, "Qualification supervisor differs")
    for key, value in {**pin, **identity}.items():
        need(old.get(key) == value, "Baseline qualification differs: " + key)
    for game in pin["game_ids"]:
        for filename in ("agent.toml", "task.toml"):
            need(
                (stage / game / filename).read_bytes()
                == (source.parent / game / filename).read_bytes(),
                "Per-game settings differ",
            )
    tree = Path(pin["root"])
    cap = old["compute"]
    required = {"circuit_python", "factor_kernel", "policy_synthesis", "solver_python"}
    need(
        set(cap["capabilities"]) == required
        and all(row.get("operations") for row in cap["capabilities"].values())
        and cap["factor_kernel_sha256"] == pin["factor_kernel_sha256"]
        and cap["compute_lock_sha256"] == file_sha(tree / "python/compute/uv.lock"),
        "Compute qualification differs",
    )
    online = old["online_runtime"]
    need(
        online["enabled"] is True
        and online["compiled"] is True
        and online["julia_version"] == runtime["julia"]["version"],
        "Online runtime differs",
    )
    saved_at = source.stat().st_mtime_ns
    config = tomllib.loads((stage / pin["game_ids"][0] / "agent.toml").read_text())
    toolchain = runpy.run_path(str(tree / "python/src/tddesc_tools/toolchain.py"))
    resolver = toolchain.get("runtime_config")
    configured = tree / "config/runtime.local.toml" if resolver is None else resolver(tree)
    files = [
        configured,
        tree / "julia/TddESCat/LocalPreferences.toml",
        Path(runtime["julia"]["executable"]),
        Path(runtime["python"]["executable"]),
        *(Path(config["compute"][key]) for key in ("solver_python", "circuit_python")),
    ]
    need(
        all(
            file.resolve(strict=True).stat().st_mtime_ns < saved_at
            and file.lstat().st_mtime_ns < saved_at
            for file in files
        ),
        "Runtime changed since original qualification",
    )
    return (
        online,
        cap,
        dict(
            mode="retained_baseline_qualification",
            source_manifest=str(source),
            source_manifest_sha256=file_sha(source),
            source_manifest_mtime_ns=saved_at,
            source_plan_sha256=file_sha(source.parents[1] / "plan.json"),
            source_runner_sha256=current_runner,
            source_commit=old["commit"],
        ),
    )


def arm_command(mode, arm, rev, bundle_name, output_name, game=None):
    bundle = Path(bundle_name).resolve(strict=True)
    output = Path(output_name).resolve()
    tree, api, template, suite, pin = checked(arm, rev, bundle)
    if mode == "_dry":
        print(json.dumps(pin, sort_keys=True))
        return
    runtime = api.runtime_paths(tree)
    path = output / arm
    if mode == "_prepare":
        lock = (output / f".prepare-{arm}.lock").open("a")
        fcntl.flock(lock, fcntl.LOCK_EX)
        if (path / "manifest.json").exists():
            old = read(path / "manifest.json")
            need(
                all(old[k] == v for k, v in pin.items()),
                "Prepared campaign pin differs",
            )
            return
        # A partial preparation can be repeated before dispatch. prepare_cases uses
        # exclusive case directories, so stage the entire arm and then rename it.
        stage = output / f".preparing-{arm}-{uuid4().hex}"
        stage.mkdir(mode=0o755)
        # The precompile artifacts are installed by the operator. The preference
        # is atomically switched last so an active stock preflight is undisturbed.
        local_prefs = tree / "julia/TddESCat/LocalPreferences.toml"
        print(f"{arm}: waiting for native online-method cache installation", flush=True)
        while not (
            local_prefs.is_file()
            and tomllib.loads(local_prefs.read_text())
            .get("TddESCat", {})
            .get("precompile_online")
            is True
        ):
            time.sleep(GUARDS["poll_seconds"])
        engine, policy = api.prepare_cases(
            stage, tuple(pin["game_ids"]), template, suite, bundle
        )
        identity = dict(
            worktree_sha256=api.worktree_digest(tree),
            solver_source_sha256=api.worktree_digest(tree, sources_only=True),
            engine=api.build_identity(tree, engine),
        )
        qualification = {"mode": "native"}
        source = (
            read(output / "plan.json").get("baseline_qualification")
            if arm == "baseline"
            else None
        )
        retained = None
        if source:
            try:
                retained = retained_baseline(source, stage, pin, identity, runtime)
            except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
                qualification.update(fallback_source=source, fallback_reason=str(exc))
                print(f"{arm}: using native qualification ({exc})", flush=True)
        if retained:
            online, cap, qualification = retained
        else:
            online = api.prepare_online_runtime(runtime)
            need(
                online.get("enabled") is True and online.get("compiled") is True,
                "Native online precompile failed",
            )
            cap = api.verify_compute_profile(template, runtime)
        manifest = dict(
            pin,
            **identity,
            schema_version=1,
            qualified_at=time.time(),
            qualification=qualification,
            compute=cap,
            online_runtime=online,
            workers=len(pin["game_ids"]),
            runner_guards=GUARDS,
            runner_sha256=file_sha(HERE),
            native_dispatch_sha256=file_sha(Path(native_dispatch.__file__)),
        )
        api.atomic_json(stage / "manifest.json", manifest)
        api.atomic_json(
            stage / "public25.json", api.campaign_report(pin["game_ids"], {})
        )
        stage.rename(path)
        return
    manifest = read(path / "manifest.json")
    need(
        all(manifest[k] == v for k, v in pin.items())
        and manifest["runner_sha256"] == file_sha(HERE)
        and manifest["native_dispatch_sha256"] == file_sha(Path(native_dispatch.__file__)),
        "Worker pin differs",
    )
    need(game in pin["game_ids"], "Game outside arm scope")
    case = path / game
    expected_cpu = read(output / "plan.json")["cpu_assignment"][f"{arm}/{game}"]
    allowed = sorted(os.sched_getaffinity(0))
    need(allowed == [expected_cpu], f"Wrong case CPU for {arm}/{game}: {allowed}")
    intent = read(case / "grade/native-intent.json")
    need(intent["launch_id"] == os.environ.get("TDDESC_PUBLIC25_LAUNCH_ID") and intent["assigned_cpu"] == expected_cpu,
         "A game must have a reserved native dispatch")
    need(native_dispatch.publish(case / "grade/runner-started.json", dict(
        commit=rev, pid=os.getpid(), process=native_dispatch.sample(os.getpid()), started=time.time(),
        launch_id=intent["launch_id"], assigned_cpu=expected_cpu, cpus_allowed=allowed, runner_sha256=file_sha(HERE)
    )), "This dispatch already started a game")
    try:
        row = with_admission(api, tree, output, case, game, runtime)
        need(row["game_id"] == game, "Result ID differs")
    except Exception as exc:
        row = dict(
            game_id=game,
            verified=False,
            worker_exit=1,
            error=f"{type(exc).__name__}: {exc}",
        )
    row["launch_id"] = intent["launch_id"]
    row["verdict"] = api.game_verdict(row)
    api.atomic_json(case / "grade/runner-result.json", row)
    print(json.dumps(dict(game=game, verdict=row["verdict"])), flush=True)
    return 0 if row.get("verified") is True else 1


def room(output):
    mem = {
        k: int(v.split()[0]) * 1024
        for k, v in (
            r.split(":", 1) for r in Path("/proc/meminfo").read_text().splitlines()
        )
    }
    return dict(
        memory_available_gib=round(mem["MemAvailable"] / GIB, 2),
        disk_available_gib=round(shutil.disk_usage(output).free / GIB, 2),
        vcpus=len(os.sched_getaffinity(0)),
        load1=os.getloadavg()[0],
    )


def observed_start(case, info):
    attempt = case / "transport-retry" if (case / "transport-retry").is_dir() else case
    public = attempt / "public"
    stage = "retry" if attempt != case else "original"
    if info.get("attempt") != stage:
        info.update(attempt=stage, latest_sequence=0)
    if not info.get("first_reset", {}).get(stage):
        # The public interface opens a scorecard, then dispatches RESET. Its
        # immutable event mtime records when the confirmed initial frame landed.
        cmd = public / "commands/c000000002.json"
        if cmd.exists():
            reset = read(cmd)
            if reset["kind"] == "reset" and reset["completion"] == "confirmed":
                event = public / "events" / (reset["event_id"] + ".json")
                response = public / "blobs" / reset["response_blob"]
                payload = response.read_bytes()
                need(
                    sha256(payload).hexdigest() == reset["response_blob"],
                    "RESET digest differs",
                )
                from scripts.evaluate_public24 import frame_identity

                observation = json.loads(payload)
                info.setdefault("first_reset", {})[stage] = {
                    "confirmed_event_mtime_ns": event.stat().st_mtime_ns,
                    "recorded_at": time.time(),
                    "event": reset["event_id"],
                    "response_blob": reset["response_blob"],
                    "frame_sha256": frame_identity(observation),
                    "legal_actions": sorted(observation["available_actions"]),
                    "state": observation["state"],
                    "game_id": observation["game_id"],
                    "win_levels": observation["win_levels"],
                    "full_reset": observation.get("full_reset"),
                    "levels_completed": observation["levels_completed"],
                }
    # Sequence filenames are contiguous. Probe only the incremental range.
    cmd_dir = public / "commands"
    seq = info["latest_sequence"]

    def filename(n):
        return cmd_dir / f"c{n:09}.json"

    if filename(seq + 1).is_file():
        low = seq + 1
        high = low + 1
        while filename(high).is_file():
            high = low + 2 * (high - low)
        while high - low > 1:
            mid = (low + high) // 2
            if filename(mid).is_file():
                low = mid
            else:
                high = mid
        seq = info["latest_sequence"] = low
    latest = read(filename(seq)) if seq and filename(seq).is_file() else {}
    disposition = latest.get("completion")
    info["public_command"] = {
        "sequence": seq,
        "completion": disposition,
        "kind": latest.get("kind"),
        "transaction_unresolved": disposition
        in ("prepared", "sent", "outcome_unknown"),
        "inflight": True
        if disposition == "sent"
        else None
        if disposition in ("prepared", "outcome_unknown")
        else False,
    }
    for name in ("server-start-retry", "server"):
        p = attempt / "grade" / f"sdk-admission-{name}.json"
        if p.is_file():
            admission = read(p)
            info["sdk"] = admission
            if admission["state"] == "READY":
                return True
            if admission["state"] in ("WAITING", "STARTING"):
                return False
    return (
        (public / "native-access.json").is_file()
        or disposition == "confirmed"
        or any(
            (attempt / "private" / n / "ready.json").exists()
            for n in ("server", "server-start-retry")
        )
    )


def start_preparations(args, plan):
    jobs = {}
    for arm, pin in plan["arms"].items():
        log_name = args.output / f"prepare-{arm}.log"
        command = child_command(
            arm, pin["commit"], args.bundle, args.output, "_prepare"
        )
        job = jobs[arm] = {
            "state": "PREPARING",
            "started": time.time(),
            "log": str(log_name),
        }
        try:
            with log_name.open("ab") as log:
                job["process"] = subprocess.Popen(
                    command, stdout=log, stderr=subprocess.STDOUT
                )
        except OSError as exc:
            job.update(state="FAILED", failed_at=time.time(), diagnostic=str(exc))
    return jobs


def preparation_states(output, plan, jobs):
    for arm, job in jobs.items():
        proc = job.get("process")
        code = proc.poll() if proc is not None else None
        if job["state"] != "PREPARING":
            continue
        path = output / arm / "manifest.json"
        if path.is_file():
            try:
                manifest = read(path)
                pin = plan["arms"][arm]
                need(
                    all(manifest.get(k) == v for k, v in pin.items())
                    and manifest.get("runner_sha256") == plan["runner_sha256"]
                    and manifest.get("native_dispatch_sha256") == plan["native_dispatch_sha256"]
                    and manifest["online_runtime"].get("enabled") is True
                    and manifest["online_runtime"].get("compiled") is True
                    and bool(manifest["compute"]["capabilities"]),
                    f"Qualification mismatch for {arm}",
                )
                job.update(state="QUALIFIED", qualified_at=manifest["qualified_at"])
            except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
                job.update(state="FAILED", failed_at=time.time(), diagnostic=str(exc))
        elif code is not None:
            job.update(state="FAILED", failed_at=time.time(), exit_code=code)
    return {
        a: {k: v for k, v in job.items() if k != "process"} for a, job in jobs.items()
    }


def pair_starts(state):
    reports = {}
    for game in PAIR:
        starts = {}
        for arm in FLAGS:
            row = state["submitted"].get(f"{arm}/{game}", {})
            attempts = row.get("first_reset", {})
            starts[arm] = attempts.get(row.get("attempt", "original"))
        matched = None
        if all(starts.values()):
            identity = (
                "frame_sha256",
                "state",
                "game_id",
                "win_levels",
                "full_reset",
                "levels_completed",
                "legal_actions",
            )
            matched = all(
                starts["candidate"][k] == starts["baseline"][k] for k in identity
            )
        reports[game] = dict(starts=starts, same_public_start=matched)
    return reports


def schedule(args, plan, jobs):
    order = [(arm, game) for arm in FLAGS for game in plan["arms"][arm]["game_ids"]]
    need(len(set(order)) == len(order) == 27, "Expected exactly 27 independent cases")
    casefile = args.output / "launcher.json"
    state = read(casefile) if casefile.exists() else dict(submitted={}, last_launch=0)
    need(all(info.get("execution_mode") == "native_host" and info.get("launch_id")
             for info in state["submitted"].values()), "Archived service campaigns are read-only")
    api = api_for(Path(plan["arms"]["candidate"]["root"]))
    attempts = state.setdefault("attempts", {})
    monitors = {}
    # A coordinator may have died after making the case reservation and before
    # saving the aggregate launcher.json. The per-case intent owns that case.
    for arm, game in order:
        key = f"{arm}/{game}"
        intent = native_dispatch.read(args.output / key / "grade/native-intent.json")
        if intent:
            info = state["submitted"].setdefault(key, dict(intent))
            need(all(info.get(k) == v for k, v in intent.items()) and intent["assigned_cpu"] == plan["cpu_assignment"][key],
                 f"Reserved dispatch differs for {key}")
            attempts.setdefault(key, 1)
        elif key in state["submitted"]:
            raise ValueError(f"Missing durable dispatch intent for {key}")
    while True:
        prep = preparation_states(args.output, plan, jobs)
        ready = {a for a in FLAGS if prep[a]["state"] == "QUALIFIED"}
        preparing = {a for a in FLAGS if prep[a]["state"] == "PREPARING"}
        failed = {a for a in FLAGS if prep[a]["state"] == "FAILED"}
        state["preparations"] = prep
        results = {a: {} for a in FLAGS}
        for key, info in state["submitted"].items():
            arm, game = key.split("/")
            grade = args.output / key / "grade"
            monitor = monitors.get(key)
            if monitor is not None and monitor.poll() is not None:
                info["monitor_exit"] = monitor.returncode
                del monitors[key]
            grace = 0 if "monitor_exit" in info else GUARDS["startup_grace_seconds"]
            done = native_dispatch.reconcile(grade, info, grace)
            if not done:
                continue
            info.update(state=done["status"], exit=done)
            result = grade / "runner-result.json"
            row = native_dispatch.read(result)
            if row is None or row.get("game_id") != game or row.get("launch_id") != info["launch_id"]:
                row = dict(game_id=game, launch_id=info["launch_id"], verified=False, worker_exit=done["worker_exit"],
                           error=done.get("error", "No matching evaluator result for this native dispatch"))
                row["verdict"] = api.game_verdict(row)
                if not result.exists():
                    native_dispatch.publish(result, row)
            elif done["status"] != "EXITED" or done["worker_exit"] != 0:
                row = dict(row, verified=False, dispatch_exit=done["worker_exit"])
                row["verdict"] = api.game_verdict(row)
            results[arm][game] = row
        state["last_reconciliation"] = time.time()
        for a in ready:
            api.atomic_json(
                args.output / a / "public25.json",
                api.campaign_report(plan["arms"][a]["game_ids"], results[a]),
            )
        pending = [
            (a, g)
            for a, g in order
            if a in ready
            and g not in results[a]
            and f"{a}/{g}" not in state["submitted"]
        ]
        living = len(state["submitted"]) - sum(len(s) for s in results.values())
        state.update(
            resources=room(args.output),
            queued=len(pending),
            awaiting_qualification=sum(
                len(plan["arms"][a]["game_ids"]) for a in preparing
            ),
            qualification_blocked=sum(len(plan["arms"][a]["game_ids"]) for a in failed),
            unfinished_submissions=living,
            asof=time.time(),
        )
        waiting = []
        latest = []
        for key, info in state["submitted"].items():
            a, g = key.split("/")
            if info.get("finished"):
                continue
            admitted = observed_start(args.output / a / g, info)
            if g in results[a]:
                info["finished"] = True
                continue
            if not admitted:
                waiting.append(key)
            sample = info.get("sdk", {})
            if "startup_seconds" in sample:
                latest.append((sample["admitted"], sample["startup_seconds"]))
        recent = [seconds for _, seconds in sorted(latest)[-3:]]
        pressure = state["resources"]["memory_available_gib"] < 14
        timeout_receipts = [
            info["sdk"]
            for info in state["submitted"].values()
            if info.get("sdk", {}).get("state") == "FAILED"
            and info["sdk"].get("startup_seconds", 0) >= GUARDS["slow_start_seconds"]
        ]
        # The first start of each qualified game has its own dedicated slot.
        # This gate handles transport/server *retries* only, after real pressure.
        capacity = 2 if pressure or timeout_receipts else GUARDS["cold_slots"]
        gate = args.output / "sdk-slots" / "policy.json"
        if read(gate)["capacity"] != capacity:
            write(gate, {"capacity": capacity})
        state.update(
            initial_start_capacity=len(plan["cpu_assignment"]),
            retry_capacity=capacity,
            retry_throttled_by_confirmed_timeout=bool(timeout_receipts),
            awaiting_startup=waiting,
            recent_start_seconds=recent,
        )
        if not pending:
            if preparing:
                state["status"] = "WAIT_OTHER_ARM" if ready else "PREPARING"
            elif living:
                state["status"] = "ALL_QUALIFIED_CASES_DISPATCHED"
            else:
                state["status"] = ("CLOSED_WITH_QUALIFICATION_FAILURE" if failed else
                                   "CLOSED_WITH_CASE_FAILURE" if any(row.get("verified") is not True
                                       for rows in results.values() for row in rows.values()) else "CLOSED")
        elif (
            state["resources"]["memory_available_gib"] < GUARDS["memory_gib"]
            or state["resources"]["disk_available_gib"] < GUARDS["disk_gib"]
        ):
            state["status"] = "WAIT_RESOURCES"
        else:
            state["status"] = "DISPATCH_QUALIFIED_CASES"
            a, g = min(pending, key=lambda job: attempts.get("/".join(job), 0))
            key = f"{a}/{g}"
            attempts[key] = attempts.get(key, 0) + 1
            case = args.output / a / g
            need(
                not (case / "grade/runner-started.json").exists()
                and not (case / "public/commands").exists(),
                f"Unowned prior case {case}: reconcile its existing process",
            )
            rev = plan["arms"][a]["commit"]
            cpu = plan["cpu_assignment"][key]
            command = child_command(a, rev, args.bundle, args.output, "_game", g)
            grade = case / "grade"
            info, first = native_dispatch.reserve(grade, command, cpu, plan["arms"][a]["root"])
            state["submitted"][key] = dict(info, state="RESERVED")
            state["last_launch"] = info["time"]
            write(casefile, state)
            if first:
                helper = Path(plan["runner_path"]).with_name("native_dispatch.py")
                need(file_sha(helper) == plan["native_dispatch_sha256"], "Frozen native supervisor changed")
                process = native_dispatch.launch(grade, info, helper)
                if process is not None:
                    monitors[key] = process
                    state["submitted"][key].update(state="SUBMITTED", monitor_process=native_dispatch.generation(process.pid))
        state["pair_starts"] = pair_starts(state)
        write(casefile, state)
        if not living and not pending and not preparing:
            return int(state["status"] != "CLOSED")
        if not (len(pending) > 1 and state["status"] == "DISPATCH_QUALIFIED_CASES"):
            time.sleep(GUARDS["poll_seconds"])


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "_native_case":
        raise SystemExit(native_game(*(Path(a) for a in sys.argv[2:])))
    if len(sys.argv) > 1 and sys.argv[1] in ("_dry", "_prepare", "_game"):
        raise SystemExit(arm_command(*sys.argv[1:]))
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("dry", "run"))
    p.add_argument("--candidate", required=True)
    p.add_argument("--baseline", required=True)
    p.add_argument(
        "--baseline-qualification",
        type=Path,
        help="Optional prior manifest for the identical baseline checkout",
    )
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.bundle = args.bundle.resolve(strict=True)
    args.output = args.output.resolve()
    archived = native_dispatch.read(args.output / "plan.json")
    if args.mode == "run" and archived and archived.get("launcher_mode") != "direct_native_process":
        raise ValueError("Archived service campaigns are read-only; inspect them with audit-live-public25.py")
    for rev in (args.candidate, args.baseline):
        need(re.fullmatch(r"[0-9a-f]{40}", rev), "Both commits must be complete SHAs")
    pins = {}
    for a in FLAGS:
        pins[a] = json.loads(
            subprocess.check_output(
                child_command(a, getattr(args, a), args.bundle, args.output, "_dry"),
                text=True,
            )
        )
    for k in (
        "bundle_tree_sha256",
        "profile_sha256",
        "suite_sha256",
        "policy_sha256",
        "engine_sha256",
        "factor_kernel_sha256",
    ):
        need(
            pins["candidate"][k] == pins["baseline"][k], "Paired setting differs: " + k
        )
    pin_sha = file_sha(HERE)
    snapshot = args.output / "runner" / pin_sha / HERE.name
    plan = dict(
        launcher_mode="direct_native_process", arms=pins,
        native_dispatch_sha256=file_sha(Path(native_dispatch.__file__)),
        cpu_assignment=cpu_assignment(pins, os.sched_getaffinity(0)),
        cpu_assignment_policy="one distinct host CPU per case in frozen manifest order",
        guards=GUARDS,
        reused_candidate_pairs=list(PAIR),
        baseline_qualification=str(args.baseline_qualification.resolve())
        if args.baseline_qualification
        else None,
        runner_sha256=pin_sha,
        runner_path=str(snapshot),
    )
    if args.mode == "dry":
        workers = []
        for arm, pin in pins.items():
            for game in pin["game_ids"]:
                cpu = plan["cpu_assignment"][f"{arm}/{game}"]
                command = child_command(arm, getattr(args, arm), args.bundle, args.output, "_game", game)
                monitor = ["/usr/bin/taskset", "--cpu-list", str(cpu), sys.executable, "-I", "-B", "-u",
                           str(snapshot.with_name("native_dispatch.py")), str(args.output / arm / game / "grade")]
                workers.append(dict(assigned_cpu=cpu, command=command, supervisor_prefix=monitor))
        print(json.dumps(dict(plan=plan, case_count=len(workers), resources=room(args.output.parent), sdk_starts=0,
                              workers=workers, worker_commands=[row["command"] for row in workers],
                              private_worker_entry="native_case_process using the verified host identities",
                              supervisor="detached native process"), sort_keys=True))
        return
    args.output.mkdir(parents=True, exist_ok=True)
    lock = (args.output / ".launcher.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if (args.output / "plan.json").exists():
        need(read(args.output / "plan.json") == plan, "Run identity differs")
    else:
        need(
            not any(p.name != ".launcher.lock" for p in args.output.iterdir()),
            "Run directory must initially be empty",
        )
        write(args.output / "plan.json", plan)
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    for source, target, expected in ((HERE, snapshot, pin_sha),
                                     (Path(native_dispatch.__file__), snapshot.with_name("native_dispatch.py"), plan["native_dispatch_sha256"])):
        if not target.exists():
            temporary = target.with_suffix(".incoming")
            shutil.copyfile(source, temporary)
            os.replace(temporary, target)
        need(file_sha(target) == expected, "Archived runner checksum differs")
    sys.path.insert(0, str(REPOSITORY / "python/src"))
    from tddesc_tools.storage import record_disk_usage

    with record_disk_usage(args.output):
        launch_slots(args.output)
        jobs = start_preparations(args, plan)
        raise SystemExit(schedule(args, plan, jobs))


if __name__ == "__main__":
    main()
