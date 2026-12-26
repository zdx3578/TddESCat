"""Execute the independently approved control agenda through the local official SDK."""

import argparse
from collections import Counter
from importlib.metadata import version
import logging
import os
from pathlib import Path
import time

from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_sdk as engine
from tests.bench import v21_shared_controls as review
from tests.bench.v21_unseen_protocol import digest, require, save


METRICS = dict(
    denominator="each_plan_at_each_pre_dispatch_prefix_in_each_policy",
    arms=list(review.MODES),
    cohorts="four_development_logs_and_opened_development_separated",
    reuse="identical_full_commands_at_the_same_cut_only_within_this_run",
    control="historical_one_step_and_full_length_when_available",
    window="ordinary_last_and_all_windows_plus_first_level_or_terminal_window_reported_separately",
    coverage="all_role_and_reference_pixels_until_the_first_boundary",
    stable="from_the_planned_hold_time_through_the_goal_comparison_window",
    missing="a_short_or_unknown_forecast_is_not_an_exact_full_plan",
    progress="public_level_increased",
)


def run(args):
    begin = time.perf_counter_ns()
    proof = review.gate(args.signed, args.verified, args.verification_sha256)
    origin = proof["origin"]
    args.workspace.mkdir(parents=True)
    files, captured = inputs.histories(args.project, args.evidence, origin["game"], args.workspace)
    require(captured == origin and {k: version(k) for k in origin["sdk"]} == origin["sdk"] and
            digest(args.bundle/"offline_public_games_manifest.json") == origin["catalog"], "other public bundle")
    agenda = args.verified/"agenda.jsonl.gz"
    jobs = list(inputs.records(agenda))
    require(len(jobs) == len({j["id"] for j in jobs}) == proof["counts"]["sessions"], "incomplete agenda")

    from arc_agi import Arcade, OperationMode
    from scripts.v21_adjacent_interventions import issue, public_data, unpack

    helper = Path(issue.__code__.co_filename).resolve()
    require(helper == (args.project/"scripts/v21_adjacent_interventions.py").resolve(), "unexpected SDK adapter")
    start = dict(protocol=review.PROTOCOL, origin=origin, counts=proof["counts"], mode="offline",
                 helper=digest(helper), engine=digest(Path(engine.__file__)), program=digest(Path(__file__)),
                 scoring=METRICS, agenda=digest(agenda), seal=proof["seal"], verified=args.verification_sha256,
                 created_ns=time.time_ns())
    save(args.output/"start.json", start)
    ledger = args.output/"actual.jsonl.gz"
    recorded = {}
    counts = Counter()
    with inputs.writer(ledger) as write:
        def emit(kind, flush=False, **fields):
            write(dict(kind=kind, time_ns=time.time_ns(), **fields), flush=flush)

        def receipt(job, side, number, header, frames):
            address, data = engine.sample(header, frames)
            if address not in recorded:
                recorded[address] = len(recorded)
                emit("sample", sample=recorded[address], digest=address, header=header, shape=list(data.shape),
                     pixels=data.tobytes().hex())
            emit("receipt", job=job, side=side, number=number, sample=recorded[address])

        emit("seal", flush=True, start=digest(args.output/"start.json"))
        display = Arcade(operation_mode=OperationMode.OFFLINE,
                         environments_dir=str(args.bundle.resolve()/"environment_files"),
                         recordings_dir=str(args.workspace.resolve()/"sdk"),
                         logger=logging.getLogger("shared-control-interventions"))
        require(display.operation_mode == OperationMode.OFFLINE, "offline SDK required")
        archive = None
        group = None
        for n, job in enumerate(jobs, 1):
            if job["series"] != group:
                group = job["series"]
                archive = engine.receipt_rows(files[group], unpack)
            require(digest(args.verified/"verified.json") == start["verified"] and
                    digest(args.signed/"sealed.json") == start["seal"], "changed authorization")
            try:
                result = engine.session(origin["game"], job, archive, display, counts, issue, public_data,
                                        emit, receipt)
            except Exception as exc:
                emit("failure", job=job["id"], error=type(exc).__name__, flush=True)
                raise
            emit("close", job=job["id"], flush=True, **result)
            counts["stop_"+result["stop"]] += 1
            require(result["stop"] != "prefix_mismatch", "public SDK diverged from the registered prefix")
            if n % 100 == 0 or n == len(jobs):
                print(n, group, dict(counts), flush=True)
        emit("end", counts=dict(counts), unique_samples=len(recorded))
    require(review.gate(args.signed, args.verified, args.verification_sha256) == proof, "changed agenda")
    save(args.output/"finish.json", dict(start=digest(args.output/"start.json"), counts=dict(counts),
                                         unique_samples=len(recorded), ledger=digest(ledger),
                                         elapsed_ns=time.perf_counter_ns()-begin, completed_ns=time.time_ns()))


if __name__ == "__main__":
    from tddesc_tools.resource_watch import watch_resources

    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "evidence", "signed", "verified", "bundle", "workspace", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--verification-sha256", required=True)
    options = parser.parse_args()
    options.output.mkdir(parents=True)
    with watch_resources(options.output, os.getpid(), "shared-control-sdk"):
        run(options)
