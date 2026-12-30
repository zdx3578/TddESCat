"""Receipt-aligned timings for the real solver. Read-only, including retries and incomplete spans."""
from collections import Counter, defaultdict
import json
from math import ceil
from statistics import median

from scripts.v21_common_actions import require


def distribution(samples):
    # Same units and nearest-rank p95 as the native CAP timing experiment.
    values = sorted(samples)
    if not values:
        return None
    n = len(values)
    return dict(count=n, seconds=sum(values)/1e9, mean_ms=sum(values)/n/1e6, median_ms=median(values)/1e6,
                p95_ms=values[ceil(.95*n)-1]/1e6, max_ms=values[-1]/1e6)


ARBITRATION_PHASES = ("interventions", "common", "operator_probes", "experiments", "circuit",
                      "relation", "policy", "endpoint", "comparison", "observations",
                      "frontier", "spatial_controls", "constructions", "windows", "effect_invention",
                      "global_vote", "attachment")
METRICS = ("wall_ns", "compile_ns", "recompile_ns", "gc_ns", "allocated_bytes",
           "owner_lock_ns", "owner_wait_read_ns", "missing_wait_reports")


def arbitration_interval(prior, current):
    version = prior.get("arbitration_version")
    clock = current.get("arbitration")
    if version is None and clock is None:
        return None
    require(type(version) is int and version == 1 and prior["stage"] == "arbitration"
            and isinstance(clock, dict) and clock["start_ns"] == prior["monotonic_ns"],
            "Unbound arbitration timing")
    phases = clock["phases"]
    complete = current["stage"] == "prediction"
    require(clock["complete"] is complete and 0 < len(phases) <= len(ARBITRATION_PHASES)
            and (not complete or len(phases) == len(ARBITRATION_PHASES)), "Missing arbitration phases")
    start = clock["start_ns"]
    for name, phase in zip(ARBITRATION_PHASES, phases):
        require(name == phase["phase"] and all(type(phase[k]) is int and phase[k] >= 0 for k in METRICS)
                and type(phase["end_ns"]) is int and phase["end_ns"] == start + phase["wall_ns"],
                "Invalid arbitration phase")
        start = phase["end_ns"]
    require(start == current["monotonic_ns"], "Dropped arbitration tail")
    return clock


DESIGN_METRICS = ("designs", "distinct_designs", "draws", "requested_draws", "requested_outcomes",
                  "batch_groups", "design_bindings", "evaluated_masses", "circuit_calls", "draw_updates")


DESIGN_FIELDS = frozenset((*DESIGN_METRICS, "design_reports", "invalid_design_reports"))
MASS_METRICS = ("mass_calls", "mass_blocks", "mass_values", "mass_padding")
MASS_FIELDS = frozenset((*MASS_METRICS, "mass_reports"))


def design_cost(calls):
    """Query time may overlap another worker or the main task."""
    total = Counter()
    for row in calls:
        counts = row["counts"]
        if row["operation"] != "query_circuit":
            require(DESIGN_FIELDS.isdisjoint(counts) and MASS_FIELDS.isdisjoint(counts),
                    "Design costs on another operation")
            continue
        require("invalid_design_reports" not in counts and type(counts.get("calls")) is int
                and counts["calls"] > 0, "Malformed design cost")
        n = counts.get("design_reports", 0)
        require(type(n) is int and 0 <= n <= counts["calls"] and (n or DESIGN_FIELDS.isdisjoint(counts)),
                "Invalid number of design reports")
        total.update(query_calls=counts["calls"], batched=n, other_or_unmeasured=counts["calls"]-n,
                     service_ns=counts.get("service_ns", 0), service_reports=counts.get("service_reports", 0))
        if n:
            require(all(type(counts.get(k)) is int and counts[k] >= 0 for k in DESIGN_METRICS)
                    and n <= counts["batch_groups"] <= counts["distinct_designs"] <= counts["designs"]
                    and counts["draw_updates"] <= counts["requested_draws"] <= counts["requested_outcomes"]
                    and counts["circuit_calls"] <= counts["evaluated_masses"] <= counts["design_bindings"],
                    "Inconsistent circuit work")
            total.update({k: counts[k] for k in DESIGN_METRICS})
        if not MASS_FIELDS.isdisjoint(counts):
            require(all(type(counts.get(k)) is int and counts[k] >= 0 for k in MASS_FIELDS)
                    and max(n, 1) <= counts["mass_reports"] <= counts["calls"],
                    "Incomplete frozen circuit work")
            calls, blocks, values, padding = (counts[k] for k in MASS_METRICS)
            require(blocks <= calls <= values and padding <= 127 * blocks
                    and values + padding == calls + 127 * blocks, "Inconsistent frozen circuit work")
            if n:
                require(calls >= counts["circuit_calls"] and values >= counts["evaluated_masses"]
                        and (n < counts["mass_reports"] or
                             (calls == counts["circuit_calls"] and values == counts["evaluated_masses"])),
                        "Physical circuit work differs from the issued batch")
            total.update({k: counts[k] for k in MASS_FIELDS})
    return total


