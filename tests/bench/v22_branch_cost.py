"""Matched obligations. Compare optimized unlearned closure, a fixed order and active feedback.

This is an isolated Python cost comparison on prior confirmed frames, not a
native end-to-end speed claim. The actual wire and process costs stay separate.
"""
from collections import Counter
from dataclasses import dataclass
import gzip
import json
from pathlib import Path
from statistics import median
from time import process_time_ns

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require
from tests.bench.v22_branch_audit import IDENTITY,RECORD
from tests.bench.v22_branch_outcomes import RECOVERY,grid,rolls
from tests.bench.v22_branch_search import attach,instantiate,recover,teach,transport,value
from tests.bench.v22_branch_transfer import attestation
from tests.bench.v22_ordered_panel import encode


@dataclass
class Cache:
    fields: tuple
    heads: set
    singles: tuple
    joined: dict


def compiled(b):
    # All four admissible two-field programs. Their nonempty candidate set
    # is exactly the union of the full match and both singleton prefix matches.
    left,right=b.fields
    ab={}
    a,c={},{}
    for r,f,y in zip(b.rows,b.raw,b.labels):
        h=r[0]
        x,z=value(r,f,left),value(r,f,right)
        for t,v in ((a,x),(c,z)):
            if t.setdefault((h,v),y)!=y:
                t[h,v]=None
        require(ab.setdefault((h,x,z),y)==y,"nonfunctional full table")
    return Cache(b.fields,{r[0] for r in b.rows},(a,c),ab)


def direct(c,q,f):
    if q[0] not in c.heads:
        return None,0
    a,b=c.fields
    h=q[0]
    x,z=value(q,f,a),value(q,f,b)
    v=c.singles[0].get((h,x))
    w=c.singles[1].get((h,z))
    if v is not None:
        return (v if w is None or v==w else None),2
    if w is not None:
        return w,2
    return c.joined.get((h,x,z)),2


def bind(b,rule):
    seq=rule["program"]
    problem=instantiate(b,rule["shape"])
    fields=tuple(problem.fields[abs(p)-1] for p in seq)
    tables=[]
    for i,p in enumerate(seq):
        branch={}
        for r,f,y in zip(b.rows,b.raw,b.labels):
            key=(r[0],*(value(r,f,j) for j in fields[:i+1]))
            if p<0 or branch.setdefault(key,y)!=y:
                branch[key]=None
        tables.append(branch)
    return fields,tables,rule.get("transport")


def apply(c,b,q,f):
    fields,tables,axis=c
    if axis:
        y=transport(b,q,f,axis)
        if y is not None:
            return y,2
    key=(q[0],)
    for i,p in enumerate(fields,1):
        key=(*key,value(q,f,p))
        t=tables[i-1]
        if key not in t or t[key] is not None:
            return t.get(key),2 if axis else i
    return None,len(fields)


def price(results):
    measured=[expected==actual for expected,actual,issued,n in results if actual is not None and expected is not None]
    delivered=sum(v[0] is not None for v in results)
    return dict(calls=len(results),reads=sum(v[3] for v in results),delivered=delivered,
                measured=len(measured),correct=sum(measured),wrong=len(measured)-sum(measured),
                unknown=delivered-len(measured),absent=len(results)-delivered,
                equal=sum(v[0]==v[2] for v in results))


def rotations(keys):
    return [keys[i:]+keys[:i] for i in range(len(keys))]


def instruction(spec):
    contributions=[]
    for w in spec["proofs"][:2]:
        x=w["source"]
        t=x["origins"]
        b=attach(t["rows"],t["labels"],t["old"],[bytes.fromhex(f) for f in x["raw"]])
        terms=teach(b,x["probe"],x["actual"],bytes.fromhex(x["visible"]))
        contributions.append(dict(role=x["role"],roots=x["roots"],terms=terms))
    return dict(program=attestation(*contributions),shape=())


