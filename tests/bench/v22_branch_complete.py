"""Exact two-field comparator on all paid, unpaid and unknown caller opportunities."""
from collections import defaultdict, Counter
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import file_digest, ROOT
from scripts.v22_operational import require
from tests.bench.v22_branch_audit import IDENTITY, RECORD
from tests.bench.v22_branch_cost import inputs, instruction, compiled, direct
from tests.bench.v22_branch_extension import REPORT
from tests.bench.v22_branch_search import attach,value
from tests.bench.v22_ordered_query import bind
from tddesc_tools.run import julia_command,julia_environment,runtime_paths


@dataclass(frozen=True)
class Table:
    fields: tuple
    contains: set
    heads: set
    width: int
    answer: dict
    early: dict
    misses: set
    hits: tuple


def compile_table(b):
    require(len(b.fields)==len(set(b.fields))==2 and 0 not in b.fields and b.rows,
            "not a bound pair")
    matrix=[]
    masks=defaultdict(set)
    result={}
    for r,f,y in zip(b.rows,b.raw,b.labels,strict=True):
        h=r[0]
        x,z=(value(r,f,p) for p in b.fields)
        require(-1 not in (h,x,z) and result.setdefault((h,x,z),y)==y,
                "incomplete or ambiguous demonstration")
        matrix.append((h,x,z))
        masks[h,1,x].add(y)
        masks[h,2,z].add(y)
    single={k:next(iter(vals)) for k,vals in masks.items() if len(vals)==1}
    alternatives=defaultdict(set)
    for (h,i,v),y in single.items():
        alternatives[h,i].add(y)
    early={k:y for k,y in single.items() if not alternatives[k[0],3-k[1]].difference((y,))}
    heads={r[0] for r in b.rows}
    missed={(h,i) for h in heads for i in (1,2) if not alternatives[h,3-i]}
    hits=tuple(sum((r[0],i,r[i]) in early for r in matrix) for i in (1,2))
    result.update({(h,i,v,0):y for (h,i,v),y in single.items()})
    return Table(tuple(b.fields),set(masks),heads,len(b.rows[0]),result,early,missed,hits)


def plan(c,mode,initial):
    if mode=="old":
        return 1
    if mode in ("learned","adaptive"):
        require(initial in (1,2),"missing induction")
        return initial
    if mode in ("trained","local"):
        return 2 if c.hits[1]>c.hits[0] else 1
    raise ValueError("unknown order")


def immediate(c,h,i,x):
    return (h,i,x) in c.early or ((h,i) in c.misses and (h,i,x) not in c.contains)


def predict(c,q,f,i):
    require(i in (1,2),"unknown axis")
    if len(q)!=c.width or q[0] not in c.heads:
        return None,()
    h=q[0]
    p=c.fields[i-1]
    x=value(q,f,p)
    if immediate(c,h,i,x):
        return c.early.get((h,i,x)),(p,)
    j=3-i
    r=c.fields[j-1]
    z=value(q,f,r)
    a=c.answer.get((h,i,x,0))
    b=c.answer.get((h,j,z,0))
    if a is not None and b is not None:
        y=a if a==b else None
    elif a is not None or b is not None:
        y=a if a is not None else b
    else:
        y=c.answer.get((h,x,z) if i==1 else (h,z,x))
    return y,(p,r)


def adjust(c,i,read,row,screen):
    if len(read)<2:
        return i
    j=3-i
    return j if immediate(c,row[0],j,value(row,screen,c.fields[j-1])) else i


def learn():
    require(file_digest(RECORD)==IDENTITY,"unsealed demonstrations")
    rule=instruction(json.loads(RECORD.read_bytes()))
    require(sorted(rule["program"])==[1,2],"unbound teacher")
    return rule["program"][0]


MODES=("direct","old","fixed","trained","local","learned","adaptive")


def campaign(root):
    report=json.loads((root/"report.json").read_bytes())
    require(file_digest(root/"report.json")==REPORT and file_digest(RECORD)==IDENTITY,
            "unsealed development archive")
    ids={}
    def add(image):
        return ids.setdefault(image,len(ids)+1)
    teachers=[]
    spec=json.loads(RECORD.read_bytes())
    for w in spec["proofs"][:2]:
        x=w["source"]
        source=x["origins"]
        task=dict(rows=source["rows"],labels=source["labels"],old=source["old"],
                  raw=[add(bytes.fromhex(f)) for f in x["raw"]])
        teachers.append(dict(example=task,row=x["probe"],image=add(bytes.fromhex(x["visible"])),
                             role=x["role"],roots=x["roots"],actual=x["actual"]))
    captured={}
    groups=[]
    for game in spec["cohort"]:
        require(file_digest(root/(game+".json"))==report["games"][game],"changed game")
        cases,steps=inputs(root,game)
        captured[game]=cases,steps
        task_id={key:i for i,key in enumerate(cases,1)}
        tasks=[dict(rows=r,labels=y,old=p,raw=[add(f) for f in imgs]) for r,y,p,imgs in cases.values()]
        queries=[dict(case=task_id[t],row=q,image=add(f)) for t,_,q,f,*_ in steps]
        groups.append(dict(tasks=tasks,queries=queries))
    return captured,dict(pictures=[f.hex() for f in ids],teachers=teachers,sets=groups)