def measure(records):
    intervals, open_spans, generations = [], [], set()
    prior = None
    for r in records:
        generation = r["generation"]
        if prior is None or generation != prior["generation"]:
            require(generation not in generations and r["sequence"] == 1 and r["previous_ns"] is None,
                    "Crossed execution generation")
            if prior is not None:
                open_spans.append((prior["generation"], prior["command"], prior["stage"]))
            generations.add(generation)
        else:
            dt = r["monotonic_ns"]-prior["monotonic_ns"]
            require(dt >= 0 and r["previous_ns"] == dt and r["sequence"] == prior["sequence"]+1,
                    "Non-contiguous stage trace")
            # The new boundary may name another command. Its elapsed time
            # and work belong to the previous command, including tail work.
            item = dict(elapsed_ns=dt, **{k: prior[k] for k in ("generation", "sequence", "command", "stage")})
            design = design_cost(r.get("calls", ()))
            if design:
                item["design"] = design
            arbitration = arbitration_interval(prior, r)
            if arbitration:
                item["arbitration"] = arbitration
            settlement = r.get("settlement")
            if settlement:
                phases = settlement["phases"]
                require(settlement["start_ns"] == prior["monotonic_ns"] and prior["stage"] == "settle_queries"
                        and sum(p["wall_ns"] for p in phases) == dt, "Dropped or overlapping query phases")
                item["settlement"] = {k: sum(p[k] for p in phases)
                                      for k in ("compile_ns", "recompile_ns", "gc_ns", "allocated_bytes",
                                                "owner_lock_ns", "owner_wait_read_ns", "missing_wait_reports")}
            for k, group in r["reuse"].items():
                require(group["requests"] == group["first"]+group["same"]+group["unbound"]
                        and group["same"] == group["eligible"]+group["unlicensed"]
                        and group["eligible"] == group["reused"]+group["compared"]+group["declined"]
                        and group["executions"] == group["requests"]-group["reused"],
                        "Unbalanced reuse for "+k)
            for field in ("counters", "reuse"):
                if r[field]:
                    item[field] = r[field]
            intervals.append(item)
        prior = r
    if prior is not None:
        open_spans.append((prior["generation"], prior["command"], prior["stage"]))
    return intervals, open_spans


def timing(public, commands, *, partial=False):
    with (public/"learning/execution.jsonl").open() as src:
        lines, gaps = measure(map(json.loads, src))
    paid = set(commands)
    require(len(paid) == len(commands), "Duplicate charged command")
    rows = defaultdict(Counter)
    overall = Counter()
    calls = Counter()
    totals = Counter()
    circuits = Counter()
    samples = defaultdict(list)
    rounds = defaultdict(Counter)
    for line in lines:
        cmd, stage, amount = line["command"], line["stage"], line["elapsed_ns"]
        if stage == "public_roundtrip":
            calls[cmd] += 1
        if cmd not in paid:
            overall["outside_completed_commands"] += amount
            continue
        overall[stage] += amount
        rows[cmd][stage] += amount
        totals.update(line.get("settlement", {}))
        circuits.update(line.get("design", {}))
        for phase in line.get("arbitration", {}).get("phases", ()):
            rounds[phase["phase"]].update({k: phase[k] for k in METRICS})
    incomplete = [c for c in commands if calls[c] != 1 or "persist_check" not in rows[c]]
    require(partial or not incomplete, "Missing or repeated roundtrip or settlement")
    for cmd in commands:
        for k, value in rows[cmd].items():
            samples[k].append(value)
    series = [sum(rows[c].values()) for c in commands]
    return dict(ledger=lines, unmeasured_tail=gaps, missing_or_repeated=incomplete,
                unmatched_calls={k: n for k, n in calls.items() if k not in paid},
                by_stage={k: distribution(v) for k, v in samples.items()}, total_ns=overall,
                circuit_subset=circuits, arbitration_subset=rounds, settlement_subset=totals, first=distribution(series[:1]), later=distribution(series[1:]),
                per_command={c: rows[c] for c in commands})