def inputs(root,game):
    trace=root/(game+".jsonl.gz")
    material=json.loads((root/(game+".json")).read_bytes())
    require(file_digest(trace)==material["wire"],"changed capture")
    history,requests={},{}
    actions=[]
    prior=None
    with gzip.open(trace) as f:
        for step,a,b,c in rolls(map(json.loads,f)):
            result=grid(b["frame"])
            if step:
                issued=a["packet"]
                closed=c["closed"]
                event=closed["paid"]["event"]
                eligible=closed["boundary"]=="continuous" and event==closed["paid"]["group"]
                for t in issued["introduced"]:
                    x=t["basis"]
                    requests[t["name"]]=(x["rows"],x["labels"],x["old"],tuple(history[e] for e in x["events"]))
                for r,payment in zip(issued["rows"],c["calls"]["outcomes"],strict=True):
                    actual=int(result[r["member"]-1]==r["row"][0]) if eligible else None
                    actions.append((r["name"],r["instance"],tuple(r["row"]),prior,actual,r["answer"],
                                    r["proof"]["direct"],r["proof"]["new"],r["proof"]["joined"],
                                    payment["amendment"]))
                history[event]=prior
            prior=result
    return requests,actions


def compare(data,spec,mode):
    rule=instruction(spec) if mode in ("learned","revision") else None
    results=[]
    counters=Counter()
    for tasks,actions in data:
        bases,models,local,observed={},{},{},{}
        for task,key,q,f,actual,issued,consensus,original,global_value,feedback in actions:
            if task not in bases:
                b=attach(*tasks[task])
                bases[task]=b
                models[task]=compiled(b) if not rule else bind(b,rule)
                counters["bound"]+=1
            b=bases[task]
            c=models[task]
            if mode=="direct":
                y,n=direct(c,q,f)
                require(y==consensus,"optimized direct closure disagrees with exhaustive terms")
            elif mode=="joined":
                a,z=c.fields
                y,n=c.joined.get((q[0],value(q,f,a),value(q,f,z))),2
                require(y==global_value,"changed full projection")
            elif mode=="fixed":
                a,z=c.fields
                x=value(q,f,z)
                y=c.singles[1].get((q[0],x))
                n=1
                if y is None and (q[0],x) in c.singles[1]:
                    y=c.joined.get((q[0],value(q,f,a),x))
                    n+=1
                require(y==original,"different same-order direct lookup")
            else:
                y,n=apply(local.get(key,c),b,q,f)
                require(y==(issued if mode=="revision" else original),"different compiled prediction")
            results.append((y,actual,issued,n))
            if mode=="revision" and actual is not None and y is not None:
                observations=observed.setdefault(key,[])
                observations.append((q,f,actual))
                if y!=actual:
                    counters["retired"]+=1
                    changed=recover(b,observations,parent=rule["program"])
                    require(encode(changed)==encode(feedback["rule"]),"different feedback search")
                    if changed:
                        counters["repaired"]+=1
                        local[key]=bind(b,changed)
                    else:
                        local[key]=None
    return dict(price(results),**counters)


def run(root,dest):
    spec=json.loads(RECORD.read_bytes())
    report=json.loads((root/"report.json").read_bytes())
    require(report["identity"]==IDENTITY and report["continuation"]==RECOVERY,"wrong cohort")
    data=[]
    for g in spec["cohort"]:
        require(report["games"][g]==file_digest(root/(g+".json")),"different game summary")
        data.append(inputs(root,g))
    keys=("joined","direct","fixed","learned","revision")
    result={}
    for name,selected in (("prefix",data[:1]),("new",data[1:])):
        expected={mode:compare(selected,spec,mode) for mode in keys}
        times={mode:[] for mode in keys}
        for order in rotations(keys):
            for mode in order:
                start=process_time_ns()
                actual=compare(selected,spec,mode)
                times[mode].append(process_time_ns()-start)
                require(actual==expected[mode],"outcome drift across repeated replay")
        result[name]={mode:dict(expected[mode],cpu_ns=times[mode],median_ns=median(times[mode])) for mode in keys}
        print(name,{m:(r["reads"],r["correct"],r["wrong"],r["median_ns"]) for m,r in result[name].items()},flush=True)
    output=dict(report=file_digest(root/"report.json"),engine="independent_python_cpu",groups=result)
    with dest.open("x") as stream:
        stream.write(encode(output)+"\n")
    print("benchmark",file_digest(dest))


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("dest",type=Path)
    run(**vars(p.parse_args()))
