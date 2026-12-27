"""Incremental phase accounting for an independent reviewer. No solver-facing write API."""
from collections import Counter, defaultdict
import json
import os
import stat

from .decision_pressure import DecisionMonitor

DECISION_PRESSURE_VERSION = 1
COMPRESSION_REVIEW_VERSION = 1
REVIEW_CADENCE_VERSION = 1
REVIEW_DELIVERY_VERSION = 1
REVIEW_OUTCOMES_VERSION = 1
REUSE_ANALYSIS_VERSION = 1
REUSE_NODE_WITNESS_VERSION = 1
PROGRAM_SAMPLES_VERSION = 1

# Version 1 treated every counter as a construction. Retain it for replay of
# the original unversioned investigation records only.
INVESTIGATIONS_VERSION = 2
BRIDGE_PROFILE_VERSION = 2
SETTLEMENT_PROFILE_VERSION = 1
SETTLEMENT_PHASES = (
    "source_setup", "effect_queries", "effect_dependencies", "relation_observation",
    "construction_consumers", "transition_frontier", "history", "response_learning", "program_feedback",
    "trial_archive", "output_observations", "observed_conditions", "output_construction",
    "certificate_publication", "revision_evidence", "control_and_service", "verdict",
)
SETTLEMENT_METRICS = (
    "wall_ns", "compile_ns", "recompile_ns", "gc_ns", "allocated_bytes", "owner_lock_ns",
    "owner_wait_read_ns", "missing_wait_reports",
)
BRIDGE_COMPONENTS = ("lock", "encode", "write", "wait_read", "decode", "validate", "caller_ns", "service_ns")


def bridge_group(previous, call):
    """A completed batch belongs to the interval just closed, even at a command switch."""
    counts = call["counts"]
    calls, reports = counts.get("calls", 0), counts.get("service_reports", 0)
    if (any(type(value) is not int or value < 0 for value in counts.values()) or not calls
            or reports > calls or ("service_ns" in counts) != bool(reports)):
        raise ValueError("Invalid bridge timing or coverage")
    # Asynchronous work may start in an earlier interval. Worker service,
    # read wait and caller time overlap. They are never added to stage time.
    return dict(generation=previous["generation"], command=previous["command"],
                sequence=previous["sequence"], completion_stage=previous["stage"],
                worker=call["worker"], operation=call["operation"], status=call["status"],
                calls=calls, service_reports=reports, missing_service_reports=calls-reports,
                measurements={k:counts[k] for k in BRIDGE_COMPONENTS if k in counts})


def bridge_profile(groups, *, incomplete=False):
    calls = sum(r["calls"] for r in groups)
    reports = sum(r["service_reports"] for r in groups)
    return dict(version=BRIDGE_PROFILE_VERSION, calls=calls, service_reports=reports,
                missing_service_reports=calls-reports,
                coverage="incomplete_trace" if incomplete else "no_opportunity" if not calls else "complete" if calls==reports else
                "partial" if reports else "unmeasured", groups=groups)


