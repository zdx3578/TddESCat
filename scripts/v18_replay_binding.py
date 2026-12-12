"""Attach a physical replay to exactly one controller at the observed common cut."""

from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median

from scripts.v14_public_prefix import expand_effect_question_lists, prefix_identity, public_blob, read_public_file
from tests.bench.v14_computation_process import digest, insist


ARMS = ("B00", "B10", "B01", "B11")
AXES = ("set", "attribute", "condition", "object", "mechanism", "time")
FEEDBACK_FIELDS = ("event_ref", "action", "read_events", "expected", "actual", "definition_refs",
                   "effect_query_checks", "assessments", "revisions", "public_relation_feedback",
                   "program", "effect_comparison", "repeat_confirmation", "coverage")


def matched_side(prefix, build, sides):
    matches = [side for side, (cut, expected) in sides.items() if cut == prefix and expected == build]
    insist(prefix and build and len(matches) == 1, "replay_does_not_match_one_prefix_and_build")
    return matches[0]


def verified_equivalence(equivalent, frozen, stable):
    return equivalent is True and frozen is True and stable is True


def _duration(value):
    insist(type(value) in (float, int) and math.isfinite(value) and value >= 0, "invalid_replay_duration")
    return value


def measured_costs(costs, rows, elapsed):
    """Older captures lack a separately recorded outer timer."""
    cold, *warm = rows
    insist(warm and cold["phase"] == "cold" and all(row["phase"] == "warm" for row in warm),
           "missing_or_unordered_temperature_samples")
    rss = costs["peak_rss_kib"]
    insist(type(rss) is int and rss > 0, "invalid_replay_rss")
    for row in rows:
        insist(isinstance(row["metrics"], dict) and row["metrics"], "missing_stage_metrics")
        for stage in row["metrics"].values():
            insist(stage["seconds"] and len(stage["seconds"]) == len(stage["gc"]) == len(stage["bytes"]),
                   "incomplete_stage_metrics")
            for seconds, gc, allocated in zip(stage["seconds"], stage["gc"], stage["bytes"]):
                _duration(seconds)
                _duration(gc)
                insist(type(allocated) is int and allocated >= 0, "invalid_stage_allocation")
    return dict(cold_and_warm_process_seconds=None if elapsed is None else _duration(elapsed),
                cpu_seconds=_duration(_duration(costs["user_seconds"]) + _duration(costs["system_seconds"])),
                process_wall_seconds=_duration(costs["wall_seconds"]), peak_rss_kib=rss,
                cold_julia_seconds=_duration(cold["elapsed"]),
                cold_process_to_first_replay=_duration(cold["cold_start_to_complete"]),
                warm_median_seconds=_duration(median(_duration(row["elapsed"]) for row in warm)),
                stage_metrics={row["phase"]: row["metrics"] for row in (cold, warm[-1])})


def summarize_arm(data, elapsed):
    """Derive every reported cost and workload identifier from the arm itself."""
    cold = data["rows"][0]
    return dict(**measured_costs(data["native_cost"], data["rows"], elapsed),
                input=cold["input_sha256"], workload=cold["workload_sha256"], controller=cold["consumer_sha256"],
                replayed_decisions=len(cold["consumers"]),
                semantics=cold["semantics_sha256"], queries=cold["queries"], work=cold["work"])


