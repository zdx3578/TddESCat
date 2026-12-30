"""Reconstruct the optional terminal binding before looking at any outcome."""
from collections import Counter
from functools import lru_cache

from scripts.v22_domain_reads import domain_reads, settle_domain
from scripts.v22_operational import digest, require


@lru_cache(maxsize=32)
def supplied(commit):
    from scripts.v22_capabilities import snapshot
    src = "julia/TddESCat/src/"
    tags = {src+"SearchDomain.jl": b"function search_terminal(",
            src+"ComputeCapabilities.jl": b"terminal_definition!(catalog)",
            src+"UnifiedSearch.jl": b'include("SearchDomain.jl")',
            src+"SearchSettlement.jl": b"terminal=settle_terminal!(",
            src+"OnlineSession.jl": b'check_record["generated_reads"].status,paid;'}
    files = snapshot(commit, tags)
    present = [term in files.get(path, b"") for path, term in tags.items()]
    require(not any(present) or all(present), "partially bound predictive software")
    return all(present)


def before(prefix, caller, requests, binding, retired):
    pending = [q for q in requests if q["condition"] == "distinction" and len(set(q["conflict"])) == 2]
    if not pending:
        require(binding is None, "unsolicited terminal forecast")
        return None
    require(isinstance(binding, dict), "missing terminal forecast")
    cost = binding.get("cost")
    require(isinstance(cost, dict) and set(cost) == {"elapsed_ns", "allocated", "compile_ns"}
            and all(type(v) is int and v >= 0 for v in cost.values()), "unpriced terminal invocation")
    claim = domain_reads(prefix, caller, retired)
    require(claim and [r["caller"] for r in claim["rows"]] ==
            [caller["rows"][q["row"]-1]["id"] for q in pending], "unbound terminal contract")
    old = next((s for s in reversed(prefix.samples) if s.command == prefix.command), None)
    latest = []
    for row in claim["rows"]:
        if row["status"] != "known":
            latest.append(None)
        else:
            require(old is not None, "missing command comparison")
            values = {int(old.windows[-1][i-1]) for i in row["sites"]}
            require(len(values) == 1, "split command comparison")
            latest.append(values.pop())
    expected = dict(steps=[["domain_reads", 1]], claim=claim, latest=latest, cost=cost)
    require(digest(binding) == digest(expected), "changed terminal software, proof or forecast")
    return expected


def after(binding, reads, mode, frame, event, groups):
    require(groups is not None and event in groups and event not in reads, "missing terminal confirmation record")
    origin = groups[event]
    if origin is not None and any(groups.get(s) == origin for s in reads):
        separation = "overlap"
    elif origin is None or len(reads) < 2 or any(groups.get(s) is None for s in reads[1:]):
        separation = "unknown"
    else:
        separation = "separate"
    eligible = separation == "separate" and mode != "shadow"
    result = settle_domain(binding["claim"], frame, event)
    comparison = []
    for row, previous in zip(binding["claim"]["rows"], binding["latest"], strict=True):
        if row["status"] != "known":
            continue
        values = result["uses"][len(comparison)]["actual"]
        errors, baseline, latest = (sum(v != truth for truth in values) for v in (row["value"], row["prior"], previous))
        comparison.append(dict(caller=row["caller"], errors=errors, baseline=baseline, latest=latest,
                               net=baseline-errors if eligible else None, increment=latest-errors if eligible else None))
    provenance = digest([[groups.get(s) for s in reads], origin])
    return dict(status="measured", control=False, separation=separation, provenance=provenance, eligible=eligible, result=result,
                comparison=comparison)


def counts(binding, payment):
    cost = binding["cost"]
    rows = binding["claim"]["rows"]
    out = Counter(terminal_calls=1, terminal_requests=len(rows), terminal_ns=cost["elapsed_ns"],
                  added_ns=cost["elapsed_ns"], allocated_bytes=cost["allocated"], compile_ns=cost["compile_ns"])
    out.update("terminal_"+row["status"] for row in rows)
    for control, use in zip(payment["comparison"], payment["result"]["uses"], strict=True):
        out["terminal_measured_"+use["status"]] += 1
        out["terminal_"+payment["separation"]] += 1
        if payment["eligible"]:
            out["terminal_independent_"+use["status"]] += 1
            out["terminal_vs_prior"] += control["net"]
            out["terminal_vs_latest"] += control["increment"]
    return out
