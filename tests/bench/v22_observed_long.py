"""第 46 篇的原始长档案。只把公开命令、菜单与前帧交给搜索，独立传递后果。

每五条原命令一个窗口。未纳入的动作切断绑定，窗口按实际计费序号保持原位。
"""
from collections import Counter, defaultdict
import gzip
import json

from scripts.v22_chain_review import write
from scripts.v22_growth_evidence import Growth
from scripts.v22_growth_report import requests_for_review
from scripts.v22_unified_search import count_chains
from tests.bench import v22_finite_terms as frozen
from tests.bench.v22_observed_use import ROOT, emit, packed, require


def receipts(rows):
    data = iter(rows)
    time = -1
    number = 0
    for a in data:
        if a["kind"]=="window":
            require(a["number"]==number, "misplaced history window")
            continue
        b,c = next(data,None),next(data,None)
        number += a["kind"]=="dispatch"
        require(a["kind"] in ("reset","dispatch") and b and c
                and (b["kind"],c["kind"])==("receipt","settlement")
                and a["number"]==b["number"]==c["number"]==number
                and time<a["time_ns"]<b["time_ns"]<c["time_ns"],"crossed public history")
        time = c["time_ns"]
        yield a,b["value"],c["value"]


def sequence(rows, offset=0, *, counts=None, boundaries=None):
    if counts is None:
        counts = Counter()
    reset = True
    before = None
    for entry,after,settled in receipts(rows):
        counts[entry["kind"]] += 1
        if entry["kind"]=="reset":
            reset = True
        else:
            require(before and before["frame"] and after["frame"], "unbound public receipt")
            cmd = entry["value"]["action"]
            menu = before["available_actions"]
            fields = {"x":cmd[1],"y":cmd[2]} if cmd[0]==6 else {}
            require(len(cmd)==3 and all(type(n) is int for n in cmd) and 1<=cmd[0]<=7
                    and (all(0<=v<64 for v in cmd[1:]) if cmd[0]==6 else cmd[1:]==[-1,-1])
                    and cmd[0] in menu and after["action_input"]==dict(id=cmd[0],data=fields),
                    "different public action")
            reason = ("action7" if cmd[0]==7 else "full_reset" if after["full_reset"] else
                      "level" if before["levels_completed"]!=after["levels_completed"] else
                      "terminal" if before["state"]!="NOT_FINISHED" or after["state"]!="NOT_FINISHED"
                      else "comparable")
            counts[reason] += 1
            require(settled["continuous"] is (reason=="comparable"),"different historical cut")
            if reason=="comparable":
                offset += 1
                prior = packed(before["frame"][-1])
                images = [packed(f) for f in after["frame"]]
                require(max(prior)<16 and all(max(x)<16 for x in images), "unknown colour")
                yield (dict(i=offset,reset=reset,menu=menu,command=cmd,prior=prior.hex()),
                       dict(i=offset,windows=[v.hex() for v in images]),entry["number"])
                reset = False
            else:
                if boundaries is not None:
                    boundaries[entry["number"]] = reason
                reset = True
        before = after


def material(output):
    files = frozen.archives()
    guards, hashes = {}, {}
    total = Counter()
    with (output/"frames.jsonl").open("x") as stream, (output/"index.jsonl").open("x") as index:
        for path in sorted(files):
            name = str(path.relative_to(ROOT))
            hashes[name] = files[path]
            cuts, counts = {}, Counter()
            with gzip.open(path) as raw:
                for query,payment,position in sequence(map(json.loads,raw),total["comparable"],
                                                       counts=counts,boundaries=cuts):
                    emit(index,dict(i=query["i"],archive=name,number=position))
                    emit(stream,query)
                    emit(stream,payment)
            require(counts["dispatch"]==300 and counts["comparable"]+len(cuts)==300, "truncated game")
            guards[path.name.removesuffix(".jsonl.gz")] = dict(counts=counts,excluded=cuts)
            total.update(counts)
    require((total["dispatch"],total["comparable"],total["reset"],total["action7"])==(7500,6954,96,468),
            "mismatched long population")
    return dict(source=frozen.REVISION,archives=hashes,comparable=total["comparable"],
                dispatched=total["dispatch"],resets=total["reset"],counts=total,
                boundaries=write(output,"boundaries.json",guards))


def windows(folder, mode, expected):
    """逐局独立重建。报告的 step 是可比序号，command 指向实际原始序号。"""
    work = defaultdict(list)
    with (folder/"index.jsonl").open() as index, (folder/(mode+".checked.jsonl")).open() as data:
        for i,(raw,item) in enumerate(zip(index,data,strict=True),1):
            key,entry = json.loads(raw),json.loads(item)
            require(key["i"]==i==entry["i"], "shifted comparison")
            game = key["archive"].split("/")[-1].removesuffix(".jsonl.gz")
            rows = work[game]
            rows.append(dict(step=len(rows)+1,command=key["number"],event=f"r{i}",unified_search=entry))
    source = json.loads((folder/"boundaries.json").read_bytes())
    require(work.keys()==source.keys(), "unreported game")
    costs,events,recoveries = Counter(),Counter(),Counter()
    cases = {}
    for game,rows in work.items():
        cuts = {int(k):v for k,v in source[game]["excluded"].items()}
        paid = {r["command"]:r for r in rows}
        require(len(paid)==len(rows) and not paid.keys()&cuts.keys()
                and paid.keys()|cuts.keys()==set(range(1,301)), "missing historical opportunities")
        account, periods = Growth(),[]
        for first in range(1,301,5):
            segment = range(first,first+5)
            eligible = [paid[n] for n in segment if n in paid]
            for row in eligible:
                account.ingest(row)
            periods.append(dict(first=first,last=first+4,covered=len(eligible),
                                excluded={n:cuts[n] for n in segment if n in cuts},
                                growth=account.close() if eligible else None,search=count_chains(eligible)))
        result = account.result()
        costs.update(count_chains(rows))
        events.update(result["counts"])
        recoveries.update(result["recovery"])
        cases[game] = dict(windows=periods,summary=result,recovery=list(account.recoveries.values()),
                           demands=requests_for_review(rows,account.states.values()))
    require(costs==Counter(expected),"lost search charges")
    return dict(costs=costs,events=events,recoveries=recoveries,
                evidence=write(folder,mode+".windows.json",cases))