def settlement_interval(old, row):
    """Return one complete or interrupted interval, preserving the previous stage contract."""
    version = row.get("settlement_version")
    if "settlement_version" in row and (type(version) is not int or version != SETTLEMENT_PROFILE_VERSION):
        raise ValueError("Unknown settlement meter")
    if old is not None and old.get("settlement_version") != version:
        raise ValueError("Changed settlement meter")
    if not version or old is None or old["stage"] != "settle_queries":
        if "settlement" in row or (version and row["stage"] == "persist_check"):
            raise ValueError("Unexpected settlement breakdown")
        return None
    measurement = row.get("settlement")
    complete = row["stage"] == "persist_check"
    if (not isinstance(measurement, dict) or not isinstance(measurement.get("phases"), list)
            or measurement.get("complete") is not complete
            or (not complete and row["stage"] not in ("failed", "cancelled"))
            or type(measurement.get("start_ns")) is not int or measurement["start_ns"] != old["monotonic_ns"]
            or row["command"] != old["command"] or row["before"] != old["before"]):
        raise ValueError("Invalid settlement boundary")
    cursor = old["monotonic_ns"]
    phases = []
    waits = Counter()
    for item in measurement["phases"]:
        if (not isinstance(item, dict) or any(type(item.get(k)) is not int or item[k] < 0
                                              for k in (*SETTLEMENT_METRICS, "end_ns"))
                or item["end_ns"] - cursor != item["wall_ns"]
                or item["owner_lock_ns"] + item["owner_wait_read_ns"] > item["wall_ns"]):
            raise ValueError("Invalid settlement costs")
        cursor = item["end_ns"]
        phases.append(item.get("phase"))
        waits.update(lock=item["owner_lock_ns"], wait_read=item["owner_wait_read_ns"],
                     calls=item["missing_wait_reports"])
    if any(value > sum(c["counts"].get(key, 0) for c in row["calls"]) for key, value in waits.items()):
        raise ValueError("Owner waits exceed all bridge completions")
    # Frozen episodes skip construction, expansion and history learning.
    allowed = (SETTLEMENT_PHASES, SETTLEMENT_PHASES[:4] + SETTLEMENT_PHASES[7:])
    if (not phases or not any(tuple(phases) == (order if complete else order[:len(phases)]) for order in allowed)
            or cursor != row["monotonic_ns"] or cursor - old["monotonic_ns"] != row["previous_ns"]):
        raise ValueError("Settlement phases do not cover the parent interval")
    return measurement


def settlement_profile(records):
    """Non-additive process counters are always kept separate from the wall clock."""
    totals = defaultdict(Counter)
    complete = interrupted = 0
    for record in records:
        if record["complete"]:
            complete += 1
        else:
            interrupted += 1
        for phase in record["phases"]:
            totals[phase["phase"]].update({k: phase[k] for k in SETTLEMENT_METRICS})
    return dict(version=SETTLEMENT_PROFILE_VERSION, completed=complete, interrupted=interrupted,
                phases={k: dict(v) for k, v in sorted(totals.items())})


