"""只带区别规则的留族复算。使用固定的公开短档或第 46 篇长档，两个独立原生进程均保留实际本地搜索。

第一遍不读任何外来规则。经公开原件独立重建资格后，每个连续段只导出
其他游戏族有证据的抽象端口差异。第二遍每次发令前重建本地程序，实收
后用独立输入验证。直接分组程序始终在场，分开计量投影接替和整体贡献。
"""
import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT),str(ROOT/"python/src"),str(ROOT/"scripts")]

from scripts.v21_capture_identity import file_digest, verifier_identity
from scripts.v22_chain_review import write
from scripts.v22_operational import digest, require
from scripts.v22_search_methods import bases
from scripts.v22_search_proofs import PublicBlocks, collision
from tests.bench import v22_observed_use as local
from tests.bench.v22_transfer_audit import family


def capsule(width, evidence):
    """不导出原件、绑定答案、程序、坐标、前缀、命令或游戏身份。"""
    clauses = tuple(tuple(c["fields"]) for c in evidence)
    require(type(width) is int and width>0 and clauses and
            all(c and all(type(i) is int and 1<=i<=width for i in c) and tuple(sorted(set(c)))==c
                for c in clauses) and all(not set(c).issubset(d) for i,c in enumerate(clauses)
                                         for j,d in enumerate(clauses) if i!=j),"invalid method operands")
    return width,tuple(sorted(clauses))


def exclude(target, records):
    return sorted({body for game,body in records if family(game)!=family(target)})


def generate(plans, rule):
    if not plans:
        return []
    width,clauses = rule
    for size in range(width+1):
        candidates = [list(key) for key in combinations(range(1,width+1),size)
                      if any(set(p)<=set(key) for p in plans)
                      and all(set(c).intersection(key) for c in clauses)]
        if candidates:
            return candidates
    raise ValueError("unbound local program")


def tally(cases):
    return dict(eligible=len(cases),valid=sum(r["valid"] for r in cases),
                independent=sum(r["valid"] and not r["covered"] for r in cases),
                usable=sum(r["valid"] and not r["covered"] and r["enabled"] for r in cases),
                used=sum(r["used"] for r in cases),
                restricted=sum(not r["valid"] and r["enabled"] for r in cases))


def records(folder,name):
    with (folder/(name+".jsonl")).open() as stream:
        for line in stream:
            yield json.loads(line)


def release(folder):
    """只保留原来源上经后续回执确认过并且未被反驳的规则。"""
    accepted, retired = {}, set()
    inputs = zip(records(folder,"index"),records(folder,"full"),records(folder,"full.checked"),strict=True)
    for index,receipt,check in inputs:
        game = Path(index["archive"]).name.removesuffix(".jsonl.gz")
        rule = check["method"]
        proof = rule["next"]
        i = index["i"]
        require(i==receipt["i"]==check["i"] and check["status"]=="checked"
                and receipt["record"]["method"]==rule, "unverified release")
        key = (game,check["problem"])
        if rule["withdrawn"] and check["prior_method"]["enabled"]:
            retired.add((key,check["prior_method"]["definition"]))
        if proof and proof["enabled"] and proof["confirmed"]=="r"+str(i):
            require(rule["gain"] and rule["valid"] and rule["tested"] and rule["revisions"]>=2
                    and not rule["applied"], "early source method")
            role = receipt["record"]["root"]["role"]
            body = capsule(role["arity"],rule["clauses"])
            require((key,proof["definition"]) not in accepted, "duplicate method confirmation")
            accepted[key,proof["definition"]] = dict(game=game,origin=i,scope=key[1],
                                                     definition=proof["definition"],rule=body)
    sources = [x for k,x in accepted.items() if k not in retired]
    return sources,sorted(retired)


def assignment(folder, sources):
    approved = [(s["game"],s["rule"]) for s in sources]
    last = None
    manifest = {}
    frames = records(folder,"frames")
    for index in records(folder,"index"):
        game = Path(index["archive"]).name.removesuffix(".jsonl.gz")
        v,paid = next(frames),next(frames)
        require(v["i"]==index["i"]==paid["i"] and (game==last or v["reset"]), "unreset game")
        if v["reset"]:
            rules = exclude(game,approved)
            manifest[v["i"]] = (game,rules)
        last = game
    require(next(frames,None) is None, "unknown target")
    return manifest


def pack(folder):
    sources,retired = release(folder)
    targets = assignment(folder,sources)
    with (folder/"rules.jsonl").open("x") as out:
        for _,rules in targets.values():
            local.emit(out,rules)
    write(folder,"sources.json",dict(sources=sources,retired=retired,targets=targets))
    return file_digest(folder/"rules.jsonl")


