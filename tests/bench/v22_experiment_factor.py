"""用既有联合搜索和有限分解复算直接取值失败的匿名关系，仅作历史诊断。

训练标签只用于检验可否分解。待观察点必须有旧原像，若多种取值都可延拓就保留分歧。
"""
from collections import Counter, defaultdict
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]

import numpy as np
from scripts.v22_generated_reads import Prefix, original
from scripts.v22_generated_routes import frozen_effects
from scripts.v22_operational import action, digest, require
from scripts.v22_search_experiments import ExperimentReview, discover, representatives
from scripts.v22_step_recheck import historical_boundary
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from tests.bench.v22_experiment_admission import menu, raw_hash, records
from tests.bench.v22_observed_use import emit


def canonical(xs):
    dictionary = {}
    return tuple(dictionary.setdefault(int(x),len(dictionary)+1) for x in xs)


def quotient(values, current, ports):
    """只合并在训练行及新输入上等价的列。返回全部原地址以便还原。"""
    require(len(ports) == len(set(ports)) == len(current) == len(values), "unbound input column")
    classes = defaultdict(list)
    for col, new, port in zip(values,current,ports,strict=True):
        pattern = canonical((*col,new))
        if max(pattern[:-1]) > 1:
            classes[pattern].append(port)
    columns = sorted(classes)
    return columns, [classes[c] for c in columns]


def oracle(target, columns):
    """每个原像一次最大细化。与 Julia 的逐反例构造独立。"""
    def can_use(inputs):
        keys = [tuple(col[i] for col in inputs) for i in range(len(target))]
        return len(set(zip(keys,target))) == len(set(keys))

    if not can_use(columns):
        return False, set()
    possible = set()
    for i, value in enumerate(target):
        if value not in possible and can_use([c for c in columns if c[i] == c[-1]]):
            possible.add(value)
    return True, possible


def verify(request, result):
    """重算有限分解和极小性，并逐原像检查不存在其他答案的排除证书。"""
    y, cols = request["target"], request["columns"]
    n = len(y)
    require(result["id"] == request["id"] and type(result["id"]) is int
            and n >= 2 and len(set(y)) > 1 and all(len(c) == n+1 for c in cols),
            "foreign factor or invalid domain")

    def index(i, size):
        require(type(i) is int and 1 <= i <= size, "foreign source or column")
        return i-1

    def conflict(pair, inputs):
        a,b = (index(i,n) for i in pair)
        require(y[a] != y[b] and all(x[a] == x[b] for x in inputs), "invalid loss witness")

    fits, possible = oracle(y, cols)
    status = ("inconsistent" if not fits else "unseen" if not possible else
              "ambiguous" if len(possible)>1 else "unique")
    require(status == result["status"], "incorrect applicability or uniqueness")
    if not fits:
        require(not result["programs"] and not result["blocked"], "program over an inconsistent domain")
        conflict(result["conflict"],cols)
        return set()
    require(not result["conflict"], "spurious conflict")
    seen = set()
    for basis in result["programs"]:
        ports = basis["ports"]
        i = index(basis["anchor"],n)
        value = basis["value"]
        require(type(value) is int and value == y[i] and value not in seen and ports
                and len(set(ports)) == len(ports) == len(basis["deletion"]), "partial or repeated factor")
        selected = [cols[index(p,len(cols))] for p in ports]
        table = {}
        for k,v in enumerate(y):
            key = tuple(c[k] for c in selected)
            require(table.setdefault(key,v) == v, "projection merges different answers")
        require(all(c[-1] == c[i] for c in selected)
                and table[tuple(c[-1] for c in selected)] == value, "undefined application")
        for j,pair in enumerate(basis["deletion"]):
            conflict(pair,selected[:j]+selected[j+1:])
        seen.add(value)
    require(seen == possible, "missing or spurious possible answer")
    rejected = set()
    for anchor,a,b in result["blocked"]:
        i = index(anchor,n)
        require(i not in rejected and y[i] not in seen, "duplicate rejected anchor")
        conflict([a,b],[c for c in cols if c[i] == c[-1]])
        rejected.add(i)
    require(rejected == {i for i,v in enumerate(y) if v not in seen}, "missing anchor refutation")
    return seen


