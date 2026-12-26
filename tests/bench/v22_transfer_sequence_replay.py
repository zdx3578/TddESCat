"""Replay *actual* archived dispatches through the directed forecast and its ablations."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]

from scripts.v21_capture_identity import file_digest
from tddesc_tools.resource_watch import watch_resources
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from tests.bench.v22_response_audit import EXPERIMENT, records
from tests.bench.v22_transfer_audit import continuous, digest, require
from tests.bench.v22_transfer_receipts import score
from tests.bench.v22_transfer_sequence_history import check


def materialize(stream, target):
    prior = None
    for i, issue in enumerate(stream):
        cmd = issue["value"].get("action", [0, -1, -1])
        current = dict(command=cmd)
        if cmd[0]:
            # These older logs omit all visibility and hold-site certificates.
            # Only the observed composition and the whole-command veto apply.
            decision = issue["value"]["decision"]
            current.update(primary=dict(base=decision["composed"], empty=decision["held"], removed=[],
                                        bindings=[], held=[], exterior=False, visible=None, axes=[], heading=None))
        target.write(json.dumps(current, separators=(",", ":"))+"\n")
        receipt = next(stream)["value"]
        require(next(stream)["kind"] == "settlement", "missing historical payment")
        after = dict(event=str(i), frame=receipt["frame"][-1], level=receipt["levels_completed"],
                     continuous=continuous(prior, receipt, cmd))
        target.write(json.dumps(after, separators=(",", ":"))+"\n")
        prior = receipt


def verify(path, replayed, row):
    expected = defaultdict(list)
    for t in row["trials"]:
        expected[t["before"]].append(t)
    total = Counter()
    frame = before = None
    trial = 0
    require(len(replayed["sealed"]) == len(replayed["cold"]) == row["counts"]["actions"],
            "incomplete directed replay")
    with path.open() as stream:
        for raw in stream:
            q = json.loads(raw)
            if "primary" in q:
                primary = q["primary"]
                outcome = replayed["sealed"][trial]
                actual = outcome["issued"]
                cold = replayed["cold"][trial]["issued"]
                trial += 1
                base = set(map(tuple, primary["base"]))
                for proof in (actual, cold):
                    require(proof["before"] == before and proof["command"] == q["command"] and
                            proof["prior"] == digest(sorted(base)), "altered original prediction")
                require(not (cold["archived"] or cold["extra"] or cold["items"] or
                             any("kind" in t for t in cold["trials"])), "withdrawal failed")
                fresh = [t for t in actual["trials"] if t.get("kind") == "continuation"]
                claims = expected.pop(before, [])
                require(digest(fresh) == digest([q["trial"] for q in claims]), "source reconstruction differs")
                ordinary = set(map(tuple, outcome["ordinary"]))
                novel = {tuple(e) for q in claims for e in q["writes"]} - (base | ordinary)
                require(set(map(tuple, actual["extra"])) == ordinary | novel, "wrong marginal contribution")
                if fresh:
                    total["preserved"] += len(base)
            result = json.loads(next(stream))
            image = np.asarray(result["frame"], np.uint8)
            if "primary" in q:
                subtotal, _, _ = score(actual, frame, image, result["continuous"], outcome["paid"])
                total.update(subtotal)
            frame, before = image, result["event"]
    require(not expected and trial == row["counts"]["actions"], "missing directed decision")
    return total


def run(output):
    output.mkdir(exist_ok=False)
    direct = output/"independent"
    report = check(direct)
    rows = json.loads((direct/"rows.json").read_bytes())
    book = EXPERIMENT/"final"
    captures = json.loads((book/"summary.json").read_bytes())["captures"]
    runtime = runtime_paths(ROOT)
    compared = {}
    for row in rows:
        if not row["counts"].get("after_transition"):
            continue
        game = row["game"]
        path, result = output/(game+".jsonl"), output/(game+".json")
        with path.open("x") as target:
            materialize(records(book/"public"/(game+".jsonl.gz"), captures[game]), target)
        frozen = file_digest(path)
        command = julia_command(ROOT, runtime, "-O0", "--compile=min", "--compiled-modules=existing",
                                str(Path(__file__).with_suffix(".jl")), str(path), str(result))
        with (output/(game+".log")).open("xb") as log:
            with subprocess.Popen(command, cwd=ROOT, env=julia_environment(runtime), stdout=log,
                                  stderr=subprocess.STDOUT) as proc:
                with watch_resources(output, proc.pid, "transfer-sequence"):
                    require(proc.wait() == 0, "native projected replay failed")
        require(file_digest(path) == frozen, "changed replay input")
        counts = verify(path, json.loads(result.read_bytes()), row)
        compared[game] = dict(input=frozen, output=file_digest(result), counts=counts, command=command)
    require(compared, "archive lacks a level transition")
    summary = dict(historical=True, source=report["source"], route="original", control_credit=0, compared=compared)
    (output/"summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    return summary


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(json.dumps(run(parser.parse_args().output.resolve())))