def expected_offers(rules, issue, width, confirmed):
    proposals = []
    plans = [p["fields"] for p in issue["plans"]]
    for slot,body in enumerate(rules,1):
        if body[0]==width and plans:
            pool = generate(plans,body)
            proposals.append(dict(slot=slot,pool=pool,fields=pool[0],confirmed=confirmed.get(slot)))
    order = sorted((len(p["fields"]),p["fields"],p["slot"]) for p in proposals if p["confirmed"])
    return dict(offers=proposals,selected=order[0][2] if order else None)


def check_offer(row,expected,issue,reset,rules):
    operands = [dict(slot=i,width=w,bases=bases([dict(fields=s) for s in conditions],w))
                for i,(w,conditions) in enumerate(rules,1)] if reset else None
    body = dict(i=issue["sequence"],source=issue["seal"],reset=reset,rules=operands,offer=expected)
    require(digest(row["body"])==digest(body)==row["seal"],"unlicensed program before result")


def check_receipt(offer, issue, record, blocks, confirmed, event):
    verified = []
    if record["previous"] and record["trial"]=="verified":
        verified.append(record["tested"])
    for a,p in zip(record["alternatives"],issue["plans"][1:],strict=True):
        if a["valid"]:
            verified.append(p["fields"])
    if record["method"]["valid"]:
        verified.append(issue["method"]["fields"])
    old,raw,paid,_,_ = blocks
    observations,cache,checked = [],{},set()
    used = None
    for option in offer["offers"]:
        slot = option["slot"]
        key = tuple(option["fields"])
        if key not in cache:
            cache[key] = collision(old,paid,raw,key)
        witness = cache[key]
        derived = any(set(v)<=set(key) for v in verified)
        require(not (derived and witness), "lost subset proof")
        if not derived:
            checked.add(key)
        enabled = slot in confirmed
        if witness:
            confirmed.pop(slot,None)
        elif not verified:
            if not enabled:
                confirmed[slot] = event
            elif slot==offer["selected"]:
                require(confirmed[slot] in issue["reads"] and confirmed[slot]!=event, "self-approval")
                used = slot
        observations.append(dict(slot=slot,valid=not witness,witness=witness,covered=bool(verified),
                                 enabled=enabled,derived=derived))
    return dict(used=used,tests=observations,checked=len(checked))


def same_local(cold, warm):
    """编译与计时按进程另记，其余本地认知状态、证明、输入和输出逐项相等。"""
    for row in (cold,warm):
        row["record"].pop("costs")
    require(digest(cold)==digest(warm),"altered target or original local search")


def verify(folder, *, history=50):
    require(history in (50,300),"unknown historical population")
    sources,retired = release(folder)
    manifest = assignment(folder,sources)
    require(digest(json.loads((folder/"sources.json").read_bytes()))==
            digest(dict(sources=sources,retired=retired,targets={str(i):v for i,v in manifest.items()})), "changed provenance")
    library = records(folder,"rules")
    frames = records(folder,"frames")
    confirmed,blocks = {},PublicBlocks()
    counts,by_game,by_method = Counter(),{},{}
    evidence = []
    width = 0
    collection = zip(*(records(folder,key) for key in ("full","assisted","promises","measurements")),strict=True)
    for i,(cold,warm,signed,returned) in enumerate(collection,1):
        same_local(cold,warm)
        issue,r = cold["issue"],cold["record"]
        v = next(frames)
        require(i==v["i"]==cold["i"]==issue["sequence"] and v["command"]==issue["command"],"shifted command")
        if v["reset"]:
            game, rules = manifest[i]
            require(digest(next(library))==digest(rules),"held-out game present or lost distinct rule")
            blocks.start("a"+str(i),4096)
            confirmed.clear()
            width = 0
        offer = expected_offers(rules,issue,width,confirmed)
        check_offer(signed,offer,issue,v["reset"],rules)
        paid = next(frames)
        event = dict(event_id="r"+str(i), before_ref=blocks.reads[-1])
        require(paid["i"]==i and returned["origin"]==event["event_id"],"shifted evidence")
        sample = local.original(event,v["command"],local.frame(v["prior"]),list(map(local.frame,paid["windows"])))
        grading = check_receipt(offer,issue,r,blocks.extend(sample),confirmed,event["event_id"])
        require(digest(grading)==digest(returned["report"]),"incorrect actual usage or unsound implication")
        require(all(type(c[key]) is int and c[key]>=0 for key in ("ns","allocated") for c in (signed,returned)),
                "missing transfer measurement")
        width = r["root"]["role"]["arity"]
        offers = offer["offers"]
        judged = grading["tests"]
        active = any(x["valid"] and not x["covered"] for x in judged)
        ready = grading["used"] is not None
        eligible = bool(offers)
        local_failure = bool(r["previous"]) and r["trial"]=="conflict"
        available = local_failure and not any(x["valid"] for x in r["alternatives"])
        gap = available and r["method"]["valid"] is not True
        require(not active or gap,"redundant loan")
        c = dict(receipts=1,bound=int(eligible),local_failure=int(local_failure),episodes=int(v["reset"]),
                 proposed=len(offers),equivalent=sum(x["derived"] for x in judged),evaluated=grading["checked"],
                 distinct=len({tuple(x["fields"]) for x in offers}),
                 local_alternatives=int(available and not gap),gap=int(gap),possible=int(active),
                 newly_confirmed=int(any(x["valid"] and not x["covered"] and not x["enabled"] for x in judged)),
                 previously_confirmed=int(offer["selected"] is not None),used=int(ready),direct_equal=int(ready),
                 invalid=int(any(not x["valid"] for x in judged)),restriction=int(any(
                     x["enabled"] and not x["valid"] for x in judged)),generation_ns=signed["ns"],
                 execution_ns=returned["ns"],allocated=signed["allocated"]+returned["allocated"])
        counts.update(c)
        by_game.setdefault(game,Counter()).update(c)
        for x in judged:
            by_method.setdefault(digest(rules[x["slot"]-1]),[]).append(dict(x,used=x["slot"]==grading["used"]))
        if gap or c["restriction"]:
            evidence.append(dict(game=game,i=i,event=event["event_id"],issue=issue["seal"],anchor=issue["anchor"],
                                 local=r["tested"],local_witness=r["root"]["origin"]["conflict"],
                                 proposal=offer,judgment=grading,consumer=r["image"]))
    require(next(library,None) is None and next(frames,None) is None and
            counts["receipts"]=={50:1235,300:6954}[history] and len(by_game)==25, "incomplete leave-family-out population")
    methods = {k:tally(x) for k,x in by_method.items()}
    require(sum(v["used"] for v in methods.values())==counts["used"],"aliased method use")
    return dict(counts=counts,by_game=by_game,by_method=methods,
                cases=evidence,releases=len(sources),removed=len(retired),unique_rules=len(by_method),
                improved_over_direct=0,causal_control=None,formal_acceptance=False)