def prefixes(source, counts):
    """按原顺序交出事前材料。调用者返回后才把当前实收加入历史。"""
    samples = []
    for header, meta, prior, item in records(source):
        event, view = item["event"], item.get("decision")
        if prior is None:
            samples.clear()
            observer = ExperimentReview("full",meta["supervision"])
            counts["sessions"] += 1
        if view is None or not view["route"]:
            samples.clear()
            counts["isolated" if view else "reset"] += 1
            if view:
                observer.observe(event,view,prior,item["data"])
            continue
        before = event["before_ref"]
        ids = view["reads"]
        if ids[0] == before:
            samples.clear()
        require(ids == [samples[0].before if samples else before] + [s.event for s in samples]
                and ids[-1] == before and event["event_id"] not in ids,
                "noncontiguous historical experiment")
        image = np.asarray(prior["frame"][-1],dtype=np.uint8)
        counts["prefixes"] += 1
        yield meta, prior, view, Prefix(samples,image,None), item, observer
        frames = [np.asarray(f,dtype=np.uint8).ravel() for f in item["data"]["frame"]]
        samples.append(original(event,list(action(event["action"])),image.ravel(),frames))


def obligations(prefix, prior, view, counts):
    """从当前正式读数的缺口建立问题。当前派发、实收、游戏名不在参数中。"""
    commands, route = menu(view,prior), view["route"]
    samples = prefix.samples
    image = prefix.current.reshape(-1,prefix.width)
    audit = []
    plan = discover(samples,image,commands,{},"full",view["remaining"],route["offer"],
                    available=route["rebind"] != {"status":"withdrawn"},audit=audit)
    waiting = [item for item in audit if item["status"] == "missing_input"]
    require(len(waiting) == plan["counts"]["waiting"], "incomplete missing-input census")
    counts.update(waiting=len(waiting),attempts=plan["counts"]["attempted"])
    gaps = [item for item in waiting if item["trigger"] == "failure"]
    if not gaps:
        return
    blocks = {sites[0]:sites for sites,_ in prefix.groups()}
    fixed = np.array(list(blocks),dtype=np.int64)-1
    by_action, by_rows = defaultdict(list), defaultdict(list)
    for command in representatives(samples,image,commands):
        by_action[command[0]].append(command)
    for i,s in enumerate(samples):
        by_rows[s.command[0]].append(i)
    cache = {}
    for gap in gaps:
        k, button, old = gap["site"],gap["command_class"],gap["prior"]
        rows = tuple(i for i in by_rows[button] if samples[i].prior[k-1] == old)
        sources = [samples[i].event for i in rows]
        y = [int(samples[i].windows[-1][k-1]) for i in rows]
        require(len(set(y)) >= 2 and set(gap["conflict"]) <= set(sources)
                and gap["problem"] == digest([samples[0].before,button,blocks[k],old,0]),"foreign gap")
        counts["conflicts"] += 1
        if rows not in cache:
            # 当前操作坐标是唯一随参数变化的端口。只重算这一项的不同读数。
            values = np.array([samples[i].prior[fixed] for i in rows]).T
            columns, bindings = quotient(values,prefix.current[fixed],(fixed+1).tolist())
            clicks = [] if button != 6 else [
                int(samples[i].prior[samples[i].command[1]+prefix.width*samples[i].command[2]]) for i in rows]
            cache[rows] = values,columns,bindings,clicks
        values, columns, bindings, clicks = cache[rows]
        require(not np.any(np.all(values == y,axis=1)) and clicks != y,"working direct port classified as missing")
        groups = defaultdict(list)
        for command in by_action[button]:
            click = int(image[command[2],command[1]]) if button==6 else None
            groups[click].append(command)
        for click, commands in groups.items():
            cols, ports = columns,bindings
            if click is not None and len(set(clicks)) > 1:
                grouped = dict(zip(columns,bindings))
                signature = canonical([*clicks,click])
                grouped[signature] = [0,*grouped.get(signature,())]
                cols = sorted(grouped)
                ports = [grouped[c] for c in cols]
            counts.update(full_commands=len(commands),bindings=1,
                          before_columns=len(fixed)+int(button==6),after_columns=len(cols))
            yield (canonical(y),tuple(cols)),dict(problem=gap["problem"],conflict=gap["conflict"],
                prior=old,sites=blocks[k],commands=commands,ports=ports,sources=sources,
                alphabet=list(dict.fromkeys(y)))