class PhaseReader:
    def __init__(self, public):
        self.path = public / "learning/execution.jsonl"
        self.offset = 0
        self.identity = None
        self.last = {}
        self.work = defaultdict(Counter)
        self.stages = defaultdict(Counter)
        self.waits = defaultdict(Counter)
        self.completed = defaultdict(list)
        self.settlements = defaultdict(list)
        self.commands = {}
        self.attempts = defaultdict(list)
        self.decisions = DecisionMonitor()
        self.observe_reuse = None

    def refresh(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            if self.identity:
                raise ValueError("Execution stream disappeared")
            return
        with os.fdopen(fd, "rb") as stream:
            st = os.fstat(fd)
            key = (st.st_dev, st.st_ino)
            if not stat.S_ISREG(st.st_mode) or self.identity not in (None, key) or st.st_size < self.offset:
                raise ValueError("Changed execution stream")
            self.identity = key
            stream.seek(self.offset)
            for line in stream:
                if not line.endswith(b"\n"):
                    break
                r = json.loads(line)
                if (type(r["monotonic_ns"]) is not int or r["monotonic_ns"] < 0
                        or type(r["sequence"]) is not int):
                    raise ValueError("Invalid stage clock")
                old = self.last.get(r["generation"])
                settlement = settlement_interval(old, r)
                if old is None:
                    if (r["sequence"] != 1 or r["stage"] != "startup" or r["previous_ns"] is not None
                            or r["calls"]):
                        raise ValueError("Missing process start")
                elif (r["sequence"] != old["sequence"] + 1 or old["stage"] in {"closed", "failed", "cancelled"}
                      or type(r["previous_ns"]) is not int or r["monotonic_ns"] - old["monotonic_ns"] != r["previous_ns"]
                      or r["previous_ns"] < 0):
                    raise ValueError("Broken stage accounting")
                else:
                    if self.observe_reuse:
                        self.observe_reuse(old, r)
                    self.decisions.observe(old, r)
                    request = (old["generation"], old["command"])
                    if settlement is not None:
                        self.settlements[request].append(settlement)
                    groups = [bridge_group(old, call) for call in r["calls"]]
                    if groups:
                        self.completed[request].extend(groups)
                    if request not in self.stages:
                        self.attempts[old["command"]].append(request)
                    self.commands[old["command"]] = request
                    self.stages[request][old["stage"]] += r["previous_ns"]
                    self.work[request].update(r["counters"])
                    for call in r["calls"]:
                        self.waits[request].update({k: v for k, v in call["counts"].items()
                                                   if k in ("lock", "wait_read", "service_ns", "caller_ns")})
                self.last[r["generation"]] = r
                self.offset += len(line)

    def window(self, commands):
        self.refresh()
        totals, work, bridge = Counter(), Counter(), Counter()
        missing, generations, groups, settlements = [], set(), [], []
        requested = set()
        for command in commands:
            if command in requested:
                raise ValueError("Duplicate command in an execution window")
            requested.add(command)
            if command not in self.commands:
                missing.append(command)
                continue
            # A restart may reuse a pending command. Physical work incurred
            # by each generation remains chargeable exactly once.
            for req in self.attempts[command]:
                generations.add(req[0])
                totals.update(self.stages[req])
                work.update(self.work[req])
                bridge.update(self.waits[req])
                groups.extend(self.completed.get(req, ()))
                settlements.extend(self.settlements.get(req, ()))
        return dict(exclusive_ns=dict(totals), work=dict(work), bridge_inclusive_ns=dict(bridge),
                    bridge_timing=bridge_profile(groups, incomplete=bool(missing)),
                    **({"settlement_timing": settlement_profile(settlements)} if settlements else {}),
                    missing_commands=missing, generations=sorted(generations))


def investigations(profile, settlements, review_cost_ns, *, version=INVESTIGATIONS_VERSION):
    """Pareto order actual work, preserving incomparable objectives and outstanding evidence."""
    if type(version) is not int or version not in (1, 2):
        raise ValueError("Unsupported investigation version")
    candidates = []
    def add(kind, source, elapsed, repeated):
        candidates.append(dict(kind=kind, source=source, observed_ns=elapsed, repeated=repeated,
                               disposition="inspect_only", saved_ns=None))

    # Wait and service are included in the caller. Never add them to the parent.
    for stage, elapsed in profile["exclusive_ns"].items():
        if elapsed:
            add("stage", stage, elapsed, 0)
    for phase, costs in profile.get("settlement_timing", {}).get("phases", {}).items():
        for family, metric in (("settlement", "wall_ns"), ("jit", "compile_ns"),
                               ("gc", "gc_ns"), ("worker_read", "owner_wait_read_ns"),
                               ("worker_lock", "owner_lock_ns")):
            if costs[metric]:
                add(family, phase, costs[metric], 0)
        if costs["allocated_bytes"]:
            add("allocation", phase, None, 0)
            candidates[-1]["allocated_bytes"] = costs["allocated_bytes"]
    for field, count in profile["work"].items():
        if not count:
            continue
        if version == 2:
            # Counters stay in the immutable profile. Averted work is not an
            # invocation and gives no measurement of time saved.
            # Root reads are a subset of numeric_read_requests. Reuse
            # consumes an existing result and cannot count as a new body.
            if field.endswith("_skipped") or field in ("joint_domains_without_witnesses",
                                                       "program_root_numeric_requests",
                                                       "program_root_rankings_reused"):
                continue
            if field in ("source_requests", "source_eligibility", "numeric_read_requests"):
                add("request", field, None, count)
                continue
        add("construction", field, None, count)
    if version == 2 and any("generation" in item for item in settlements):
        from .generation_diagnosis import pressure
        for label, count in pressure(settlements).items():
            # Never compare proof references with guards or action rows.
            add("generation_" + label, label, None, count)
    aliases = sum(row.get("aliases") or 0 for row in settlements)
    if aliases:
        add("representation", "declaration_aliases", None, aliases)
    if review_cost_ns:
        add("review", "independent_worker", review_cost_ns, 0)
    # Do not compare unlike units. Missing measurements are not zero.
    def magnitude(item):
        if "allocated_bytes" in item:
            return item["allocated_bytes"]
        return item["observed_ns"] if item["observed_ns"] is not None else item["repeated"]

    maxima = {}
    for item in candidates:
        family = item["kind"]
        score = magnitude(item)
        maxima[family] = max(maxima.get(family, score), score)
    return [c for c in candidates if magnitude(c) == maxima[c["kind"]]]