def run(output, *, history=50):
    require(history in (50,300),"unknown historical population")
    verifier = verifier_identity()
    require(not verifier["dirty"] and not output.exists() and not output.resolve().is_relative_to(ROOT),
            "use a clean tree and a new external directory")
    runtime = local.runtime_paths(ROOT)
    output = output.resolve()
    output.mkdir(parents=True)
    if history==300:
        from tests.bench import v22_observed_long as history_reader
        modes = local.GROUPS
    else:
        history_reader = local
        modes = ("full",)
    source = history_reader.material(output)
    pinned = {p.name:file_digest(p) for p in output.iterdir()}
    build = dict(verifier=verifier,source=source,inputs=dict(pinned),unit="game_family",
                 history=history,groups=list(modes),live_actions=0,
                 authorization="only_after_prior_independent_gain",direct_guard=True,formal_acceptance=False)
    seal = write(output,"registration.json",build)
    costs = {}

    def native(name,program,*args):
        command = local.julia_command(ROOT,runtime,"-O0","--compiled-modules=existing",str(program),*map(str,args))
        start = perf_counter_ns()
        with (output/(name+".log")).open("xb") as stream:
            subprocess.run(command,cwd=ROOT,env=local.julia_environment(runtime),check=True,
                           stdout=stream,stderr=stream)
        costs[name] = perf_counter_ns()-start

    native("cold",Path(local.__file__).with_suffix(".jl"),output/"frames.jsonl",output,*modes)
    start = perf_counter_ns()
    groups = {}
    for name in modes:
        stats = local.audit(output,name)
        require(stats["observed"]==source["comparable"],"missing cold opportunity")
        if name in ("shadow","no_discovery","no_retention"):
            require(stats["applied"]==0,"unlicensed control usage")
        if name=="full":
            counts = stats
        if history==300:
            groups[name] = history_reader.windows(output,name,stats)
    rules = pack(output)
    costs["release"] = perf_counter_ns()-start
    pinned.update({p.name:file_digest(p) for p in output.iterdir() if p.name not in pinned})
    native("transfer",Path(__file__).with_suffix(".jl"),output)
    start = perf_counter_ns()
    result = verify(output,history=history)
    if groups:
        result.update(groups=groups)
    costs["examination"] = perf_counter_ns()-start
    files = {p.name:file_digest(p) for p in output.iterdir()}
    require(files["registration.json"]==seal and files["rules.jsonl"]==rules
            and all(files[k]==v for k,v in pinned.items()) and verifier_identity()==verifier,
            "altered precommitment or build")
    result.update(registration=seal,files=files,original=counts,elapsed_ns=costs)
    print(write(output,"summary.json",result),result["counts"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--history",type=int,choices=(50,300),default=50)
    args = parser.parse_args()
    run(args.output,history=args.history)
