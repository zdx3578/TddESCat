"""Compare exact association queries on one full recorded public prefix."""

import argparse
import hashlib
import json
import os
import platform
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    source = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(source / "python/src"), str(source)]

from tddesc_tools.run import runtime_paths, write_json
from tddesc_tools.isolation import check_launch_access, run_native_solver
from tddesc_tools.storage import record_disk_usage
from scripts.v14_public_prefix import expand_effect_question_lists, frozen_replay_tree, prefix_identity
from scripts.v18_replay_binding import ARMS, summarize_arm, verified_equivalence
from tddesc_tools.suite import learning_build_identity
from tests.bench.check_real_public import frozen_public_experiment
from tests.bench.measurement_audit import receipts


def independent_reference(record):
    """Enumerate the finite recorded bindings and upper/lower order domains."""
    accumulated = []
    by_event = {}
    for source in record["inputs"]:
        by_event.setdefault(source["event"], []).append(source)
    outputs = iter(record["proofs"])

    def classify(left, right):
        def inside(a, b):
            return a == b[:len(a)] if left["axis"] == "time" else set(a).issubset(b)
        low, high = left["known"], right["possible"]
        if high is not None and not inside(low, high):
            return "false"
        if left["axis"] == "time":
            common = min(len(low), len(right["known"]))
            if low[:common] != right["known"][:common]:
                return "false"
        return "true" if left["possible"] is not None and inside(left["possible"], right["known"]) else "unknown"

    def keys(rows):
        return {tuple(sorted(row.items())) for row in rows}

    for issued in record["requests"]:
        accumulated.extend(by_event.get(issued["event"], []))
        for request in issued["requests"]:
            answer, possible, reads = [], [], set()
            for s in accumulated:
                labels = []
                for ask, item in zip(request, s["measures"], strict=True):
                    if (ask["axis"], ask["domain"]) != (item["axis"], item["domain"]):
                        labels.append("false")
                        continue
                    truth = classify(ask, item)
                    if truth != "false":
                        reads.update(s["reads"])
                    labels.append(truth)
                if "false" not in labels:
                    (answer if "unknown" not in labels else possible).append(s["bindings"])
            for repeated in (False, True):
                output = next(outputs)
                checked = output["verdict"]
                if (output["event"] != issued["event"] or output["repeated"] is not repeated
                        or checked["status"] != "completed" or checked["complete"] is not False
                        or keys(checked["rows"]) != keys(answer)
                        or keys(checked["unknown"]) != keys(possible) - keys(answer)
                        or set(checked["reads"]) != reads
                        or set(map(tuple, checked["missing"])) != {(q["axis"], q["domain"]) for q in request}):
                    raise ValueError("Replay differs from independent finite order enumeration")
    if next(outputs, None) is not None:
        raise ValueError("Unexpected extra replay answers")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--warm-repeats", type=int, default=2)
    parser.add_argument("--cpu", type=int)
    parser.add_argument("--native-source", type=Path, help="original native session for a frozen prefix")
    parser.add_argument("--solver-root", type=Path, help="fixed controller checkout; the independent verifier is pinned separately")
    parser.add_argument("--controller", action="store_true", help="replay the production receipt reducer and each actual control choice")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with record_disk_usage(out):
        if not hasattr(os, "sched_getaffinity"):
            raise RuntimeError("Paired replay requires native CPU affinity on the measurement host")
        cpus = sorted(os.sched_getaffinity(0))
        cpu = cpus[0] if args.cpu is None else args.cpu
        if cpu not in cpus or args.warm_repeats < 1:
            parser.error("invalid CPU or number of warm repetitions")
        return run_replay(args, out, cpu)