def _check_source(directory, manifest):
    """Rehash the archived tree. Never open paths supplied inside the external report."""
    source = directory / "replay-source"
    verifier = Path("tests/julia/v14_public_replay.jl")
    paths = [Path(name) for name in ("config/runtime.local.toml", "config/toolchains.toml",
             "config/circuit-posterior.toml", "julia/TddESCat/Project.toml", "julia/TddESCat/Manifest.toml")]
    paths.append(verifier)
    for folder, pattern in (("julia/TddESCat/src", "*"), ("third_party/symbolic-planners", "*"),
                            ("python/compute/src/tddesc_compute", "*.py")):
        target = source
        for part in ("", *Path(folder).parts):
            target /= part
            insist(not target.is_symlink(), "redirected_replay_source")
        paths.extend(p.relative_to(source) for p in (source / folder).rglob(pattern)
                     if p.is_file() and ".git" not in p.relative_to(source).parts)
    tree = sha256()
    for name in sorted(paths):
        checksum = read_public_file(source, name, digest=True)[0]
        if name == verifier:
            insist(checksum == manifest["verifier_sha256"], "changed_replay_verifier")
        elif str(name) == "julia/TddESCat/Manifest.toml":
            insist(checksum == manifest["build"]["locks"][str(name)], "changed_julia_lock")
        elif str(name) == "config/circuit-posterior.toml":
            insist(checksum == manifest["build"]["circuit_posterior_sha256"], "changed_replay_profile")
        tree.update(str(name).encode() + b"\0" + bytes.fromhex(checksum))
    insist(tree.hexdigest() == manifest["actual_replay_source_sha256"], "changed_frozen_replay_source")


def _events(arm, shared):
    selected = []
    for row in arm["receipts"][:shared]:
        raw = read_public_file(arm["public"], f"events/{row['event']}.json")[0]
        insist(sha256(raw).hexdigest() == row["descriptor_sha256"], "changed_public_prefix")
        selected.append(json.loads(raw))
    insist(len(selected) == shared and any(e["action"]["id"] for e in selected), "no_shared_ordinary_action")
    return selected


def _consumers(public, selected):
    from tests.bench.check_real_public import frozen_public_experiment

    result = []
    for previous, event in zip(selected, selected[1:]):
        if not event["action"]["id"]:
            continue
        command = event["command_ref"]
        check = json.loads(read_public_file(public, f"checks/{command}.json")[0])
        data = read_public_file(public, f"decisions/{command}.json")[0]
        insist(sha256(data).hexdigest() == event["dispatch"]["decision_sha256"], "changed_frozen_decision")
        decision = expand_effect_question_lists(public, json.loads(data))
        before = json.loads(public_blob(public, previous["response_blob"]))
        insist(frozen_public_experiment(decision, event, before, check, exploration_only=False),
               "unverified_frozen_arbitration")
        result.append(dict(event=event["event_id"], command=command, fields={k: check[k] for k in FEEDBACK_FIELDS}))
    return result


def _check_requests(row, events):
    """A replay has one materialization per ordinary event and two answers per binding."""
    from scripts.v14_public_replay import independent_reference

    inputs = iter(row["inputs"])
    ordinary = [e for e in events if e["action"]["id"]]
    count = 0
    for event, group in zip(ordinary, row["requests"], strict=True):
        ref = event["event_id"]
        requests = group["requests"]
        insist(group["event"] == ref and group["candidates"] == len(requests)
               and group["unbound"] is (not requests), "incomplete_or_reordered_requests")
        for query in requests:
            source = next(inputs)
            insist(source["event"] == ref == source["bindings"]["intervention"]
                   and source["reads"] == [event["before_ref"], ref] and source["measures"] == query
                   and tuple(q["axis"] for q in query) == AXES, "unbound_order_inputs")
            count += 1
    insist(count == len(row["inputs"]) == row["candidates"]
           and row["queries"] == len(row["proofs"]) == 2 * count, "unexpected_replay_workload")
    independent_reference(row)


def logical_signature(row):
    fields = (("receipts", "input"), ("requests", "workload"), ("proofs", "semantics"), ("consumers", "consumer"))
    signature = [digest(row["inputs"])]
    for material, label in fields:
        computed = digest(row[material])
        insist(computed == row[label + "_sha256"], "changed_replay_" + material)
        signature.append(computed)
    return tuple(signature)


