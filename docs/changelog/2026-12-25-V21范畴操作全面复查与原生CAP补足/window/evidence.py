"""Join only earlier confirmed public observations with pre-dispatch commitments."""
from collections import defaultdict,Counter
from pathlib import Path
import csv,gzip,json,sys,hashlib
import numpy as np

live,output=map(Path,sys.argv[1:])
adds={}
for line in (output/"added.txt").read_text().splitlines():
    game,step,command,rows,*changes=line.split()
    adds[game,int(step)]=(tuple(map(int,command.split(","))),rows.split(","),
                         [tuple(map(int,edit.split(","))) for edit in changes])
rows={(row["game"],int(row["step"])):row for row in csv.DictReader((output/"continuous.csv").open())}
stats=Counter()
evidence=[]
read=0
inputs={}
for path in sorted(live.glob("*.jsonl.gz")):
    game=path.name.split(".")[0]
    inputs[path.name]=hashlib.sha256(path.read_bytes()).hexdigest()
    hist={}
    pending=None
    for item in map(json.loads,gzip.open(path)):
        kind,step,value=item["kind"],item["number"],item["value"]
        if kind=="dispatch":
            read+=1
            command=tuple(value["action"])
            if (game,step) not in adds:
                continue
            expected,refs,edits=adds[game,step]
            assert expected==command and pending is None
            support=[int(label[:-1]) for label in refs]
            assert all(index<step and hist[index][0]==command for index in support)
            columns,vertical,old,new=map(np.array,zip(*edits,strict=True))
            assert np.array_equal(old,before[vertical,columns])
            matches=[]
            transient=[]
            for index in support:
                _,first,frames=hist[index]
                prior=first[vertical,columns]
                values=frames[:,vertical,columns]
                matches.append((prior==old)&(values[-1]==new))
                trajectory=np.vstack((prior,values))
                transient.append(np.sum(trajectory[:-1]!=trajectory[1:],axis=0)>1)
            incidence=np.asarray(matches)
            complex_history=np.any(np.asarray(transient),axis=0)
            # Pre-state tests only. Caps and case names are not attributes.
            masks={"merged":np.ones(len(edits),bool),
                   "seen_input":np.full(len(edits),any(label[-1]=="+" for label in refs)),
                   "separate":np.any(incidence,axis=0),
                   "all_separate":np.full(len(edits),np.all(np.any(incidence,axis=0))),
                   "same_event":np.full(len(edits),np.any(np.all(incidence,axis=1))),
                   "no_repeat_edits":~complex_history}
            pending=(step,support,edits,incidence,masks)
        if kind!="receipt":
            continue
        frames=np.asarray(value["frame"],dtype=np.uint8)
        if pending is not None:
            number,support,edits,incidence,masks=pending
            assert step==number
            good=frames[-1,vertical,columns]==new
            row=rows[game,step]
            assert sum(good)==int(row["hits"])-int(row["base_hits"])
            assert sum(~good)==int(row["wrong"])-int(row["base_wrong"])
            result=dict(game=game,step=step,command=command,support=support,
                        matching=[np.flatnonzero(values).tolist() for values in incidence],
                        edits=edits,correct=good.tolist(),
                        selected={key:np.flatnonzero(mask).tolist() for key,mask in masks.items()})
            evidence.append(result)
            pending=None
        if (game,step) in rows:
            hist[step]=(command,before,frames)
        else:
            hist={}
        before=frames[-1]
assert read==7500 and len(evidence)==len(adds)
records=list(rows.values())
stats["changed"]=sum(int(row["changes"]) for row in records)
stats["prior_hits"]=sum(int(row["base_hits"]) for row in records)
stats["prior_writes"]=stats["prior_hits"]+sum(int(row["base_wrong"]) for row in records)
stats["prior_exact"]=sum(int(row["base_exact"]) for row in records if int(row["changes"]))
evaluations={}
for option in evidence[0]["selected"]:
    scores=Counter()
    for event in evidence:
        selected=event["selected"][option]
        row=rows[event["game"],event["step"]]
        hits=sum(event["correct"][index] for index in selected)
        wrong=len(selected)-hits
        scores["changed_forecasts"]+=int(bool(selected))
        scores["added_hits"]+=hits
        scores["added_errors"]+=wrong
        exact=(int(row["changes"])>0 and int(row["base_hits"])+hits==int(row["changes"])
               and int(row["base_wrong"])+wrong==0)
        scores["delta_exact"]+=int(exact)-int(row["base_exact"])*int(int(row["changes"])>0)
    evaluations[option]=scores
result=dict(files=inputs,coverage=dict(actions=read,continuous=len(records),
            nonempty=sum(int(r["changes"])>0 for r in records),multi=sum(int(r["windows"])>1 for r in records),
            active_multi=sum(int(r["groups"])>0 for r in records),forked=sum(int(r["split_groups"])>0 for r in records),
            forked_games=len({r["game"] for r in records if int(r["split_groups"])})),
            baseline=stats,options=evaluations,events=evidence)
(output/"projection.json").write_text(json.dumps(result,separators=(",",":"))+"\n")
print(result["coverage"],stats)
for key,value in evaluations.items(): print(key,dict(value))
