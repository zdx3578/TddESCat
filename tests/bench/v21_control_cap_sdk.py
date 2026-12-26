"""Apply the independently verified agenda through public SDK calls only.

All plans and comparisons are committed before a session starts. The
execution loop never receives any slot, colour, score or target label.
"""

from collections import Counter
from importlib.metadata import version
from pathlib import Path
import argparse
import gzip
import json
import logging
import os
import time

import numpy as np

from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_verify as verify
from tests.bench.v21_unseen_protocol import combine, canonical, digest, require, save


METRICS = dict(
    primary="one_selected_path_per_question",
    secondary="all_sealed_paths_by_question_and_role",
    comparator="same_prefix_and_length_historical_commands",
    actual_goal="all_occupied_and_reference_pixels_on_first_returned_frame",
    maintained="all_predicted_hold_steps_and_every_returned_ordinary_window_until_public_boundary",
    progress="strict_public_level_increment",
    prefix="header_and_all_ordered_frames",
    content="member_exact_and_complete_ordinary_screen_separately",
    unknown="reported_separately_never_exact",
    strata="four_development_series_and_opened_development_reported_separately",
)


def check(args):
    source, _ = verify.signed(args.signed)
    review = args.verified/"verified.json"
    proof = inputs.read(review)
    seal = digest(args.signed/"sealed.json")
    agenda = args.verified/"agenda.jsonl.gz"
    require(digest(review) == args.verification_sha256 and proof["seal"] == seal
            and proof["agenda"] == digest(agenda) and proof["schema"] == source["schema"] and
            proof["code"] == verify.files(), "unverified agenda or different independent auditor")
    require(source["series"] == list(inputs.SERIES) and proof["sessions"] > 0, "incomplete intervention panel")
    require(proof["counts"]["checked"] > 0 and proof["counts"]["equalizers"] > 0,
            "no independent native inverse certificate")
    return source, proof


def receipt_rows(path, unpack):
    result = []
    with gzip.open(path, "rt") as stream:
        for entry in map(json.loads, stream):
            if entry["kind"] != "receipt":
                continue
            header, frames = unpack(entry["value"])
            action = header["action_input"]
            cmd = [action["id"], action["data"].get("x", -1), action["data"].get("y", -1)]
            result.append((cmd, header, frames))
    return result


def sample(header, rgb):
    raw = np.asarray(rgb, dtype=np.uint8)
    require(raw.ndim == 3 and all(raw.shape) and np.array_equal(rgb, raw), "invalid public windows")
    key = combine(canonical(header), canonical(raw.shape), raw.tobytes()).hex()
    return key, raw


def stop_reason(header, source):
    if header["levels_completed"] != source["levels_completed"]:
        return "level"
    if header["state"] != "NOT_FINISHED":
        return "terminal"
    if header["full_reset"]:
        return "reset"
    if header["available_actions"] != source["available_actions"]:
        return "menu"
    return None


def session(game, job, history, display, calls, issue, public_data, emit, receipt):
    cut = job["index"]
    branch = job["id"]
    emit("open", job=branch, prefix=job["prefix"], planned=len(job["commands"]))
    calls["sessions"] += 1
    env = None
    for k in range(cut+1):
        cmd, header, frames = history[k]
        require(cmd[0] in range(7), "isolated learning action")
        emit("dispatch", job=branch, side="prefix", number=k, command=cmd, flush=True)
        if not k:
            require(cmd == [0, -1, -1], "initial reset missing")
            calls["initial"] += 1
            env = display.make(game)
            require(env is not None, "public environment unavailable")
            current, pixels = public_data(env.observation_space)
        else:
            current, pixels = issue(env, cmd, calls, "prefix")
        receipt(branch, "prefix", k, current, pixels)
        if current != header or not np.array_equal(pixels, frames):
            return dict(stop="prefix_mismatch", issued=0, index=k)
        calls["confirmed_prefix"] += 1
    source = current
    issued = 0
    stop = None
    for i, command in enumerate(job["commands"], 1):
        if command[0] not in current["available_actions"]:
            stop = "menu"
            break
        require(1 <= command[0] <= 6, "unregistered branch action")
        emit("dispatch", job=branch, side="path", number=i, command=command, flush=True)
        current, pixels = issue(env, command, calls, "path")
        receipt(branch, "path", i, current, pixels)
        issued += 1
        stop = stop_reason(current, source)
        if stop:
            break
    return dict(stop=stop or "horizon", issued=issued, before=source["levels_completed"],
                after=current["levels_completed"])


