"""Engineering replay. No historical outcome is passed until issue is sealed."""
import argparse
from collections import Counter
from contextlib import ExitStack
import gzip
from hashlib import sha1
import json
from pathlib import Path
import subprocess
from time import perf_counter_ns
import tomllib

from tests.bench.v21_unseen_protocol import Issue, RESET, canonical, digest, events, require, save
from tests.bench.v22_relational_process import Panel, ROOT, NATIVE
from tests.bench.v22_path_controls import compare, point
from tests.bench.v22_directed_live import git,sha

ACTOR = ROOT / "scripts/v22_path_obligations.py"
BOOK = "6159f7547ee1769d9732c41eea9776965431cd4c:tests/bench/v22_relation_inputs.json"


def archived(batch):
    chapter=json.loads(subprocess.check_output(["git","show",BOOK],cwd=ROOT))[batch]
    pins={}
    for name,expected in chapter["files"].items():
        file=ROOT/chapter["directory"]/name
        raw=file.read_bytes()
        require(sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==expected, "archive changed")
        pins[file]=digest(file)
    require(len(pins)==25,"incomplete public cohort")
    return pins


def count_trial(stats,offer,settled):
    stats["steps"]+=1
    data=settled["learning"]
    stats["continuous"]+=data is not None
    if data is None:
        return
    stats["fresh"]+=data["fresh"]
    stats["tables"]+=len(settled["native"])
    for c in data["changes"]:
        stats[c["kind"]]+=1
    for _,_,_,side,status in data["judgments"]:
        stats[side+"/"+status]+=1
    require(set(offer["plans"])==set(settled["measured"]), "unanswered comparisons")
    for name,(plan,decision) in offer["plans"].items():
        x=settled["measured"][name]
        truth=point(x["actual"])
        result=compare(plan,decision)
        stats["queries"]+=1
        stats["inactive_source"]+=result["static_self"]
        stats["inactive_peer"]+=result["static_others"]
        stats["untested_laws"]+=result["unexercised"]
        stats["laws"]+=len(plan["laws"])
        stats[x["diagnosis"]["status"]]+=1
        stats["with_laws"]+=bool(plan["laws"])
        stats["dropped"]+=len(decision["dropped"])
        def verdict(v):
            return "unknown" if v is None else "right" if point(v)==truth else "wrong"
        for k,a in result["arms"].items():
            stats[str(k)+"/"+("filtered" if a["status"]=="prefiltered" else verdict(a["answer"]))]+=1
        base=verdict(decision["unguarded"]["answer"])
        new=verdict(decision["guarded"]["answer"])
        stats["unfiltered/"+base+"/"+new]+=1
        stats["manual/"+verdict(result["arms"][7]["answer"])+"/"+new]+=1


def replay(panel,arm,folder,files):
    ask=panel.ask
    n=0
    total=Counter()
    first={}
    for file,pin in files.items():
        new=True
        stats=Counter()
        active=False
        with gzip.open(folder/file.name,"xb",compresslevel=2) as out:
            def write(kind, data):
                out.write(canonical(dict(event=n,kind=kind,data=data))+b"\n")
                out.flush()
            stream=events(file)
            for issue in stream:
                require(isinstance(issue,Issue),"not an issue")
                if issue.command==RESET:
                    prior=next(stream)
                    active=False
                    continue
                if not active:
                    reply=ask(arm,op="start",shape=(prior.height,prior.width),data=list(prior.image),new=new)
                    new=False
                    active=True
                    write("begin",reply)
                n+=1
                t=perf_counter_ns()
                proposal=ask(arm,op="issue",command=issue.command)
                stats["issue_ns"]+=perf_counter_ns()-t
                require(proposal["event"]==n and proposal["before"]==sha([[prior.height,prior.width],list(prior.image)])
                        and proposal["cmd"]==list(issue.command),"message crossed")
                write("frozen",proposal)
                reply=next(stream)
                active=reply.aligned
                t=perf_counter_ns()
                paid=ask(arm,op="pay",event=n,command=issue.command,data=list(reply.image),continuous=active)
                stats["pay_ns"]+=perf_counter_ns()-t
                require(paid["event"]==n,"wrong settlement")
                write("paid",paid)
                count_trial(stats,proposal,paid)
                for name,item in paid["measured"].items():
                    state=item["diagnosis"]["status"]
                    first.setdefault(state,dict(file=file.name,number=issue.step,event=n,role=name))
                prior=reply
            if active:
                # End the tape without furnishing a fictitious public response.
                require(ask(arm,op="finish")==dict(closed=n),"unsettled history")
        require(digest(file)==pin, "archive changed during replay")
        total.update(stats)
        print(file.name,"steps",stats["steps"],"open",stats["with_laws"],"excluded",stats["eliminated"],flush=True)
    panel.close(n)
    return dict(arm=arm,count=n,stats=total,first=first,proofs={f.name:digest(folder/f.name) for f in files})


def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("--batch",choices=("final","third"),required=True)
    cli.add_argument("--gap",type=Path,required=True)
    cli.add_argument("--arm",choices=("learn","cut"),required=True)
    cli.add_argument("output",type=Path)
    args=cli.parse_args()
    files=archived(args.batch)
    output=args.output.resolve()
    require(not output.is_relative_to(ROOT),"external output required")
    output.mkdir(parents=True,exist_ok=False)
    before={f.name:digest(f) for f in (Path(__file__),ACTOR,NATIVE,Path(__file__).with_name("v22_path_controls.py"))}
    spec=dict(commit=git("rev-parse","HEAD"),study=False,history=True,arm=args.arm,batch=args.batch,
              files={p.name:v for p,v in files.items()},source=before)
    save(output/"pins.json",spec)
    with ExitStack() as stack:
        panel=Panel(stack,args.gap,output,(args.arm,),generator=ACTOR)
        versions=tomllib.loads((ROOT/"config/v22_public25.toml").read_text())["versions"]
        require(panel.versions[1:]==[versions[x] for x in ("gap","cap","finsets_for_cap")],"wrong backend")
        res=replay(panel,args.arm,output,files)
        res.update(versions=panel.versions,registration=digest(output/"pins.json"))
        print(res["stats"],flush=True)
    save(output/"result.json",res)


if __name__=="__main__":
    main()
