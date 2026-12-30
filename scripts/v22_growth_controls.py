"""Independent search controls. Use the ordinary public budget and every original audit."""
from argparse import Namespace
from contextlib import contextmanager
import os
from random import Random
from time import time_ns
import traceback

from scripts import v22_acceptance as main
from scripts.v21_collect import save
from scripts.v21_capture_identity import file_digest
from scripts.v22_acceptance import require
from scripts.v22_capabilities import digest

MODES = ("no_failure", "no_opportunity", "no_discovery", "no_retention")
ENV = "TDDESCAT_SEARCH_MODE"


def waves(games, profile):
    require(len(games) == len(set(games)) == 25 and tuple(profile["controls"]) == MODES,
            "changed public games or independent control set")
    # A randomized Latin square gives each mode six or seven games at each period.
    rng = Random(profile["seed"])
    games, modes = list(games), list(MODES)
    rng.shuffle(games)
    rng.shuffle(modes)
    periods = list(range(len(modes)))
    rng.shuffle(periods)
    return [{game:modes[(period+i) % len(modes)] for i,game in enumerate(games)} for period in periods]


@contextmanager
def mode(value):
    require(value in MODES, "not a registered control")
    previous = os.environ.get(ENV)
    os.environ[ENV] = value
    try:
        yield
    finally:
        if previous is None:
            del os.environ[ENV]
        else:
            os.environ[ENV] = previous


def validate_peer(full, candidate, name):
    keys = ("unified_search_mode", "search_experiment_mode")
    require(name in MODES and all(full.get(k) == "full" for k in keys)
            and digest(candidate) == digest(dict(full, **{k:name for k in keys})), "control changed more than its registered switch")


def collect(work):
    # Each worker launches an independent service, solver and private knowledge store.
    # The environment changes only in the spawned worker and is restored on errors.
    with mode(work[4]["unified_search_mode"]):
        return main.run_game(work)


def execute(root, baseline, schedule, config, bundle, jobs, registration):
    require(schedule == waves(baseline["games"], config), "unregistered order")
    root.mkdir()
    stage = config["control_stage"]
    contexts, records, identities, work = {}, {}, {}, {}
    completed = {name:[] for name in MODES}
    for name in MODES:
        with mode(name):
            ctx = main.Context(Namespace(profile=main.PROFILE, stage=stage, output=root/name,
                                         jobs=jobs, bundle=bundle))
            identity = ctx.identity(probe=True)
            validate_peer(baseline, identity["launch"], name)
            research = dict(control=name, registration=registration, formal=False)
            save(ctx.output/"manifest.json", dict(identity, research=research))
            record = dict(schema=1, stage="comparison", research=research, started_ns=time_ns(),
                          manifest=file_digest(ctx.output/"manifest.json"), workers=ctx.jobs, start=ctx.start)
            save(ctx.output/"status.json", record)
            contexts[name], records[name], identities[name] = ctx, record, identity
            for item in main.open_collection(ctx, identity["launch"]):
                work[name, item[0]] = item

    capacity = min(c.jobs for c in contexts.values())
    policy = contexts[MODES[0]].config["resources"]
    require(len(work) == 25*len(MODES), "duplicate game or control")
    for i, wave in enumerate(schedule):
        queue = [work[name, game] for game, name in wave.items()]
        with main.collectors(capacity) as pool:
            results = main.dispatch_public(pool, queue, capacity, policy, root/f"wave-{i+1}.json", collector=collect)
        for row in results:
            completed[wave[row["game"]]].append(row)

    failures, seals = [], {}
    for name in MODES:
        ctx, record, identity = contexts[name], records[name], identities[name]
        with mode(name):
            try:
                result = main.finish_collection(ctx, identity["launch"], completed[name])
                require(identity == ctx.identity(), "unexpected control identity change")
                record.update(complete=True, summary=result)
            except Exception as exc:
                record.update(complete=False, error=traceback.format_exc())
                failures.append(exc)
            finally:
                record.update(ended_ns=time_ns(), end=main.resources())
                save(ctx.output/"status.json", record)
                seals[name] = file_digest(ctx.output/"status.json")
    if failures:
        raise ExceptionGroup("independent controls incomplete", failures)
    return seals