def replay(record,answers,initial):
    cases,steps=record
    tables={}
    direct_table={}
    for key,t in cases.items():
        b=attach(*t)
        tables[key]=compile_table(b)
        direct_table[key]=compiled(b)
    cost={m:Counter() for m in MODES}
    order=defaultdict(dict)
    shared=Counter()
    for j,(key,reader,q,f,actual,issued,consensus,original,_,_) in enumerate(steps):
        c=tables[key]
        required=2
        reference=direct(direct_table[key],q,f)
        require(reference==(consensus,2),"eager closure mismatch")
        for mode in MODES:
            if mode=="direct":
                y,i,read,next_axis=consensus,1,c.fields,1
            else:
                i=order[mode].setdefault(key,2 if mode=="fixed" else plan(c,mode,initial))
                y,read=predict(c,q,f,i)
                next_axis=adjust(c,i,read,q,f) if mode in ("adaptive","local") else i
                order[mode][key]=next_axis
            require(y==consensus and answers[mode][j]==[y,i,len(read),next_axis],"changed result or order")
            n=cost[mode]
            n["reads"]+=len(read)
            n["command"]+=sum(p in (1,6) for p in read)
            n["neighborhood"]+=sum(p>0 and p not in (1,6) for p in read)
            n["screen"]+=sum(p<0 for p in read)
            n["switched"]+=int(i!=next_axis)
            n["single"]+=int(len(read)==1)
            required=min(required,len(read))
        shared["oracle_lower_bound"]+=required
        shared["opportunities"]+=1
        status="missing" if y is None else "unknown" if actual is None else (
            "correct" if y==actual else "wrong")
        shared[status]+=1
        if y!=issued:
            difference="extra" if issued is None else "lost" if y is None else "changed"
            shared[difference+"_"+status]+=1
        if y!=original:
            shared["difference_from_frozen_"+status]+=1
    require(all(len(answers[m])==len(steps) for m in MODES),"unaccounted call")
    require(answers["fixed"]==answers["learned"],"different same-order macro")
    return dict(counts=shared,work=cost,tasks=len(cases))


def summarize(cases):
    keys=list(cases)
    def total(selected):
        cost={m:Counter() for m in MODES}
        counts=Counter()
        for g in selected:
            counts.update(cases[g]["counts"])
            for m in MODES:
                cost[m].update(cases[g]["work"][m])
        return dict(counts=counts,work=cost,games=selected,tasks=sum(cases[g]["tasks"] for g in selected))
    best=max(keys[1:],key=lambda k:cases[k]["work"]["local"]["reads"]-cases[k]["work"]["adaptive"]["reads"])
    improved=max(keys[1:],key=lambda k:cases[k]["counts"].get("extra_correct",0))
    return dict(prefix=total(keys[:1]),new=total(keys[1:]),omitted=best,extra_omitted=improved,
                without_largest=total([g for g in keys[1:] if g!=best]),
                without_extra_game=total([g for g in keys[1:] if g!=improved]))


def run(root,output):
    from statistics import median
    output.mkdir()
    data,payload=campaign(root)
    initial=learn()
    source=output/"visible.json"
    bind(source,payload,True)
    runtime=runtime_paths(ROOT)
    command=julia_command(ROOT,runtime,"-O2",str(Path(__file__).with_suffix(".jl")),str(source))
    bind(output/"launch.json",command,True)
    with (output/"worker.log").open("xb") as log:
        raw=subprocess.run(command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=log,cwd=ROOT,
                           env=julia_environment(runtime),check=True)
    native=json.loads(raw.stdout)
    require(native["order"]==initial,"different induction")
    output_trace=output/"native.json"
    bind(output_trace,native,True)
    games={}
    for i,(g,record) in enumerate(data.items()):
        k,j=("new",i-1) if i else ("prefix",0)
        games[g]=replay(record,{m:native[k]["answers"][m][j] for m in MODES},initial)
    times={}
    for k in ("prefix","new"):
        times[k]={m:dict(elapsed_ns=native[k]["cost"][m],median_ns=median(native[k]["cost"][m]),
                         allocated_bytes=median(native[k]["allocations"][m])) for m in MODES}
    report=dict(report=REPORT,engine="native_conditional_closure",signature=file_digest(source),
                teacher=IDENTITY,order=initial,times=times,cases=games,**summarize(games))
    for label in ("prefix","new","without_largest","without_extra_game"):
        r=report[label]
        print(label,r["counts"],{m:n["reads"] for m,n in r["work"].items()},flush=True)
    print("validated",bind(output/"report.json",report,True))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    run(**vars(parser.parse_args()))
