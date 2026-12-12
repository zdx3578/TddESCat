"""Partition the first RESET-to-action interval using original file timestamps."""

from hashlib import sha256
import json
from math import isfinite
import re

from scripts.v14_public_prefix import check_event_names, read_public_file


STAGES = ("reset", "backends", "policy", "settled_manifest", "decision",
          "dispatch_manifest", "prediction", "action")
ONLINE_POINTS = ("invoke", "online", "recorded", "before_checkpoint", "settled")
COUNTERS = ("elapsed", "compile", "recompile", "gc")


def process_intervals(points):
    """Difference Julia's process counters without treating them as disjoint costs."""
    previous = None
    intervals = {}
    for key in ONLINE_POINTS:
        sample = points.get(key)
        if (type(sample) is not list or len(sample) != len(COUNTERS) or
                any(type(n) is not int or not 0 <= n < 2**64 for n in sample)):
            raise ValueError(f"invalid_process_sample:{key}")
        if previous is not None:
            delta = [b - a for a, b in zip(previous, sample)]
            if min(delta) < 0:
                raise ValueError(f"reversed_process_counter:{key}")
            intervals[key] = dict(zip(COUNTERS, delta))
        previous = sample
    return intervals


def partition_ns(times):
    """Strict order is needed even if the filesystem rounds two writes to the same tick."""
    result = {}
    for left, right in zip(STAGES, STAGES[1:]):
        for name in (left, right):
            if type(times.get(name)) is not int:
                raise ValueError(f"missing_timestamp:{name}")
        if times[right] <= times[left]:
            raise ValueError(f"unordered_timestamps:{left}:{right}")
        result[f"{left}_to_{right}"] = times[right] - times[left]
    return result


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _markers(public, first, command):
    markers = {}

    def read(path, name=None, digest=None):
        try:
            raw, stat = read_public_file(public, path)
        except FileNotFoundError:
            raise ValueError(f"missing_file:{path}") from None
        except (OSError, ValueError):
            raise ValueError(f"unreadable_file:{path}") from None
        if digest is not None:
            _require(sha256(raw).hexdigest() == digest, f"digest_mismatch:{path}")
        if name:
            markers[name] = dict(path=path, mtime_ns=stat.st_mtime_ns)
        return json.loads(raw)

    check_event_names(first)
    before, ref = first["before_ref"], first["event_id"]
    _require(before and first["command_ref"] == command == first["prediction_ref"]
             and first["completion"] == "confirmed" and first["action"]["id"] > 0
             and read(f"events/{ref}.json", "action") == first, "first_action_mismatch")
    reset = read(f"events/{before}.json", "reset")
    check_event_names(reset)
    seal = first["dispatch"]
    _require(seal["format"] == "public-action-dispatch/v1" and seal["decision_sha256"]
             and seal["prediction_sha256"], "missing_dispatch_seal")
    _require(reset["event_id"] == before and reset["completion"] == "confirmed"
             and reset["action"]["id"] == 0 and reset["before_ref"] is None
             and reset["sequence"] + 1 == first["sequence"]
             and reset["intervention_group"] == first["intervention_group"]
             and reset["response_blob"] == seal["before_response"], "initial_reset_mismatch")
    backends = read("learning/backends.json", "backends")
    _require(isinstance(backends, dict) and backends
             and all(isinstance(row, dict) and row.get("backend") for row in backends.values()),
             "backend_marker_mismatch")
    policy = read("effect-confirmations/policy.json", "policy")
    _require(policy["obligation"] == "public_response_or_history_distinction", "policy_marker_mismatch")

    # Journal slots can be superseded. Time only content-addressed objects whose
    # parent chain connects the original RESET to the ingestion of this action.
    def checkpoint(event, phase, name=None):
        slot = f"learning/cognitive-journal/{event['event_id']}-{phase}.json"
        digest = read(slot)["manifest"]
        _require(re.fullmatch(r"[0-9a-f]{64}", digest), f"invalid_manifest:{phase}")
        obj = read(f"blobs/{digest}", name, digest)
        _require(obj["changes"]["phase"] == phase and obj["event"] == event["event_id"]
                 and obj["sequence"] == event["sequence"] and obj["response"] == event["response_blob"],
                 f"checkpoint_mismatch:{phase}")
        return digest, obj

    root, settled = checkpoint(reset, "settled", "settled_manifest")
    dispatch_ref, dispatch = checkpoint(reset, "dispatch", "dispatch_manifest")
    _, ingestion = checkpoint(first, "source_semantics")
    work = ingestion["cognitive_progress"]["open"][ref]
    _require(settled["parent"] is None and dispatch["parent"] == root
             and ingestion["parent"] == dispatch_ref == work["dispatch"]
             and work["before"] == before and work["decision"] == seal["decision_sha256"],
             "non_unique_or_unrelated_dispatch")
    decision = read(f"decisions/{command}.json", "decision", seal["decision_sha256"])
    prediction = read(f"predictions/{command}.json", "prediction", seal["prediction_sha256"])
    _require(decision["before_ref"] == before and decision["command_id"] == command
             and prediction["created_before_command"]["command_id"] == command
             and decision["action"] == first["action"] == prediction["action"], "command_mismatch")
    session = read("learning/session.json")
    version = session.get("online_startup_version")
    profile = decision.get("online_startup")
    measurement = None
    if version is not None or profile is not None:
        try:
            _require(type(version) is int and version == 1 and isinstance(profile, dict) and
                     type(profile.get("version")) is int and profile["version"] == version and
                     profile.get("manifest") == root and type(session.get("native_online_precompile")) is bool,
                     "startup_measurement_not_bound")
            measurement = dict(status="reported", manifest=root,
                               native_online_precompile=session["native_online_precompile"],
                               intervals_ns=process_intervals(profile))
        except ValueError as exc:
            measurement = dict(status="unknown", reason=str(exc))
    return {name: markers[name] for name in STAGES}, measurement


def startup_costs(public, first_event, command, ready_seconds, transport_seconds):
    """Use mtime_ns for all additive costs. The monotonic timers can overlap them."""
    def annotation(value):
        return value if type(value) in (int, float) and isfinite(value) and value >= 0 else None

    report = dict(status="unknown", reason=None, total_ns=None, segments_ns=None, markers=None,
                  monotonic_seconds=dict(ready_to_decision=annotation(ready_seconds),
                                         submit_action=annotation(transport_seconds)))
    try:
        markers, profile = _markers(public, first_event, command)
        if profile is not None:
            report["process_counters"] = profile
        segments = partition_ns({name: row["mtime_ns"] for name, row in markers.items()})
    except (KeyError, TypeError, AttributeError, UnicodeError, json.JSONDecodeError) as exc:
        report["reason"] = f"invalid_original:{type(exc).__name__}"
    except ValueError as exc:
        report["reason"] = str(exc)
    else:
        report.update(status="measured", markers=markers, segments_ns=segments, total_ns=sum(segments.values()))
    return report
