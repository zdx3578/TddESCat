"""从原生计时边界重建已确认命令的成本。测量、估计和认知证据分别结算。"""
from collections import Counter
from hashlib import sha256
import json

from scripts.v14_public_prefix import read_public_file
from scripts.v19_execution import execution_intervals
from scripts.v21_reuse_analysis import check_group
from scripts.v22_chain_review import fields
from scripts.v22_health import require
from scripts.v22_timing import measure
from scripts.v22_unified_search import cost_summary


def search(record, version):
    """Compilation is part of each reading. Direct verification stays separately visible."""
    if not record or "costs" not in record:
        return None
    require(type(version) is int and version in (1,2) and record["version"]==version,
            "unknown search meter")
    totals = cost_summary(record["costs"], version)
    direct = record["costs"]["direct"]
    return dict(added_ns=totals["added_ns"],direct_ns=totals["direct_ns"],
                added_compile_ns=totals["compile_ns"]-direct["compile_ns"],direct_compile_ns=direct["compile_ns"],
                added_bytes=totals["allocated_bytes"]-direct["allocated"],direct_bytes=direct["allocated"])


def summary(rows):
    counts = Counter()
    stages,work,design,searches = (Counter() for _ in range(4))
    tables = {k:{} for k in ("reuse","arbitration","settlement")}
    for r in rows:
        counts.update(actions=1,no_interval=int(r["total_ns"] is None),
                      no_check=int(not r["payment"]),no_monitor=int(not r["monitor"]),
                      search_measured=int(r["search"] is not None))
        require(r["total_ns"]==(sum(r["stages_ns"].values()) if r["stages_ns"] else None),
                "different command wall clock")
        stages.update(r["stages_ns"])
        work.update(r["work"])
        design.update(r["circuit"])
        searches.update(r["search"] or {})
        for kind,table in tables.items():
            for key,values in r[kind].items():
                table.setdefault(key,Counter()).update(values)
    return dict(coverage=counts,stages_ns=stages,interval_ns=sum(stages.values()) if stages else None,
                search=searches if counts["search_measured"] else None,work=work,circuit=design,**tables)


def windows(steps):
    return [dict(first=i+1,last=min(i+5,len(steps)),**summary(steps[i:i+5])) for i in range(0,len(steps),5)]


def profile(rows, raw):
    mapping = {r["command"]:r["before"] for r in rows}
    require(len(mapping)==len(rows) and all(i==r["step"] for i,r in enumerate(rows,1)),"changed cost stream")
    steps = {r["command"]:dict(step=r["step"],command=r["command"],event=r["event"],
               payment=r["payment"],monitor=r["monitor"],stages_ns=Counter(),total_ns=None,
               work=Counter(),circuit=Counter(),reuse={},arbitration={},settlement={},search=r.get("search_cost"))
             for r in rows}
    status,stamp,partial,clocks = "missing",None,None,None
    outside = {}
    if raw is not None:
        stamp = sha256(raw).hexdigest()
        partial = bool(raw and not raw.endswith(b"\n"))
        # The original writer may have stopped during an append. Never infer a final interval.
        lines = raw.split(b"\n")
        entries = [json.loads(line,object_pairs_hook=fields) for line in lines[:-1]]
        clocks = execution_intervals(entries,mapping)
        spans,_ = measure(entries)
        for segment in spans:
            owner = steps.get(segment["command"])
            if owner is None:
                outside.setdefault(segment["command"],Counter())[segment["stage"]] += segment["elapsed_ns"]
                continue
            owner["stages_ns"][segment["stage"]] += segment["elapsed_ns"]
            owner["work"].update(segment.get("counters",{}))
            owner["circuit"].update(segment.get("design",{}))
            for kind,amount in segment.get("reuse",{}).items():
                # "largest" is a local witness, never an additive count.
                units,_ = check_group(amount)
                owner["reuse"].setdefault(kind,Counter()).update(units)
            for part in segment.get("arbitration",{}).get("phases",()):
                tally = owner["arbitration"].setdefault(part["phase"],Counter())
                tally.update({k:v for k,v in part.items() if k not in ("phase","end_ns")})
        for cmd,item in steps.items():
            require(dict(item["stages_ns"])==dict(clocks["stage_ns"].get(cmd,{})),"different interval owner")
            if item["stages_ns"]:
                item["total_ns"]=sum(item["stages_ns"].values())
            settlement = clocks["settlement_by_command"].get(cmd)
            if settlement:
                item["settlement"] = settlement["phases"]
        status = "partial" if partial or clocks["incomplete"] or clocks["missing_commands"] else "observed"
    result = list(steps.values())
    totals = summary(result)
    if clocks:
        require(dict(totals["work"])==dict(clocks["work"]) and
                dict(totals["circuit"])==dict(clocks["circuit_work"]), "different operation totals")
    return dict(status=status,trace=stamp,partial_tail=partial,steps=result,summary=totals,windows=windows(result),
                outside=([dict(command=key,stages_ns=v) for key,v in outside.items()] if clocks else None),
                trace_details=({k:clocks[k] for k in ("ended","incomplete","missing_commands","bridge")}
                               if clocks else None))


def review(public, steps):
    try:
        raw,_ = read_public_file(public,"learning/execution.jsonl")
    except FileNotFoundError:
        raw = None
    return profile(steps,raw)


def pool(profiles):
    rows,states,extra = [],Counter(),Counter()
    for data in profiles:
        require(data["summary"]==summary(data["steps"]) and data["windows"]==windows(data["steps"]),
                "different five-step timing window")
        seen = {s["command"] for s in data["steps"]}
        for item in data["outside"] or ():
            require(item["command"] not in seen, "overlap in command interval totals")
            seen.add(item["command"])
            extra.update(item["stages_ns"])
        states[data["status"]] += 1
        rows.extend(data["steps"])
    return dict(**summary(rows),trace_status=states,
                outside_stages_ns=extra if states["observed"]+states["partial"] else None,
                scope="confirmed commands across all attempts with nonadditive nested timers")