def run(args):
    begin = time.perf_counter_ns()
    source, proof = check(args)
    origin = source["origin"]
    sdk = {k: version(k) for k in origin["sdk"]}
    args.workspace.mkdir(parents=True)
    history, captured = inputs.histories(args.project, args.evidence, origin["game"], args.workspace)
    require(captured == origin and sdk == origin["sdk"] and
            digest(args.bundle/"offline_public_games_manifest.json") == origin["catalog"], "other SDK or source")
    # No SDK import, session or hidden-state access in either signing or verification.
    from arc_agi import Arcade, OperationMode
    from scripts.v21_adjacent_interventions import issue, public_data, unpack

    helper = Path(issue.__code__.co_filename).resolve()
    require(helper == (args.project/"scripts/v21_adjacent_interventions.py").resolve(), "other public binding")
    jobs = list(inputs.records(args.verified/"agenda.jsonl.gz"))
    require(len(jobs) == proof["sessions"] and len({j["id"] for j in jobs}) == len(jobs), "missing branch")
    start = dict(schema=source["schema"], mode="offline", game=origin["game"], helper=digest(helper),
                 program=digest(Path(__file__)), sdk=sdk, catalog=origin["catalog"],
                 seal=proof["seal"], verified=args.verification_sha256, agenda=proof["agenda"],
                 counts={k: proof[k] for k in ("sessions", "prefix_commands", "branches", "claims")},
                 scoring=METRICS, created_ns=time.time_ns())
    save(args.output/"start.json", start)
    ledger = args.output/"actual.jsonl.gz"
    cache = {}
    calls = Counter()
    with inputs.writer(ledger) as output:
        def emit(kind, flush=False, **fields):
            output(dict(kind=kind, time_ns=time.time_ns(), **fields), flush=flush)

        def receipt(branch, side, number, header, frames):
            key, data = sample(header, frames)
            if key not in cache:
                cache[key] = len(cache)
                emit("sample", sample=cache[key], digest=key, header=header, shape=list(data.shape),
                     pixels=data.tobytes().hex())
            emit("receipt", job=branch, side=side, number=number, sample=cache[key])

        emit("seal", flush=True, start=digest(args.output/"start.json"))
        display = Arcade(operation_mode=OperationMode.OFFLINE,
                         environments_dir=str(args.bundle.resolve()/"environment_files"),
                         recordings_dir=str(args.workspace.resolve()/"sdk"),
                         logger=logging.getLogger("prefix-permutation-control"))
        require(display.operation_mode == OperationMode.OFFLINE, "offline interface required")
        series = None
        for number, job in enumerate(jobs, 1):
            if series != job["series"]:
                series = job["series"]
                archive = receipt_rows(history[series], unpack)
            require(digest(args.verified/"verified.json") == args.verification_sha256 and
                    digest(args.signed/"sealed.json") == proof["seal"], "seal changed")
            try:
                observation = session(origin["game"], job, archive, display, calls, issue, public_data,
                                      emit, receipt)
            except Exception as exc:
                emit("failure", job=job["id"], error=type(exc).__name__, flush=True)
                raise
            emit("close", job=job["id"], flush=True, **observation)
            calls["stop_"+observation["stop"]] += 1
            if number % 40 == 0 or number == len(jobs):
                print(number, dict(calls), flush=True)
        emit("end", counts=dict(calls), unique_samples=len(cache))
    require(check(args) == (source, proof), "different plan at exit")
    save(args.output/"finish.json", dict(start=digest(args.output/"start.json"), counts=dict(calls),
                                         unique_samples=len(cache), ledger=digest(ledger),
                                         elapsed_ns=time.perf_counter_ns()-begin, completed_ns=time.time_ns()))


if __name__ == "__main__":
    from tddesc_tools.resource_watch import watch_resources

    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "evidence", "signed", "verified", "bundle", "workspace", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--verification-sha256", required=True)
    options = parser.parse_args()
    options.output.mkdir(parents=True)
    with watch_resources(options.output, os.getpid(), "control-cap-sdk"):
        run(options)
