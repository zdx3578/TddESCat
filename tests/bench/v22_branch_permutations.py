"""Verify original auxiliary predictions and two limits of finite projection grammars."""
from collections import Counter,defaultdict
from functools import reduce
import gzip
import json
from operator import xor
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import digest,require
from tests.bench.v22_branch_audit import RECORD,IDENTITY,certificate,role_matrix
from tests.bench.v22_branch_extension import REPORT
from tests.bench.v22_branch_outcomes import (
    check,check_transfer,grid,raw_uses,rolls,
)
from tests.bench.v22_ordered_query import bind


def compare(prior,next_value,actual):
    if actual is None:
        return "unknown"
    if next_value is None:
        return "absent" if prior is None else "lost_correct" if prior==actual else "lost_wrong"
    if prior is None:
        return "new_correct" if next_value==actual else "new_wrong"
    if prior==next_value:
        return "tied_correct" if prior==actual else "tied_wrong"
    return "gain" if next_value==actual else "loss"


def binary_completion(matrix,labels):
    """Binary parity as a deliberately unlearned, constant-work comparator."""
    require(len(labels)==3 and len(matrix)==4 and set(labels)=={0,1}
            and len({r[0] for r in matrix})==1 and all(len(r)==3 for r in matrix),
            "unlicensed labelled rectangle")
    cells={(r[1],r[2]) for r in matrix[:3]}
    require(len(cells)==3,"duplicated corners")
    key=tuple(matrix[-1][1:])
    if key in cells or -1 in key:
        return
    added=cells|{key}
    if len({x for x,y in added})==len({y for x,y in added})==2:
        return reduce(xor,labels)


def quotient_closure(rows,y,frames,q,visible):
    """Every finite column subset becomes one mask of distinct equality classes."""
    n=len(rows)
    require(n==len(y)==len(frames) and n>1,"bad demonstration count")
    full=[tuple(r)+tuple(f) for r,f in zip([*rows,q],[*frames,visible],strict=True)]
    classes=defaultdict(list)
    for j,xs in enumerate(zip(*full,strict=True)):
        if not j or -1 in xs[:-1]:
            continue
        partition={}
        # Use a bit mask of coinciding rows per candidate data value.
        for i,x in enumerate(xs):
            partition[x]=partition.get(x,0)|(1<<i)
        code=tuple(partition[x] for x in xs)
        classes[code].append(j if j<len(q) else len(q)-1-j)
    basis=list(classes)
    require(len(basis)<=18,"unregistered exponential frontier")
    def separate(mask):
        cells=defaultdict(set)
        def key(i):
            return (full[i][0],*(c[i] for j,c in enumerate(basis) if (mask>>j)&1))
        for i in range(n):
            cells[key(i)].add(y[i])
        values=cells.get(key(n),set())
        return all(len(s)==1 for s in cells.values()),next(iter(values)) if len(values)==1 else None
    limit=1<<len(basis)
    complete,_=separate(limit-1)
    uniform=Counter()
    prefix=Counter()
    for mask in range(limit):
        safe,v=separate(mask)
        if v is not None:
            if complete:
                prefix[v]+=1
            if safe:
                uniform[v]+=1
    return dict(classes=len(basis),masks=limit,columns=sum(map(len,classes.values())),
                groups=[dict(equality=key,first=vs[0],count=len(vs)) for key,vs in classes.items()],
                uniform=sorted(uniform),prefix=sorted(prefix),uniform_masks=dict(uniform),
                prefix_masks=dict(prefix))


def obstruction(rows,y,frames,q,visible,wanted):
    """A rival with the opposite label matches every usable field of a witness."""
    matrix=[[*r,*f] for r,f in zip(rows,frames,strict=True)]
    query=[*q,*visible]
    require(all(len(r)==len(query) for r in matrix),"different domain")
    legal=[p for p in range(1,len(query)) if query[p]!=-1 and all(r[p]!=-1 for r in matrix)]
    proof=[]
    for i,row in enumerate(matrix):
        if y[i]!=wanted or row[0]!=q[0]:
            continue
        match=[p for p in legal if row[p]==query[p]]
        rivals=[j for j,x in enumerate(matrix) if y[j]!=wanted and x[0]==q[0]
                and all(x[p]==query[p] for p in match)]
        require(rivals,"a prefix can isolate this outcome")
        proof.append(dict(witness=i,compatible=len(match),blocked_by=rivals))
    return proof


def measure(counter,label,value,actual):
    if value is None:
        counter[label+"_absent"]+=1
    elif actual is None:
        counter[label+"_unknown"]+=1
    else:
        counter[label+("_correct" if value==actual else "_wrong")]+=1


