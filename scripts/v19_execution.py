"""Read observational costs. World evidence and authorization never come from this stream."""
import json
from collections import Counter, defaultdict
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v22_timing import DESIGN_FIELDS, MASS_FIELDS, design_cost
from tddesc_tools.execution_pressure import settlement_interval, settlement_profile


def checkpoint_timings(public, rows, head):
    """Attach the child's completed publication to the exact parent, once."""
    pending = {item["manifest"]: item for r in rows for item in r["checkpoints"].values()}
    seen = set()
    while head and pending:
        if head in seen:
            raise ValueError("Repeated cognitive manifest")
        seen.add(head)
        node = json.loads(public_blob(public, head))
        parent = node.get("parent")
        timing = node.get("parent_timing")
        if timing:
            if not parent or timing["manifest"] != parent:
                raise ValueError("Checkpoint timing has a different parent")
            item = pending.pop(parent, None)
            if item is not None:
                fields = dict(reported_before_publication_ns=timing["total_before_publication_ns"],
                              reported_stages_ns=timing["stages_ns"],
                              publish_and_sync_ns=timing.get("publish_and_sync_ns"))
                if any(type(v) is not int or v < 0 for v in
                       [fields["reported_before_publication_ns"], *fields["reported_stages_ns"].values()]
                       + ([fields["publish_and_sync_ns"]] if fields["publish_and_sync_ns"] is not None else [])):
                    raise ValueError("Invalid completed parent timer")
                item.update(fields, timed_by=head)
        head = parent
    for item in pending.values():
        item.update(publish_and_sync_ns=None, timed_by=None)


# Independent of the online recorder. Counts of designs, draws and masses
# describe work, never durations. Refuse new fields until they are classified.
TIMING_FIELDS = frozenset(("lock", "encode", "write", "wait_read", "decode", "validate", "caller_ns", "service_ns"))
BRIDGE_FIELDS = TIMING_FIELDS | DESIGN_FIELDS | MASS_FIELDS | {"first_id", "last_id", "calls", "service_reports"}


def bridge_times(counts):
    if not counts.keys() <= BRIDGE_FIELDS or any(type(n) is not int or n < 0 for n in counts.values()):
        raise ValueError("Invalid bridge cost")
    reports = counts.get("service_reports", 0)
    if (not counts.get("calls") or reports > counts["calls"]
            or ("service_ns" in counts) != bool(reports)):
        raise ValueError("Invalid worker timing coverage")
    return {k: n for k, n in counts.items() if k in TIMING_FIELDS}


def execution_intervals(records, identities):
    """Validate the trace, charging only intervals owned by the selected commands.

    Each transition carries the *previous* interval's counters. A concurrent
    call is observed on completion, without implying that the owner waited.
    """
    last, totals, work, bridges = {}, defaultdict(Counter), Counter(), defaultdict(Counter)
    phases = defaultdict(list)
    design = Counter()
    selected = set()
    terminal = {"failed", "cancelled", "closed"}
    for r in records:
        generation, cid, tick = r["generation"], r["command"], r["monotonic_ns"]
        old = last.get(generation)
        if type(tick) is not int or tick < 0 or type(r["sequence"]) is not int:
            raise ValueError("Invalid execution counter")
        if old is None:
            if (r["sequence"] != 1 or r["stage"] != "startup" or r["previous_ns"] is not None
                    or r["calls"]):
                raise ValueError("Missing start of execution")
        else:
            delta = tick - old["monotonic_ns"]
            if (old["stage"] in terminal or r["sequence"] != old["sequence"] + 1
                    or type(r["previous_ns"]) is not int or delta < 0 or r["previous_ns"] != delta):
                raise ValueError("Missing, repeated or non-monotone execution interval")
        settlement = settlement_interval(old, r)
        if cid in identities and r["before"] != identities[cid]:
            raise ValueError("Observation changed predecessor")
        last[generation] = r
        if old is None or old["command"] not in identities:
            continue
        selected.add(generation)
        if settlement is not None:
            phases[old["command"]].append(settlement)
        totals[old["command"]][old["stage"]] += delta
        for c in r["calls"]:
            counts = c["counts"]
            key = (c["worker"], c["operation"], c["status"])
            bridges[key].update(bridge_times(counts))
            bridges[key].update(calls=counts["calls"], service_reports=counts.get("service_reports", 0))
        design.update(design_cost(r["calls"]))
        work.update(r["counters"])
    ended = {k: v["stage"] for k, v in last.items() if k in selected}
    return dict(stage_ns=dict(totals), work=work, ended=ended, circuit_work=design,
                settlement_by_command={k: settlement_profile(v) for k, v in phases.items()},
                incomplete=[k for k, stage in ended.items() if stage not in terminal],
                missing_commands=sorted(identities.keys() - totals.keys()),
                bridge=[dict(worker=k[0], operation=k[1], status=k[2], measurements=v,
                             missing_service_reports=v["calls"] - v["service_reports"])
                        for k, v in bridges.items()])


def read_execution(public, confirmed):
    try:
        raw, _ = read_public_file(public, Path("learning/execution.jsonl"))
    except FileNotFoundError:
        return None
    # A partial final line may remain when a worker dies.
    lines = raw.splitlines(keepends=True)
    result = execution_intervals((json.loads(line) for line in lines if line.endswith(b"\n")),
                                 {a["command"]: a["before"] for a in confirmed})
    result["partial_tail"] = bool(lines and not lines[-1].endswith(b"\n"))
    return result
