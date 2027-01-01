"""Pre-register a clean V22 build, run the full native chain in order, then independent controls."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from time import time_ns
import traceback

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT/"python/src"), str(ROOT), str(ROOT/"scripts")]

from scripts import v22_acceptance as main, v22_chain_review as chain, v22_growth_controls as controls
from scripts.v21_capture_identity import file_digest, verifier_identity
from scripts.v21_collect import plan, save
from scripts.v22_acceptance import require
from scripts.v22_construction_review import REFERENCES, PLAN, reference

CONFIG = ROOT/"config/v22_autonomous_growth.toml"
PARENTS = dict(constructions="derived", refine="derived", intervention="public50", transfer="public300")


def settings():
    config, profile = main.read(CONFIG), main.read(main.PROFILE)
    require(config["schema"] == 1 and ROOT/config["profile"] == main.PROFILE and
            tuple(config["stages"]) == chain.ORDER and config["parents"] == PARENTS
            and config["seed"] == profile["stages"]["bootstrap_seed"] == 220526
            and config["bootstrap_replicates"] == profile["stages"]["bootstrap_replicates"] == 10000
            and config["window"] == profile["stages"]["diagnosis"] == 5 and config["control_stage"] == "public50"
            and not any(config[k] for k in ("external_advice", "control_authority", "stable_gain_without_repeat"))
            and tuple(config["controls"]) == controls.MODES, "invalid registration")
    return config


def guard():
    main.v22_search_config.select(main.read(main.PROFILE), "public50")
    require(Path(sys.executable).samefile(main.runtime_paths(ROOT)["python"]["executable"]),
            "launch through the shared Python")
    verifier = verifier_identity()
    require(not verifier["dirty"], "dirty experiment checkout")
    return verifier


def queue_for(games, history):
    if history is None:
        return None
    return main.launch_schedule([(g,) for g in games], history.resolve())[1]


def check_queue(root, games, expected):
    """Reopen the stage's own schedule and the actual launch journal."""
    if expected is None:
        require(not (root/"checks"/"schedule.json").exists(), "unregistered public queue")
        return
    _, status = chain.read(root, "status.json")
    stamp = status["summary"].get("schedule")
    require(stamp is not None, "missing schedule receipt")
    _, actual = chain.read(root, "checks/schedule.json", stamp)
    require(json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True),
            "changed registered launch schedule")
    chain.capabilities.verify_launch_schedule(root, games, stamp)


def commands(output, bundle, papers, build, jobs, dispatch_plan=None):
    prefix = [sys.executable, "-B", "-u", "-m"]
    calls = dict(protocol=[*prefix, "scripts.v22_protocol", "--check"])
    review = [*prefix, "scripts.v22_chain_review", "--build", build, "--papers", str(papers),
              "--output", str(output/"review"), "--require-complete"]
    for stage in chain.ORDER:
        cmd = [*prefix, "scripts.v22_acceptance", "--stage", stage, "--output", str(output/stage),
               "--bundle", str(bundle)]
        if jobs is not None:
            cmd.extend(["--jobs", str(jobs)])
        if stage in PARENTS:
            cmd.extend(["--source", str(output/PARENTS[stage])])
        if stage in main.PUBLIC and dispatch_plan is not None:
            cmd.extend(["--dispatch-history", dispatch_plan["source"]])
        calls[stage] = cmd
        review.extend(["--stage", str(output/stage)])
    return dict(calls, review=review)