def encode(columns, known):
    """相等列只传一次。引用号按首次出现递增，不能指向后续输入。"""
    new, refs = [], []
    for col in columns:
        if col not in known:
            known[col] = len(known)+1
            new.append(col)
        refs.append(known[col])
    return refs,new


def decode(stream):
    pool, known = [],set()
    for order,line in enumerate(stream,1):
        encoded = json.loads(line)
        require(encoded["id"] == order and encoded.keys() == {"id","columns","target","append"},
                "reordered or unknown equation")
        start = len(pool)
        for new in encoded.pop("append"):
            col = tuple(new)
            require(col not in known and col == canonical(col), "noncanonical or repeated column")
            known.add(col)
            pool.append(col)
        refs = encoded["columns"]
        require(all(type(ref) is int and 1 <= ref <= len(pool) for ref in refs)
                and [ref for ref in refs if ref > start] == list(range(start+1,len(pool)+1)),
                "unbound or unused column reference")
        columns = [pool[ref-1] for ref in refs]
        require(sorted(set(columns)) == columns, "noncanonical column order")
        yield dict(encoded,columns=columns)


def prepare(source, equations, contexts):
    known = {}
    counts, ids, unique, exposure = Counter(),{},set(),set()
    for meta, prior, view, prefix, item, observer in prefixes(source,counts):
        rows = []
        for key, context in obligations(prefix,prior,view,counts):
            if key not in ids:
                ids[key] = len(ids)+1
                refs, new = encode(key[1],known)
                counts.update(transmitted_columns=len(new),referenced_columns=len(refs))
                emit(equations,dict(id=ids[key],target=key[0],columns=refs,append=new))
            rows.append(dict(id=ids[key],**context))
            unique.add(context["problem"])
            exposure.add((context["problem"],tuple(context["sources"])))
        emit(contexts,dict(before=view["reads"][-1],decision=item["decision_hash"],rows=rows))
    return dict(counts,problems=len(unique),support_sets=len(exposure),equations=len(ids))


def verify_all(equations, answers):
    checked, counts = {}, Counter()
    for request,result in zip(decode(equations),map(json.loads,answers),strict=True):
        verify(request,result)
        checked[result["id"]] = (digest([request["target"],request["columns"]]),result)
        counts[result["status"]] += 1
        counts["programs"] += len(result["programs"])
        counts["deletions"] += sum(len(p["ports"]) for p in result["programs"])
        counts["rejected_anchors"] += len(result["blocked"])
    return checked, dict(counts)


