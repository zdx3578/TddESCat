"""Reconstruct actual producer and proof access ordinals from immutable source sets."""
from collections import Counter

from scripts.v20_target_audit import require
from tests.bench.v14_computation_process import canonical

_REUSE = dict(name="reuse_verified_origins", kind="derived_method", effect="pure", version=1,
              output="origins", inputs=["groups", "event", "sources", "retained"])


def library(steps, calls=2):
    read, assess = steps

    def edge(c, status="selected", missing=()):
        return dict(c, status=status, missing=list(missing))

    base = dict(frontier=[edge(assess), edge(read), edge(_REUSE, "unmet", ["retained"])], steps=steps)
    reuse = dict(frontier=[edge(assess), edge(read, "excluded"), edge(_REUSE)], steps=[_REUSE, assess])
    return dict(version=1, base=base if calls else None, reuse=reuse if calls > 1 else None)


def price(value):
    result = {k: value[k] for k in ("elapsed_ns", "allocated")}
    require(all(type(v) is int and v >= 0 for v in result.values()), "Invalid cost of an origin reader")
    return result


def checked_calls(record, steps):
    derivations = record["derivations"]
    require(canonical({k: v for k, v in derivations.items() if k != "calls"}) == canonical(library(steps, len(record["proofs"])))
            and record["steps"] == [], "Unattested producer, dependency or scope")
    bound = {}
    stats = Counter()
    for i, (proof, call) in enumerate(zip(record["proofs"], derivations["calls"], strict=True), 1):
        # The event belongs to the material even when it is also a source.
        # The verifier rechecks it in both roles.
        event = record["event"]
        refs = list(dict.fromkeys([event, *proof["reads"]]))
        owners = [bound.get(ref, 0) for ref in refs]
        ranks = {ref: j for j, ref in enumerate(refs, 1)}
        checked = [1, *(ranks[r] for r in proof["reads"])]

        def arm(value, reason):
            slots = owners if reason == "fewer_source_reads" else [0] * len(refs)
            frozen = dict(reason=reason, path="reuse" if any(slots) else "base", raw=slots.count(0),
                          verification=len(checked))
            return dict(frozen=frozen, by_slot=slots, checked=checked, **price(value))

        compare = call["comparison"]
        if any(owners):
            paired = dict(status="same_witness", passive=arm(compare["passive"], "observe_only"),
                          removed=arm(compare["removed"], "no_prior"), passive_lookup=price(compare["passive_lookup"]),
                          removed_lookup=price(compare["removed_lookup"]))
            stats["paired"] += 1
            stats["reused"] += len(owners)-owners.count(0)
            stats["controls_ns"] += sum(entry["elapsed_ns"] for entry in paired.values() if isinstance(entry, dict))
        else:
            paired = dict(status="no_earlier_read")
        active = arm(call["active"], "fewer_source_reads" if any(owners) else "no_prior")
        expected = dict(slot=i, prefix=owners, selection=price(call["selection"]), active=active,
                        comparison=paired, maintenance=price(call["maintenance"]))
        require(canonical(call) == canonical(expected), "Invalid origin choice, access trace or intervention")
        stats["calls"] += 1
        stats["raw"] += owners.count(0)
        stats["verification"] += len(checked)
        stats["primary_ns"] += active["elapsed_ns"]+call["selection"]["elapsed_ns"]+call["maintenance"]["elapsed_ns"]
        for ref in refs:
            bound.setdefault(ref, i)
    require(stats["primary_ns"]+stats["controls_ns"] <= record["execution_ns"], "Nested origin charges overlap")
    return dict(stats)