def invoke(root, name, argv):
    path, log = root/(name+".command.json"), root/(name+".log")
    record = dict(argv=argv, start_ns=time_ns(), resources=main.resources())
    with path.open("x") as stream:
        json.dump(record, stream)
    with log.open("xb") as stream:
        proc = subprocess.run(argv, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
    record.update(returncode=proc.returncode, end_ns=time_ns(), end=main.resources(),
                  log=file_digest(log), free_disk=shutil.disk_usage(root).free)
    save(path, record)
    if proc.returncode:
        raise RuntimeError(f"{name} exited {proc.returncode}. See {log}")
    return file_digest(path)


def run(args):
    config, verifier = settings(), guard()
    build = verifier["commit"]
    games, default = plan()
    bundle = (args.bundle or default).resolve(strict=True)
    papers = args.papers.resolve(strict=True)
    main.verify_bundle(bundle, games)
    articles = {str(n):file_digest(reference(papers,n)) for n in REFERENCES}
    output = args.output.resolve()
    require(all(not output.is_relative_to(p) for p in (bundle, ROOT, papers)), "use a new external directory")
    main.capacity(main.read(main.PROFILE)["resources"], main.resources(), args.jobs, "regression")
    history = getattr(args, "dispatch_history", None)
    dispatch_plan = queue_for(games, history)
    calls = commands(output, bundle, papers, build, args.jobs, dispatch_plan)
    schedule = controls.waves(games, config)
    identity = dict(schema=1, build=build, tree=main.git("rev-parse", "HEAD^{tree}"),
                    branch=main.git("branch", "--show-current") or None, root=str(ROOT), host=platform.node(),
                    uid=os.getuid(), native=str(Path(sys.executable).resolve()), jobs=args.jobs, verifier=verifier,
                    settings=config, settings_sha256=file_digest(CONFIG), profile=file_digest(main.PROFILE),
                    public_files=file_digest(bundle/"offline_public_games_manifest.json"),
                    games=games, bundle=str(bundle), plan=PLAN, articles=articles,
                    control_order=[list(wave) for wave in schedule],
                    order=list(calls), commands=calls, schedule=schedule, registered_ns=time_ns())
    if dispatch_plan is not None:
        identity["dispatch_plan"] = dispatch_plan
    output.mkdir(parents=True, exist_ok=False)
    print(output, flush=True)
    registration = chain.write(output, "registration.json", identity)
    status = dict(registration=registration, started_ns=time_ns(), build=build, complete=False,
                  commands={}, stages=[], formal_acceptance=False)
    try:
        roots = []
        for name, argv in calls.items():
            require(guard() == verifier and file_digest(output/"registration.json") == registration,
                    "changed build or pre-registration")
            status.update(current=name)
            save(output/"status.json", status)
            print(name, time_ns(), flush=True)
            if name in main.PUBLIC:
                require(queue_for(games, history) == dispatch_plan, "launch timings changed before stage")
            status["commands"][name] = invoke(output, name, argv)
            if name in main.PUBLIC:
                check_queue(output/name, games, dispatch_plan)
            if name in chain.ORDER:
                roots.append(output/name)
                stages = chain.sequence(build, roots)
                require(stages[:-1] == status["stages"] and stages[-1]["stage"] == name,
                        "changed stage or upstream record")
                status["stages"] = stages
            save(output/"status.json", status)
        digest, review = chain.read(output/"review", "review.json")
        require(review["sealed_chain_complete"] is True and review["build"] == build
                and review["formal_acceptance"] is False and not review["pending"]
                and chain.sequence(build, roots) == status["stages"], "chain verification failed")
        status.update(current="controls", review=digest)
        save(output/"status.json", status)
        _, full = chain.read(output/"public50", "manifest.json")
        status["controls"] = controls.execute(output/"controls", full["launch"], schedule, config, bundle,
                                              args.jobs, registration)
        require(guard() == verifier and chain.sequence(build, roots) == status["stages"]
                and file_digest(output/"registration.json") == registration, "changed seal during controls")
        status.update(current=None, complete=True)
    except BaseException:
        status.update(error=traceback.format_exc())
        raise
    finally:
        status.update(ended_ns=time_ns(), free_disk=shutil.disk_usage(output).free)
        save(output/"status.json", status)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--papers", required=True, type=Path)
    parser.add_argument("--jobs", type=int)
    parser.add_argument("--dispatch-history", type=Path, help="Prior launcher timings for both public queues only")
    run(parser.parse_args())