def site(image, command, port, width):
    if port == 0:
        require(len(command) == 3 and command[0] == 6 and width>0 and len(image)%width==0
                and all(type(a) is int for a in command) and 0 <= command[1] < width
                and 0 <= command[2] < len(image)//width, "click outside its type")
        return int(image[command[2]*width+command[1]])
    require(1 <= port <= len(image), "foreign location")
    return int(image[port-1])


def apply(program, image, command, width):
    key = tuple(site(image,command,p,width) for p in program["ports"])
    return program["table"].get(key)


def rebind(prefix, case, command, checked):
    """由真实输入重造全部端口及同值关系，再执行匿名程序。点击的两轴均来自完整命令。"""
    ysite, prior = case["sites"][0],case["prior"]
    groups = {sites[0]:sites for sites,_ in prefix.groups()}
    require(groups[ysite] == case["sites"] and int(prefix.current[ysite-1]) == prior
            and command in case["commands"], "unbound object or command")
    rows = [s for s in prefix.samples if s.command[0]==command[0] and s.prior[ysite-1]==prior]
    y = [int(s.windows[-1][ysite-1]) for s in rows]
    require(case["sources"] == [s.event for s in rows] and len(set(y))>1
            and list(dict.fromkeys(y)) == case["alphabet"]
            and case["problem"] == digest([prefix.samples[0].before,command[0],case["sites"],prior,0]),
            "foreign label or detached source")
    width = prefix.width
    expected = defaultdict(list)
    for p in ([0] if command[0]==6 else []) + list(groups):
        history = [site(s.prior,s.command,p,width) for s in rows]
        require(history != y, "direct read existed")
        if len(set(history)) > 1:
            expected[canonical([*history,site(prefix.current,command,p,width)])].append(p)
    cols = sorted(expected)
    signature, result = checked[case["id"]]
    require(case["ports"] == [expected[x] for x in cols] and signature == digest([canonical(y),cols]),
            "unbound address or wrong abstract equation")
    fitted = {}
    for program in result["programs"]:
        ports = [case["ports"][k-1][0] for k in program["ports"]]
        table = {}
        for s,answer in zip(rows,y,strict=True):
            inputs = tuple(site(s.prior,s.command,p,width) for p in ports)
            require(table.setdefault(inputs,answer) == answer, "nonfunctional raw program")
        rule = dict(ports=ports,table=table)
        value = apply(rule,prefix.current,command,width)
        require(value == case["alphabet"][program["value"]-1] and value not in fitted,
                "changed factor after parameter binding")
        fitted[value] = rule
    return fitted


def price(choice, actual, peers, counts):
    """按整组比较。成员错误个数另列，缺少预测的机会不代填。"""
    wrong = sum(x != choice for x in actual)
    counts.update(comparable_unique=1,correct=int(not wrong),members=len(actual),wrong_members=wrong)
    for name,values in peers.items():
        if values is None:
            counts[name+"_missing"] += 1
            continue
        require(len(values)==len(actual), "partial comparison group")
        missed = sum(v != x for v,x in zip(values,actual,strict=True))
        label = ("both_wrong" if missed else "regressed") if wrong else ("improved" if missed else "both_right")
        counts[name+"_"+label] += 1
        counts[name+"_net_members"] += missed-wrong
    return wrong


def compare(source, contexts, checked, output):
    """只核对实际命令与候选坐标均相同的原件。历史检验没有投票权。"""
    games = {}
    first = {}
    contexts = map(json.loads,contexts)
    seen,paid,previous = set(),set(),{}
    scope_counts = Counter()
    for meta,prior,view,prefix,item,observer in prefixes(source,scope_counts):
        game, event = meta["game"],item["event"]
        counts = games.setdefault(game,Counter())
        command = list(action(event["action"]))
        context = next(contexts)
        require(context["before"] == event["before_ref"] and context["decision"] == item["decision_hash"],
                "shifted frozen equation")
        counts["prefixes"] += 1
        active = set()
        for row in context["rows"]:
            counts["bound_"+checked[row["id"]][1]["status"]] += 1
            if command not in row["commands"]:
                continue
            require(row["problem"] not in active, "double price for a complete command")
            active.add(row["problem"])
        cases = [r for r in context["rows"] if r["problem"] in active and command in r["commands"]]
        if not cases:
            observer.observe(event,view,prior,item["data"])
            continue
        counts["same_command_steps"] += 1
        focus = {r["sites"][0] for r in cases}
        image = prefix.current.reshape(-1,prefix.width)
        frozen = frozen_effects(prefix.samples,image,command,prefix=prefix,focus=focus)
        effects = {tuple(1+x+y*prefix.width for x,y in v["members"]):v["value"]
                   for v in frozen.values() if v["phase"] == 0}
        latest = next((s for s in reversed(prefix.samples) if list(s.command)==command),None)
        contracts = []
        for row in cases:
            sites = row["sites"]
            peers = dict(original=[effects.get(tuple(sites),row["prior"])]*len(sites),
                         unchanged=[row["prior"]]*len(sites),
                         latest=None if latest is None else [int(latest.windows[-1][k-1]) for k in sites])
            fitted = rebind(prefix,row,command,checked)
            origins = [observer.groups.get(s) for s in row["sources"]]
            prior_rule = previous.get((row["problem"],tuple(command)))
            previous_value = None
            if prior_rule and prior_rule["event"] in row["sources"]:
                previous_value = apply(prior_rule["rule"],prefix.current,command,prefix.width)
                peers["previous_factor"] = None if previous_value is None else [previous_value]*len(sites)
            contracts.append((row,fitted,peers,origins,prior_rule,previous_value,tuple(sites) in effects))
        # 已重建本次完整承诺、旧对照及来源。此处才读取当前响应。
        data = item["data"]
        observer.observe(event,view,prior,data)
        key = observer.groups[event["event_id"]]
        boundary = historical_boundary(prior,data,command[0])
        current = np.asarray(data["frame"][-1],dtype=np.uint8).ravel()
        overlap = key is not None and any(observer.groups.get(r)==key for r in view["reads"])
        for row,fitted,peers,origins,old,prior_value,explicit in contracts:
            verdict = checked[row["id"]][1]["status"]
            counts["same_"+verdict] += 1
            problem = row["problem"]
            match = (problem,key)
            state = (boundary if boundary != "continuous" else "overlap" if overlap else
                     "unknown" if key is None or None in origins else "duplicate" if match in paid else "separate")
            reference = "named" if explicit else "unchanged"
            record = dict(game=game,reference=reference,sequence=event["sequence"],event=event["event_id"],before=event["before_ref"],
                          decision=item["decision_hash"],receipt=item["event_hash"],command=command,
                          id=row["id"],problem=problem,sites=row["sites"],sources=row["sources"],
                          origins=origins,confirmation=key,choices=sorted(fitted),status=verdict,state=state,
                          actual=None,net=None,prior_value=prior_value)
            counts[state] += 1
            if state=="separate":
                paid.add(match)
                actual = [int(current[k-1]) for k in row["sites"]]
                record.update(actual=actual,peers=peers,latest_event=None if latest is None else latest.event)
                counts["separate_"+verdict] += 1
                counts[reference+"_reference"] += 1
                counts["separate_members"] += len(actual)
                counts["original_correct_all"] += int(peers["original"]==actual)
                if len(fitted)==1:
                    choice,rule = next(iter(fitted.items()))
                    errors = price(choice,actual,peers,counts)
                    net = int(errors==0)-int(peers["original"]==actual)
                    record.update(wrong=errors,net=net,ports=rule["ports"])
                    counts["net_groups"] += net
                    counts[reference+"_reference_unique"] += 1
                    counts[reference+"_reference_improved"] += int(net>0)
                    counts[reference+"_reference_regressed"] += int(net<0)
                    counts[reference+"_reference_net"] += net
                    seen.add((game,problem))
                    if "previous_factor" in peers:
                        record["previous_event"] = old["event"]
                        counts["later_same_problem"] += 1
                        if old["errors"]:
                            counts["after_error"] += 1
                            counts["after_error_correct"] += int(not errors)
                            counts["after_error_old_worse"] += int(not errors and prior_value is not None
                                                                  and any(v!=prior_value for v in actual))
                    previous[problem,tuple(command)] = dict(event=record["event"],rule=rule,errors=errors)
                    first.setdefault("improved" if net>0 else "regressed" if net<0 else "tie",record)
            emit(output,record)
    require(next(contexts,None) is None, "unconsumed searches")
    total = Counter()
    for paid_counts in games.values():
        total.update(paid_counts)
    return dict(games=games,counts=total,priced_problems=len(seen),first=first,
                source_counts=scope_counts,issued=0,causal_credit=False,online_use=False)


def stats(results):
    """整组分母和当前主线差值，保留缺答、负值和无机会游戏。"""
    def rates(counts):
        n, answered = counts.get("separate",0),counts.get("separate_unique",0)
        total = sum(counts.get("separate_"+state,0) for state in ("inconsistent","unseen","ambiguous","unique"))
        net = counts.get("original_improved",0)-counts.get("original_regressed",0)
        require(n == total and answered == counts.get("comparable_unique",0)
                and net == counts.get("net_groups",0), "unbalanced group comparisons")
        hits = counts.get("correct",0)
        return dict(separate=n,answered=answered,correct=hits,coverage=answered/n if n else None,
                    accuracy=hits/answered if answered else None,fulfilled=hits/n if n else None,
                    paired_net=net,paired_margin=net/answered if answered else None)
    by_game = {k:rates(v) for k,v in results["games"].items()}
    margins = [v["paired_margin"] for v in by_game.values() if v["paired_margin"] is not None]
    nets = [v["paired_net"] for v in by_game.values() if v["paired_margin"] is not None]
    return dict(by_game=by_game,total=rates(results["counts"]),
                net_without_largest=sum(nets)-max(nets) if len(nets)>1 else None,
                games_with_comparison=len(margins),mean=sum(margins)/len(margins) if margins else None,
                worst=min(margins,default=None),
                mean_without_largest=(sum(margins)-max(margins))/(len(margins)-1) if len(margins)>1 else None)


def identity():
    files = (Path(__file__).resolve(),Path(__file__).resolve().with_suffix(".jl"),
             ROOT/"tests/bench/v22_experiment_admission.py",ROOT/"tests/bench/v22_experiment_records.py",
             ROOT/"scripts/v22_search_experiments.py",ROOT/"scripts/v22_generated_reads.py",
             ROOT/"scripts/v22_generated_routes.py")
    def git(*args):
        return subprocess.check_output(["git",*args],cwd=ROOT,text=True).strip()
    return dict(build=git("rev-parse","HEAD"),modified=bool(git("status","--porcelain")),
                programs={str(f.relative_to(ROOT)):raw_hash(f) for f in files})


def main(source, output, expected):
    require(raw_hash(source) == expected,"changed public export")
    build = identity()
    output.mkdir(parents=True,exist_ok=False)
    equations, contexts = output/"inputs.jsonl",output/"bindings.jsonl.gz"
    answers, checked_path = output/"proofs.jsonl",output/"checked.jsonl"
    log = output/"native.log"
    from io import TextIOWrapper
    start = perf_counter_ns()
    with gzip.open(source,"rb") as src, equations.open("x") as sink, contexts.open("xb") as archive, \
            gzip.GzipFile(filename="",mode="wb",fileobj=archive,mtime=0,compresslevel=2) as z, \
            TextIOWrapper(z,encoding="utf-8") as body:
        evidence = prepare(src,sink,body)
    require(evidence["sessions"] > 0 and evidence.get("equations",0) > 0,"no archived conflicts")
    frozen = dict(source=expected,inputs=raw_hash(equations),bindings=raw_hash(contexts),
                  implementation=build,scope=evidence)
    registration = output/"inputs.json"
    with registration.open("x") as f:
        emit(f,frozen)
    pin = raw_hash(registration)
    ready = perf_counter_ns()
    runtime = runtime_paths(ROOT)
    command = julia_command(ROOT,runtime,"-O0","--compiled-modules=existing",
                            str(Path(__file__).resolve().with_suffix(".jl")),str(equations.resolve()),
                            str(answers.resolve()),pin)
    with log.open("xb") as f:
        subprocess.run(command,cwd=ROOT,env=julia_environment(runtime),stdout=f,stderr=f,check=True)
    returned = perf_counter_ns()
    proof = raw_hash(answers)
    native, = [json.loads(s) for s in log.read_text().splitlines() if s.startswith('{"count":')]
    require(native["count"] == evidence["equations"] and native["inventory"]["digest"] != "reference",
            "missing native evidence")
    with equations.open() as eq, answers.open() as receipt:
        checked, validations = verify_all(eq,receipt)
    verified = perf_counter_ns()
    with gzip.open(source,"rb") as src, gzip.open(contexts,"rt") as bindings, checked_path.open("x") as out:
        results = compare(src,bindings,checked,out)
    settled = perf_counter_ns()
    counts = results["counts"]
    require(len(results["games"]) == evidence["sessions"]
            and all(results["source_counts"][k] == evidence[k] for k in results["source_counts"])
            and sum(counts["bound_"+s] for s in ("unique","inconsistent","ambiguous","unseen")) == evidence["bindings"]
            and raw_hash(registration) == pin and raw_hash(answers) == proof and identity() == build
            and raw_hash(source) == expected and raw_hash(contexts) == frozen["bindings"]
            and raw_hash(equations) == frozen["inputs"],"altered disclosure or incomplete verification")
    report = dict(schema=1,registration=pin,inputs=frozen,proofs=proof,log=raw_hash(log),
                  native=native,validations=validations,checked=raw_hash(checked_path),results=results,
                  groups=stats(results),runtime_ns=dict(prepare=ready-start,native=returned-ready,
                       verify=verified-returned,settle=settled-verified),formal_acceptance=False)
    with (output/"summary.json").open("x") as f:
        emit(f,report)
    print(output/"summary.json",raw_hash(output/"summary.json"),report["groups"]["total"])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--sha256",required=True)
    args = parser.parse_args()
    main(args.source,args.output,args.sha256)