def review_one(game,root,spec,slot):
    # Recheck action order, original V7 caller, raw members, measured cache
    # returns, all selected and rejected counterexamples before counting.
    verified=check(game,root,spec,slot)
    counts=Counter()
    pictures={}
    tasks={}
    prior=defaultdict(list)
    witnesses=[]
    indexes={}
    evidence={}
    timeline={}
    with gzip.open(root/(game+".jsonl.gz")) as raw:
        for step,dispatch,after,paid in rolls(map(json.loads,raw)):
            if not step:
                preceding=grid(after["frame"])
                continue
            issue=dispatch["packet"]
            for addition in issue["introduced"]:
                tasks[addition["name"]]=addition["basis"]
            approved=raw_uses(issue["issue"])
            received=grid(after["frame"])
            audit=paid["closed"]
            event=audit["paid"]["event"]
            timeline[event]=step
            eligible=event==audit["paid"]["group"] and audit["boundary"]=="continuous"
            for r,item in zip(issue["rows"],paid["calls"]["outcomes"],strict=True):
                n=r["member"]
                key=r["instance"]
                q=r["row"]
                old=r["answer"]
                require((q[0],n) in approved and key==item["key"],"different live obligation")
                truth=int(q[0]==received[n-1]) if eligible else None
                require(item["actual"]==(truth if old is not None else None),"changed settlement")
                task=tasks[r["name"]]
                rows,y=task["rows"],task["labels"]
                frames=[pictures[e] for e in task["events"]]
                ports=r["fields"][:2]
                matrix=role_matrix(rows,frames,q,preceding,ports)
                parity=binary_completion(matrix,y)
                if parity is not None:
                    minority=next(t for t in y if y.count(t)==1)
                    require(minority==parity and parity!=r["proof"]["new"],
                            "registered completion differs from the minority macro")
                proof=r["proof"]
                require(proof["transports"]==[parity,parity]==[check_transfer(matrix,y,i) for i in (1,2)],
                        "different auxiliary pre-action term")
                marker=(r["name"],step,tuple(q))
                if marker not in evidence:
                    evidence[marker]=certificate(rows,y,frames,q,preceding)
                exact=evidence[marker]
                require(exact["global_values"]==proof["full"]["answers"],"changed projection support")
                previous=prior[key]
                contradicted=[x["step"] for x in previous if x["transported"]!=x["actual"]]
                transported=parity if parity is not None else proof["new"]
                prior_paid=old is not None and truth is not None
                counts["cases"]+=1
                if key in indexes:
                    indexes[key]["subsequent"].append(dict(step=step,program=r["source"],answer=old,
                                                            paid=item["actual"],event=event))
                counts["independent"]+=int(eligible)
                counts["had_prior_mismatch"]+=int(bool(contradicted))
                for label,z in dict(original=old,parity=parity,frozen=proof["new"],closure=proof["direct"],
                                    transported=transported,
                                    guarded=proof["new"] if contradicted else transported).items():
                    measure(counts,label,z,truth)
                counts["compared_"+compare(old,transported,truth)]+=1
                if prior_paid:
                    counts["primary_"+compare(old,transported,truth)]+=1
                if truth is not None:
                    counts["uniform_excludes"]+=int(truth not in exact["global_values"])
                    counts["prefix_excludes"]+=int(truth not in exact["prefix_values"])
                    if truth==parity and truth not in exact["prefix_values"]:
                        all_terms=quotient_closure(rows,y,frames,q,preceding)
                        require(all_terms["uniform"]==exact["global_values"] and
                                all_terms["prefix"]==exact["prefix_values"] and
                                all_terms["columns"]==exact["legal"],"subset disagreement")
                        counts["outside_prefix"]+=1
                        witnesses.append(dict(game=game,step=step,event=event,member=n,instance=key,
                            issued_by=r["source"],program=r["rule"],inputs=task,ports=ports,
                            at_steps=[timeline[e] for e in task["events"]],query=q,action=dispatch["command"],
                            source=[f.hex() for f in frames],before=preceding.hex(),received=received.hex(),
                            commit=digest(issue),signed=proof["transports"],matrix=matrix,actual=truth,
                            primary=old,other=r["controls"],counterexample=item["amendment"],
                            maximal=exact,quotient=all_terms,earlier=list(previous),violated=contradicted,
                            obstruction=obstruction(rows,y,frames,q,preceding,truth),subsequent=[]))
                        indexes[key]=witnesses[-1]
                if prior_paid:
                    prior[key].append(dict(step=step,query=q,actual=truth,expected=old,
                                           auxiliary=parity,transported=transported,event=event))
            pictures[event]=preceding
            preceding=received
    baseline=verified["counts"]
    for original,recovered in (("supported","original_correct"),("refuted","original_wrong"),
                               ("unknown","original_unknown"),("selected","cases")):
        require(baseline[original]==counts[recovered],"independent audit denominator mismatch")
    return counts,witnesses


def run(root,output):
    spec=json.loads(RECORD.read_bytes())
    summary=json.loads((root/"report.json").read_bytes())
    require(file_digest(RECORD)==IDENTITY and file_digest(root/"report.json")==REPORT,"unsealed cohort")
    games={}
    examples=[]
    for slot,g in enumerate(spec["cohort"]):
        require(file_digest(root/(g+".json"))==summary["games"][g],"changed episode")
        games[g],cases=review_one(g,root,spec,slot)
        examples.extend(cases)
        print(g,games[g]["cases"],len(cases),flush=True)
    def aggregate(keys):
        counts=Counter()
        for g in keys:
            counts.update(games[g])
        return dict(games=keys,counts=counts)
    keys=list(games)
    report=dict(source=REPORT,summary=games,witnesses=examples,prefix=aggregate(keys[:1]),
                new=aggregate(keys[1:]),without_witnesses=aggregate(
                    [g for g in keys if g not in {e["game"] for e in examples}]))
    print("validated",bind(output,report,not output.exists()))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("output",type=Path)
    run(**vars(parser.parse_args()))