def run_replay(args, out, cpu):
    verifier = Path(__file__).resolve().parents[1]
    root = (args.solver_root or verifier).resolve()
    public = args.public.resolve()
    runtime = runtime_paths(root)
    original = (args.native_source or public).resolve()
    helper = verifier / "scripts/v14_public_prefix.py"
    check_launch_access(root, runtime, original, trusted_paths=(helper, verifier / "tests/julia/v14_public_replay.jl"))
    build = learning_build_identity(root, runtime)
    script = verifier / "tests/julia/v14_public_replay.jl"
    _, digest, unchanged = frozen_replay_tree(root, out, verifier=script)
    manifest = {"source": str(public), "controller_root":str(root), "verifier_sha256":hashlib.sha256(script.read_bytes()).hexdigest(), "actual_replay_source_sha256": digest, "cpu": cpu, "system": platform.platform(), "build": build,
                "threads": 1, "warm_repeats": args.warm_repeats, "writable_depot": "one native replay process",
                "scope": "verified-public-receipts-and-six-axis-association-queries"}
    samples = receipts(public)
    if not samples:
        raise ValueError("Replay requires confirmed original public receipts")
    prefix = prefix_identity([event for event, response in samples.values()])
    count = sum(bool(event["action"]["id"]) for event, response in samples.values())
    manifest.update(binding_version=1, public_prefix_sha256=prefix, controller=args.controller)
    write_json(out / "manifest.json", manifest)

    if args.controller and json.loads((public / "supervision.json").read_bytes())["learning_build"] != build:
        raise ValueError("Controller replay build differs from original supervision")
    results = {}
    measurements = {}
    for arm in ARMS:
        output = out / (arm + ".json")
        cmd = [runtime["python"]["executable"], "-I", "-B", "-S", str(helper), str(root), str(script),
               str(original), digest, prefix, str(count) if args.native_source else "full", arm,
               str(args.warm_repeats), str(cpu), runtime["julia"]["executable"],
               "controller" if args.controller else "association"]
        started = time.monotonic()
        with (out / (arm + ".log")).open("wb") as log, output.open("xb") as stream:
            run_native_solver(root, runtime, cmd, original, stdout=stream, stderr=log, check=True)
        elapsed = time.monotonic() - started
        raw = output.read_bytes()
        measurements[arm] = dict(sha256=hashlib.sha256(raw).hexdigest(), elapsed_seconds=elapsed)
        data = json.loads(raw)
        del raw
        if data["source_sha256"] != digest or data["arm"] != arm or data["public_prefix_sha256"] != prefix:
            raise ValueError("Native replay used a different source, workload or receipt prefix")
        cold, *warm = data["rows"]
        independent_reference(cold)
        if args.controller:
            ordinary = [(ev,obs) for ev,obs in samples.values() if ev["action"]["id"]]
            for (event, _), consumer in zip(ordinary, cold["consumers"], strict=True):
                assert consumer["event"] == event["event_id"] and consumer["command"] == event["command_ref"]
                fname = event["command_ref"] + ".json"
                feedback = json.loads((public / "checks" / fname).read_bytes())
                assert all(feedback[k] == value for k, value in consumer["fields"].items())
                before = samples[event["before_ref"]][1]
                decision = expand_effect_question_lists(
                    public, json.loads((public / "decisions" / fname).read_bytes())
                )
                assert frozen_public_experiment(decision, event, before, feedback, exploration_only=False)
            assert ordinary and all(row["consumer_sha256"] == cold["consumer_sha256"] for row in warm)
        results[arm] = summarize_arm(data, elapsed)
        assert all(row["input_sha256"] == cold["input_sha256"] and
                   row["workload_sha256"] == cold["workload_sha256"] and
                   row["semantics_sha256"] == cold["semantics_sha256"] for row in warm)
    comparable = all(len({r[k] for r in results.values()}) == 1 for k in ("input", "workload", "semantics", "queries", "controller"))
    fixed = unchanged()
    manifest["integration_tree_stable"] = learning_build_identity(root, runtime) == build
    write_json(out / "measurements.json", measurements)
    manifest["measurements_sha256"] = hashlib.sha256((out / "measurements.json").read_bytes()).hexdigest()
    for phase in ("cold_process_to_first_replay", "cold_julia_seconds", "warm_median_seconds"):
        b00, b10, b01, b11 = (results[k][phase] for k in ("B00", "B10", "B01", "B11"))
        manifest[phase] = dict(index_without_compression=b00-b10, index_with_compression=b01-b11,
                               compression_without_index=b00-b01, compression_with_index=b10-b11,
                               interaction=b00-b10-b01+b11)
    has_queries = results["B00"]["queries"] > 0
    exercised = has_queries or args.controller and results["B00"]["replayed_decisions"] > 0
    verified = verified_equivalence(comparable and exercised, fixed, manifest["integration_tree_stable"])
    status = {"H1_workload_equivalence": verified,
              "association_ablation": "exercised" if has_queries else "no_grounded_association_on_this_prefix",
              "independent_reference": "enumerated-witnesses-unknowns-and-open-domains",
              "production_feedback_and_frozen_arbitration": args.controller and all(r["replayed_decisions"] > 0 for r in results.values()), "frozen_build": fixed, "H2_end_to_end": "not_established_by_one_replay_scope",
              "H3_environment_control": "requires_independent_confirmed_interventions"}
    write_json(out / "comparison.json", {**manifest, **status, "arms": results})
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
