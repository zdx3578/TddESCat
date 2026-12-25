"""Execute a sealed finite review via public, native SDK calls. No learning or planning."""
import argparse
from collections import Counter
import gzip
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path
import sys
import time

from arc_agi import Arcade, OperationMode
import numpy as np

if __package__:
    from .v21_inverse_review import digest, encode, require, save
else:
    from v21_inverse_review import digest, encode, require, save


def history(capture, stop, unpack):
    prefix = []
    with gzip.open(capture, "rt") as stream:
        for row in map(json.loads, stream):
            if row["kind"] == "receipt":
                require(row["number"] == len(prefix), "gap in public learning history")
                header, images = unpack(row["value"])
                item = header["action_input"]
                prefix.append(([item["id"], item["data"].get("x", -1), item["data"].get("y", -1)], header, images))
                if row["number"] == stop:
                    return prefix
    raise ValueError("missing learning cut")


def run(args):
    from scripts.v21_adjacent_interventions import issue, public_data, unpack

    start = time.perf_counter_ns()
    helper = Path(issue.__code__.co_filename).resolve()
    require(helper == (args.project/"scripts/v21_adjacent_interventions.py").resolve(), "foreign SDK binding")
    identity = json.loads((args.capture.parent/"identity.json").read_bytes())
    manifest = args.bundle/"offline_public_games_manifest.json"
    require(digest(manifest) == identity["catalog_sha256"], "other SDK catalog")
    require({k: version(k) for k in identity["sdk"]} == identity["sdk"], "other SDK")
    seal = digest(args.plans)
    with gzip.open(args.plans, "rb") as f:
        frozen = json.load(f)
    model = json.loads(args.forecast.read_bytes())
    require(frozen["forecast"] == digest(args.forecast)
            and frozen["capture"] == model["source"] == digest(args.capture)
            and frozen["game"] == args.capture.name.split(".")[0], "unrelated plan or public history")
    stages = model["stages"]
    prefix = history(args.capture, max(int(s["before"]) for s in stages.values()), unpack)
    root = args.output
    ledger = root/"sdk.jsonl.gz"
    counts, samples = {}, {}
    provenance = dict(schema=1, seal=seal, forecast=frozen["forecast"], capture=frozen["capture"], game=frozen["game"],
                      sdk=identity["sdk"], catalog=identity["catalog_sha256"], program=digest(Path(__file__)),
                      base_ledger_hash=digest(args.capture.parent/"identity.json"), helper=digest(helper),
                      solver_commit=args.solver_commit, rust_binary=model["binary"], mode="offline")
    if "inverse" in frozen:
        provenance["inverse"] = frozen["inverse"]
    save(root/"start.json", provenance)
    with gzip.open(ledger, "xb", compresslevel=5) as log:
        def record(kind, **kwargs):
            log.write(encode(dict(kind=kind, time_ns=time.time_ns(), **kwargs))+b"\n")

        record("seal", **provenance)
        arcade = Arcade(operation_mode=OperationMode.OFFLINE,
                        environments_dir=str(args.bundle.resolve()/"environment_files"),
                        recordings_dir=str(root.resolve()/"sdk"), logger=logging.getLogger("inverse_review"))
        require(arcade.operation_mode == OperationMode.OFFLINE, "official offline interface required")

        def emit(ticket, header, images):
            data = images.astype(np.uint8)
            require(np.array_equal(data, images), "lossy frame conversion")
            key = (encode(header), data.shape, data.tobytes())
            if key not in samples:
                samples[key] = len(samples)
                record("sample", sample=samples[key], header=header, frames=data.tolist())
            record("receipt", sample=samples[key], **ticket)

        for batch in ("arrivals", "held"):
            totals = Counter()
            for i, plan in enumerate(frozen["plans"][batch]):
                require(digest(args.plans) == seal, "changed prediction seal")
                stage = stages[plan["stage"]]
                anchor = int(stage["before"])
                record("open", batch=batch, trial=i, anchor=anchor)
                totals["sessions"] += 1
                env = None
                for n, (cmd, wanted, reference) in enumerate(prefix[:anchor+1]):
                    ticket = dict(batch=batch, trial=i, side="prefix", step=n)
                    record("dispatch", **ticket, command=cmd)
                    if n == 0:
                        require(cmd[0] == 0, "expected initial public RESET")
                        env = arcade.make(frozen["game"])
                        require(env is not None, "no public environment")
                        header, frames = public_data(env.observation_space)
                        totals["resets"] += 1
                    else:
                        require(1 <= cmd[0] <= 6, "isolated or reset command in learning prefix")
                        header, frames = issue(env, cmd, totals, "prefix")
                    emit(ticket, header, frames)
                    require(header == wanted and np.array_equal(reference, frames), f"prefix diverged at {i}/{n}")
                    totals["verified_prefix_receipts"] += 1
                initial = np.array(stage["reference"], dtype=np.uint8).reshape(stage["extent"], order="F")
                require(np.array_equal(initial, frames[-1]), "different origin")
                level = header["levels_completed"]
                for n, forecast in enumerate(plan["forecasts"], 1):
                    cmd = forecast["command"]
                    require(1 <= cmd[0] <= 6 and sorted(stage["menu"]) == sorted(header["available_actions"]),
                            "unavailable command or changed menu")
                    ticket = dict(batch=batch, trial=i, side="test", step=n)
                    record("dispatch", **ticket, command=cmd)
                    header, frames = issue(env, cmd, totals, "test")
                    emit(ticket, header, frames)
                    if header["levels_completed"] != level or header["full_reset"] or header["state"] != "NOT_FINISHED":
                        break
                record("close", batch=batch, trial=i, issued=n, after=header["levels_completed"])
                log.flush()
                require(n == len(plan["forecasts"]), "early termination of frozen path")
                if (i+1) % 40 == 0:
                    print(batch, i+1, dict(totals), flush=True)
            counts[batch] = dict(totals)
            print("complete", batch, dict(totals), flush=True)
        record("finish", counts=counts, samples=len(samples))
    require(digest(args.plans) == seal and digest(args.forecast) == frozen["forecast"]
            and digest(args.capture) == frozen["capture"], "input changed during execution")
    save(root/"finish.json", dict(provenance, counts=counts, samples=len(samples), ledger=digest(ledger),
                                  elapsed_ns=time.perf_counter_ns()-start))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("capture", "forecast", "bundle", "plans", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--solver-commit", help="Declared solver build of the submitted data, recorded for attribution")
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[2])
    arguments = parser.parse_args()
    sys.path[:0] = [str(arguments.project), str(arguments.project/"python/src")]
    from tddesc_tools.resource_watch import watch_resources
    arguments.output.mkdir(parents=True, exist_ok=False)
    with watch_resources(arguments.output, os.getpid(), "inverse-sdk"):
        run(arguments)