def _bound_report(path, arms, pair):
    insist(pair["scope"] == "sealed_bounded_prefix", "unsealed_comparison_prefix")
    directory = path.parent
    report = json.loads(read_public_file(directory, path.name)[0])
    metadata = json.loads(read_public_file(directory, "manifest.json")[0])
    insist(verified_equivalence(report["H1_workload_equivalence"], report["frozen_build"],
                                report["integration_tree_stable"]), "unsuccessful_or_unstable_replay")
    insist(all(report[k] == v for k, v in metadata.items()) and metadata["threads"] == 1
           and set(report["arms"]) == set(ARMS), "inconsistent_replay_manifest")
    controller = report["production_feedback_and_frozen_arbitration"]
    repeats = metadata["warm_repeats"]
    insist(type(repeats) is int and repeats >= 1 and type(controller) is bool, "invalid_replay_mode")
    measurements = None
    if "binding_version" in metadata or "binding_version" in report:
        insist(metadata["binding_version"] == 1 and metadata["controller"] is controller, "unknown_binding")
        timers = read_public_file(directory, "measurements.json")[0]
        insist(sha256(timers).hexdigest() == report["measurements_sha256"], "changed_replay_measurements")
        measurements = json.loads(timers)
        insist(set(measurements) == set(ARMS), "missing_replay_measurements")

    events = {name: _events(arm, pair["shared"]) for name, arm in arms.items()}
    cuts = {name: (prefix_identity(events[name]), arm["summary"]["build"]["launch_build"])
            for name, arm in arms.items()}
    costs, signature = {}, None
    for name in ARMS:
        raw = read_public_file(directory, name + ".json")[0]
        elapsed = None
        if measurements is not None:
            insist(sha256(raw).hexdigest() == measurements[name]["sha256"], "changed_replay_arm")
            elapsed = _duration(measurements[name]["elapsed_seconds"])
        data = json.loads(raw)
        del raw
        if signature is None:
            prefix = data["public_prefix_sha256"]
            side = matched_side(prefix, metadata["build"], cuts)
            if measurements is not None:
                insist(metadata["public_prefix_sha256"] == prefix, "changed_capture_cut")
            _check_source(directory, metadata)
            selected = events[side]
            receipts = [dict(event=e["event_id"], before=e["before_ref"], blob=e["response_blob"]) for e in selected]
            expected = _consumers(arms[side]["public"], selected) if controller else []
        insist(data["arm"] == name and data["indexed"] is (name[1] == "1")
               and data["compressed"] is (name[2] == "1") and data["threads"] == 1
               and data["source_sha256"] == metadata["actual_replay_source_sha256"]
               and data["public_prefix_sha256"] == prefix and len(data["rows"]) == repeats + 1,
               "inconsistent_physical_replay")
        for row in data["rows"]:
            current = logical_signature(row)
            if signature is None:
                insist(row["receipts"] == receipts and row["consumers"] == expected, "unrelated_replay_readings")
                _check_requests(row, selected)
                insist(row["queries"] > 0 or expected, "unexercised_replay")
                signature = current
            insist(current == signature and row["queries"] == len(row["proofs"])
                   and row["candidates"] == len(row["inputs"]), "unequal_replay_workloads")
        costs[name] = summarize_arm(data, elapsed)
        insist(all(report["arms"][name][k] == v for k, v in costs[name].items() if v is not None),
               "changed_replay_cost_or_summary")
    binding = dict(status="verified", side=side, shared=pair["shared"], public_prefix_sha256=prefix,
                   scope="association_and_frozen_controller" if controller else "association_only",
                   outer_process_timer=measurements is not None)
    return binding, costs


def bound_replay(path, arms, pair):
    """An external report cannot establish equivalence between the two controllers."""
    if path is None:
        return dict(status="not_supplied"), None, None
    try:
        binding, costs = _bound_report(path, arms, pair)
    except (ValueError, OSError, AssertionError, AttributeError, TypeError, KeyError, IndexError,
            StopIteration, OverflowError, RecursionError) as exc:
        return dict(status="unknown", reason=str(exc) or type(exc).__name__), None, None
    return binding, True, costs
