"""Only public, pre-registered member readings can select a frozen continuation."""

import argparse
from collections import Counter
from importlib.metadata import version
import logging
import os
from pathlib import Path
import time

from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_sdk as engine
from tests.bench import v21_competing_freeze as review
from tests.bench import v21_competing_check as independent
from tests.bench.v21_competing_forecast import GuardedCommands
from tests.bench.v21_unseen_protocol import digest, require, save


METRICS = dict(
    denominator="each_plan_at_each_pre_dispatch_prefix_in_each_policy",
    arms=["previous", "preferred", "uniform", "feedback"],
    observation="complete_member_colours_and_present_references_before_a_conditional_suffix",
    evidence="no_unexecuted_edge_is_an_observation",
    cohorts="four_development_logs_and_opened_development_separated",
    reuse="identical_full_commands_at_the_same_cut_only_within_this_run",
    control="historical_one_step_and_each_prescribed_maximum_length_when_available",
    window="ordinary_last_and_all_windows_plus_first_level_or_terminal_window_reported_separately",
    coverage="all_role_and_reference_pixels_until_the_first_boundary",
    stable="from_the_planned_hold_time_through_the_goal_comparison_window",
    missing="a_short_or_unknown_forecast_is_not_an_exact_full_plan",
    progress="public_level_increased",
)


def gate(signed, frozen, verified, checked, stamp):
    confirmed = inputs.read(verified/"verified.json")
    data = inputs.read(frozen/"frozen.json")
    witness = inputs.read(checked)
    require(stamp == digest(checked) and witness["verified"] == digest(verified/"verified.json")
            and witness["source"] == digest(Path(independent.__file__))
            and witness["contracts"] == data["policies"] and witness["totals"]["plans"] == data["counts"]["plans"]
            and witness["frozen"] == confirmed["frozen"] == digest(frozen/"frozen.json")
            and data["protocol"] == review.PROTOCOL and data["seal"] == digest(signed/"sealed.json")
            and confirmed["source"] == data["source"] == review.dependencies()
            and confirmed["diagrams"] == data["proofs"]["diagrams"] > 0
            and confirmed["checked"] == data["proofs"]["checked"] > 0, "unverified intervention")
    require(data["files"] == {name: digest(frozen/name) for name in (*review.ARTIFACTS, review.NATIVE)},
            "changed decision tree, candidate or evidence")
    return data


def tables(frozen, proof):
    jobs = list(inputs.records(frozen/"agenda.jsonl.gz"))
    policies = {}
    for row in inputs.records(frozen/"policies.jsonl.gz"):
        require(row["id"] == inputs.stamp(row["packet"]) and row["id"] not in policies, "replaced policy")
        policies[row["id"]] = row["packet"]
    require(len(jobs) == len({j["id"] for j in jobs}) == proof["counts"]["sessions"]
            and len(policies) == proof["policies"] and set(policies) == {j["contract"] for j in jobs},
            "incomplete agenda")
    return jobs, policies


def run(args):
    begin = time.perf_counter_ns()
    proof = gate(args.signed, args.frozen, args.verified, args.checked, args.verification_sha256)
    origin = proof["origin"]
    args.workspace.mkdir(parents=True)
    files, captured = inputs.histories(args.project, args.evidence, origin["game"], args.workspace)
    require(captured == origin and {k: version(k) for k in origin["sdk"]} == origin["sdk"] and
            digest(args.bundle/"offline_public_games_manifest.json") == origin["catalog"], "other public bundle")
    agenda = args.frozen/"agenda.jsonl.gz"
    jobs, policies = tables(args.frozen, proof)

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
            if side == "path" and tree is not None:
                tree.observe(frames)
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
                         logger=logging.getLogger("competing-control-interventions"))
        require(display.operation_mode == OperationMode.OFFLINE, "offline SDK required")
        archive = None
        group = None
        for n, job in enumerate(jobs, 1):
            if job["series"] != group:
                group = job["series"]
                archive = engine.receipt_rows(files[group], unpack)
            require(digest(args.checked) == start["verified"] and
                    digest(args.signed/"sealed.json") == start["seal"], "changed authorization")
            tree = None
            if job["commands"] is None:
                tree = GuardedCommands(policies[job["contract"]])
            current = dict(job, commands=tree if tree is not None else job["commands"])
            require(len(current["commands"]) == job["budget"], "different pre-dispatch limit")
            try:
                result = engine.session(origin["game"], current, archive, display, counts, issue, public_data,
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
    require(gate(args.signed, args.frozen, args.verified, args.checked, args.verification_sha256) == proof, "changed agenda")
    save(args.output/"finish.json", dict(start=digest(args.output/"start.json"), counts=dict(counts),
                                         unique_samples=len(recorded), ledger=digest(ledger),
                                         elapsed_ns=time.perf_counter_ns()-begin, completed_ns=time.time_ns()))


if __name__ == "__main__":
    from tddesc_tools.resource_watch import watch_resources

    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "evidence", "signed", "frozen", "verified", "checked", "bundle", "workspace", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--verification-sha256", required=True)
    options = parser.parse_args()
    options.output.mkdir(parents=True)
    with watch_resources(options.output, os.getpid(), "competing-control-sdk"):
        run(options)
