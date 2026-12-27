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


def checked_calls(record, steps, *, prices=None):
    derivations = record["derivations"]
    declared = library(steps, len(record["proofs"]))
    if prices is not None:
        prices.start(record["group"], derivations["pricing"]["machine"])
        declared.update(version=prices.version, pricing=derivations["pricing"])
    bound = {}
    cold = True
    observed_reuse = False
    stats = Counter()
    for i, (proof, call) in enumerate(zip(record["proofs"], derivations["calls"], strict=True), 1):
        # The event belongs to the material even when it is also a source.
        # The verifier rechecks it in both roles.
        event = record["event"]
        refs = list(dict.fromkeys([event, *proof["reads"]]))
        owners = [bound.get(ref, 0) for ref in refs]
        ranks = {ref: j for j, ref in enumerate(refs, 1)}
        checked = [1, *(ranks[r] for r in proof["reads"])]

        estimate = (prices.forecast(refs, owners, event in proof["reads"], cold)
                    if prices is not None else None)
        reuse = estimate["path"] == "reuse" if estimate else any(owners)

        def arm(value, reason, reuse=False):
            slots = owners if reuse else [0] * len(refs)
            frozen = dict(reason=reason, path="reuse" if any(slots) else "base", raw=slots.count(0),
                          verification=len(checked))
            return dict(frozen=frozen, by_slot=slots, checked=checked, **price(value))

        compare = call["comparison"]
        sample = estimate["probe"] == "measure" if estimate else any(owners)
        if reuse or sample:
            observed_reuse = True
        if reuse or sample and (prices is None or prices.version == 2):
            cold = False
        if sample:
            paired = dict(status="same_witness", passive=arm(compare["passive"], "observe_only", not reuse),
                          removed=arm(compare["removed"], "no_prior"), passive_lookup=price(compare["passive_lookup"]),
                          removed_lookup=price(compare["removed_lookup"]))
            stats["paired"] += 1
            if prices is not None:
                stats["controls"] += 2
            stats["controls_ns"] += sum(entry["elapsed_ns"] for entry in paired.values() if isinstance(entry, dict))
        else:
            paired = dict(status=estimate["probe"] if estimate else "no_earlier_read")
        stats["reused"] += len(owners)-owners.count(0) if reuse else 0
        priced = estimate and estimate["status"] == "stable"
        reason = "closed_windows" if priced else "fewer_source_reads" if any(owners) else "no_prior"
        active = arm(call["active"], reason, reuse)
        expected = dict(slot=i, prefix=owners, selection=price(call["selection"]), active=active,
                        comparison=paired, maintenance=price(call["maintenance"]))
        if estimate:
            expected.update(estimate=estimate, monitor=price(call["monitor"]))
            stats["primary_ns"] += call["monitor"]["elapsed_ns"]
            stats["priced"] += int(priced)
            stats["changed"] += int(priced and not reuse)
        require(canonical(call) == canonical(expected),
                f"Invalid origin choice, access trace or intervention at slot {i}")
        stats["calls"] += 1
        stats["raw"] += active["frozen"]["raw"]
        stats["verification"] += len(checked)
        stats["primary_ns"] += active["elapsed_ns"]+call["selection"]["elapsed_ns"]+call["maintenance"]["elapsed_ns"]
        for ref in refs:
            bound.setdefault(ref, i)
    require(stats["primary_ns"]+stats["controls_ns"] <= record["execution_ns"], "Nested origin charges overlap")
    if not observed_reuse:
        declared["reuse"] = None
    require(canonical({k: v for k, v in derivations.items() if k != "calls"}) == canonical(declared)
            and record["steps"] == [], "Unattested producer, dependency or scope")
    if prices is not None:
        prices.finish(derivations["calls"], derivations["pricing"])
    return dict(stats)
