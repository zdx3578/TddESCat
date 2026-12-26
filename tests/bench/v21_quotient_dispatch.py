"""Paired public SDK interventions, with every quotient decision logged before continuation."""

import argparse
from collections import Counter
from importlib.metadata import version
import logging
import os
from pathlib import Path
import time

from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_sdk as sdk
from tests.bench import v21_quotient_check as auditor
from tests.bench import v21_quotient_freeze as freeze
from tests.bench.v21_competing_forecast import GuardedCommands
from tests.bench.v21_quotient_guard import Guard
from tests.bench.v21_unseen_protocol import digest, require, save


def gated(previous, frozen, verified, expected):
    registration, policies, proofs, _ = auditor.load(previous, frozen)
    approval = inputs.read(verified)
    require(expected == digest(verified) and approval["frozen"] == digest(frozen/"frozen.json")
            and approval["schema"] == registration["schema"] and approval["prior"] == registration["previous"]
            and approval["source"] == auditor.runtime() and approval["diagrams"] == registration["diagrams"]
            and approval["totals"]["nodes"] == registration["stats"]["reads"] > 0
            and approval["totals"]["eligible"] == registration["stats"]["projected_rows"] > 0
            and all(approval["totals"][k] == v for k, v in registration["counts"].items()),
            "missing quotient verification")
    return registration, policies, proofs, list(inputs.records(frozen/"agenda.jsonl.gz"))


def run(args):
    start = time.perf_counter_ns()
    gate = (args.previous, args.frozen, args.verified, args.verification_sha256)
    envelope, policies, proofs, jobs = gated(*gate)
    origin = envelope["origin"]
    args.workspace.mkdir(parents=True)
    files, actual = inputs.histories(args.project, args.evidence, origin["game"], args.workspace)
    require(actual == origin and {p: version(p) for p in origin["sdk"]} == origin["sdk"] and
            digest(args.bundle/"offline_public_games_manifest.json") == origin["catalog"], "changed SDK environment")
    from arc_agi import Arcade, OperationMode
    from scripts.v21_adjacent_interventions import issue, public_data, unpack

    helper = Path(issue.__code__.co_filename).resolve()
    require(helper == (args.project/"scripts/v21_adjacent_interventions.py").resolve(), "different adapter")
    registration = dict(schema=freeze.SCHEMA, verified=args.verification_sha256, mode="offline", origin=origin,
                        helper=digest(helper), source=auditor.runtime(), agenda=envelope["files"]["agenda.jsonl.gz"],
                        frozen=digest(args.frozen/"frozen.json"), created_ns=time.time_ns())
    save(args.output/"start.json", registration)
    ledger = args.output/"actual.jsonl.gz"
    addresses = {}
    counts = Counter()
    with inputs.writer(ledger) as write:
        def emit(kind, flush=False, **fields):
            write(dict(kind=kind, time_ns=time.time_ns(), **fields), flush=flush)

        def receipt(job, side, number, header, frames):
            if side == "path" and controller is not None:
                controller.observe(frames)
            address, data = sdk.sample(header, frames)
            if address not in addresses:
                addresses[address] = len(addresses)
                emit("sample", sample=addresses[address], digest=address, header=header,
                     shape=list(data.shape), pixels=data.tobytes().hex())
            emit("receipt", job=job, side=side, number=number, sample=addresses[address])

        def proof_record(**fields):
            emit("decision", job=job["id"], flush=True, **fields)

        emit("seal", flush=True, start=digest(args.output/"start.json"))
        api = Arcade(operation_mode=OperationMode.OFFLINE,
                     environments_dir=str(args.bundle.resolve()/"environment_files"),
                     recordings_dir=str(args.workspace.resolve()/"sdk"),
                     logger=logging.getLogger("quotient-interventions"))
        require(api.operation_mode == OperationMode.OFFLINE, "offline operation required")
        series = None
        archive = None
        for n, job in enumerate(jobs, 1):
            require(digest(args.verified) == args.verification_sha256 and
                    digest(args.frozen/"frozen.json") == registration["frozen"], "authorization changed")
            if job["series"] != series:
                series = job["series"]
                archive = sdk.receipt_rows(files[series], unpack)
            controller = None
            name = job["contract"]
            if job["labels"] == ["quotient"]:
                initial = archive[job["index"]][2][-1]
                controller = Guard(policies[name], proofs[name], initial, proof_record)
            elif job["commands"] is None:
                require(job["labels"] == ["feedback"], "unknown contingent control")
                controller = GuardedCommands(policies[name])
            action = dict(job, commands=controller if controller is not None else job["commands"])
            require(len(action["commands"]) == job["budget"], "different action budget")
            try:
                result = sdk.session(origin["game"], action, archive, api, counts, issue, public_data, emit, receipt)
            except Exception as failure:
                emit("failure", job=job["id"], error=type(failure).__name__, flush=True)
                raise
            emit("close", job=job["id"], flush=True, **result)
            counts["stop_"+result["stop"]] += 1
            require(result["stop"] != "prefix_mismatch", "unmatched prefix")
            if n % 100 == 0 or n == len(jobs):
                print(n, series, dict(counts), flush=True)
        emit("end", counts=dict(counts), unique_samples=len(addresses))
    require(gated(*gate)[0] == envelope, "changed intervention register")
    save(args.output/"finish.json", dict(start=digest(args.output/"start.json"), counts=dict(counts),
                                         unique_samples=len(addresses), ledger=digest(ledger),
                                         elapsed_ns=time.perf_counter_ns()-start, completed_ns=time.time_ns()))


if __name__ == "__main__":
    from tddesc_tools.resource_watch import watch_resources

    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "evidence", "previous", "frozen", "verified", "bundle", "workspace", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--verification-sha256", required=True)
    options = parser.parse_args()
    options.output.mkdir(parents=True)
    with watch_resources(options.output, os.getpid(), "quotient-control-sdk"):
        run(options)
