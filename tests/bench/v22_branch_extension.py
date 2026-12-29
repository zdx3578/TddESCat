"""One separate diagnostic for a final-step amendment, with preconditions from a real trace."""
import argparse
from collections import Counter
import gzip
from importlib.metadata import version
import json
from pathlib import Path

import numpy as np

from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import plan as roster
from scripts.v22_generated_methods import observed_row
from scripts.v22_generated_reads import Prefix
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import PINS,verify_bundle
from tests.bench.v21_unseen_stream import PublicSDK
from tests.bench.v22_branch_audit import IDENTITY,RECORD
from tests.bench.v22_branch_outcomes import RECOVERY,grid,rolls
from tests.bench.v22_branch_resume import FIX,PATCH
from tests.bench.v22_branch_sdk import code
from tests.bench.v22_branch_search import evaluate,forecast,instantiate,remaining
from tests.bench.v22_branch_study import Study,select
from tests.bench.v22_branch_transfer import proposal
from tests.bench.v22_branch_worker import worker
from tests.bench.v22_cold_method import index
from tests.bench.v22_cold_sdk import Exchange,contexts
from tests.bench.v22_method_ancestry import demand
from tests.bench.v22_ordered_panel import Trial,data,encode,native
from tests.bench.v22_ordered_query import bind,origin
from tests.bench.v22_revision_extension import surface_plan
from tests.bench.v22_unpaid_questions import ARCHIVE,PILOT


REPORT="10f2d7414678acf1bdd11bb7de76cbb7ae3fe76c78d7d1292518c857a0dc2ed0"
GAME="re86-4e57566e"
ROOT_METHOD="knowledge-source/a846c71ccdcbff1d9ba474fe538844d00a477c891b3b99313eb7e6d12f0c6b91"


def local(raw,n):
    y,x=divmod(n-1,64)
    return [raw[64*j+i] if 0<=j<64 and 0<=i<64 else -1
            for j,i in ((y,x),(y-1,x),(y,x-1),(y+1,x),(y,x+1))]


def ahead(actual,required):
    return list(actual)==list(required)


def continuation(prior,raw):
    """A new experiment seal is not a reset of the physically replayed session."""
    require(prior["game_id"]==GAME and prior["guid"]==RECOVERY, "lost the replay prefix")
    return data(GAME,RECOVERY,raw)


def route(marks,commands,n):
    """Invert the contiguous prelude of the actual failure. The failing command is not a setup."""
    require(len(marks)==len(commands)+1 and len(commands)>1 and all(len(f)==4096 for f in marks),
            "not a complete trace")
    signature=local(marks[-1],n)
    candidates=[]
    for i in range(len(commands)-1):
        if not ahead(local(marks[i],n),signature):
            continue
        p=commands[i:-1]
        if p[0]==commands[-1] or any(x==y for x,y in zip(p,p[1:])):
            continue
        candidates.append((len(p),sum(a!=b for a,b in zip(marks[-1],marks[i])),i))
    require(candidates,"no earlier return to this visible interface")
    length,distance,start=min(candidates)
    return dict(from_step=start,prepare=commands[start:-1],question=commands[-1],
                requirements=[local(marks[j],n) for j in range(start,len(commands))],
                candidates=candidates,distance=distance,length=length)


def decide(menu,k,prepare,question):
    for row in menu:
        if (row["command"]==question and row["eligible"] and row["fresh"] and
                row["ordinary"] and row["changed"]):
            return question
    if k<len(prepare):
        for row in menu:
            if row["command"]==prepare[k] and row["ordinary"] and row["fresh"]:
                return row["command"]


def competing(study,question,img,visible,cmd,profile):
    live=study.trial.state.live
    choices=[]
    n=question[-1]
    for t in live.active.values():
        if (t["purpose"]!="reuse" or not t["failure"] or n not in t["members"] or
                demand(t,n)!=question):
            continue
        ports=t["failure"]["ports"]
        if len(ports)!=1 or ports[0]>=8:
            continue
        _,b=study.basis(t)
        if not b or any(not remaining(b,(p,)) for p in b.fields):
            continue
        x=observed_row(img,n,cmd,live.previous["command"],dict(t,sensors=()),profile)
        if evaluate(b,x,(-1,2),visible) is not None:
            continue
        key=digest((t["id"],n))
        rule=study.readers[key]["rule"] if key in study.readers else study.rule
        if rule:
            y,_=forecast(instantiate(b,rule["shape"]),x,visible,rule)
            choices.append(dict(instance=key,answer=y))
    return choices


def assessment(study,claim,key,predecessor,known,item):
    trial=study.trial
    live=trial.state.live
    image=trial.prior["frame"][-1]
    visible=grid(trial.prior["frame"])
    plan,ticket=item["plan"],item["ticket"]
    seq,before=trial.sequence+1,trial.previous
    cmd=plan["command"]
    require(ticket["capability"]==surface_plan(trial.reads,trial.finite,image,before,cmd,seq),
            "unbound open menu")
    prefix=Prefix(trial.reads.samples,np.asarray(image,dtype=np.uint8),cmd)
    prefix.verify_rows(ticket["generated_reads"],Counter())
    req,profile=clients(ticket,before,cmd,image,bounded=True)
    args=seq,before,cmd,image,req,profile
    require(live.forecast(*args)==plan,"pre-action method caller differs")
    n=claim["member"]
    forecasts={label:index(a.forecast(*args),a) for label,a in study.controls.items()}
    context=digest((image,cmd))
    cache=next((c for c in ticket["generated_reads"]["rows"] if n in c["sites"]),None)
    row=dict(sequence=seq,before=before,command=cmd,fresh=context not in known,context=context,
             ordinary=cmd!=predecessor and 1<=cmd[0]<=5,issue=digest(item),caller=plan["seal"],
             primary=local(visible,n),cached=cache["value"] if cache else None,
             status=cache["status"] if cache else None,eligible=False,changed=False,observations=[])
    t=live.active.get(claim["reader"])
    h=study.readers[key]
    if not t or n not in t["members"] or not h["rule"] or h["source"]!=ROOT_METHOD:
        return dict(row,reason="withdrawn")
    task,b=study.basis(t)
    goal=t["rows"][0][0]
    d=demand(t,n)
    x=observed_row(image,n,cmd,live.previous["command"],dict(t,sensors=()),profile)
    new,path=forecast(instantiate(b,h["rule"]["shape"]),x,visible,h["rule"])
    proof=proposal(b,x,visible,study.rule["program"])
    active=index(plan,live)
    requested=n in req.get(("reuse",goal),())
    contenders=competing(study,d,image,visible,cmd,profile) if requested and d not in active else []
    winner=select(contenders) if contenders else None
    if not requested:
        reason="no_claim"
    elif d in active:
        reason="previous_answer"
    elif proof["joined"] is not None:
        reason="full_key_known"
    elif new is None:
        reason="cannot_read"
    elif not winner or winner["instance"]!=key:
        reason="competing_reader"
    else:
        reason="eligible"
    row.update(goal=goal,reader=t["id"],rule=h["rule"],proof=proof,expected=new,
               path=path,asked=requested,eligible=reason=="eligible",reason=reason,contenders=contenders,
               controls={k:results.get(d) for k,results in forecasts.items()},
               retained=active.get(d),original=proof["new"],changed=new!=proof["new"],
               same_local=any(x==r for r,f,z in h["observations"]),query=x,events=task["events"],
               observations=[dict(row=r,actual=z) for r,f,z in h["observations"]])
    return row


def menu(study,claim,previous,known,cue,k):
    trial=study.trial
    available=trial.prior["available_actions"]
    require(available and len(set(available))==len(available) and all(a in range(1,6) for a in available),
            "outside frozen ordinary menu")
    proposals=trial.submit(dict(op="menu",sequence=trial.sequence+1))["items"]
    rows=[assessment(study,claim,claim["instance"],previous,known,q) for q in proposals]
    require([r["command"] for r in rows]==[[a,-1,-1] for a in sorted(available)],"missing action")
    guard=cue["requirements"][k]
    satisfied=ahead(rows[0]["primary"],guard)
    command=decide(rows,k,cue["prepare"],cue["question"]) if satisfied else None
    return dict(rows=rows,required=guard,satisfied=satisfied,choice=command,
                purpose="blocked" if command is None else "question" if command==cue["question"] else "prepare")


def material(root,source,overlap):
    require(file_digest(root/"report.json")==REPORT and file_digest(RECORD)==IDENTITY and
            file_digest(root/"continuation.json")==RECOVERY and file_digest(overlap)==PILOT and
            file_digest(source/"summary.json")==ARCHIVE,"changed registration")
    spec=json.loads(RECORD.read_bytes())
    require(code()==dict(spec["code"],**{FIX:PATCH}) and file_digest(PINS)==spec["registry"] and
            all(version(p)==v for p,v in spec["versions"].items()),"different installed producer")
    original=json.loads((root/"report.json").read_bytes())
    raw=root/(GAME+".jsonl.gz")
    report=root/(GAME+".json")
    require(file_digest(report)==original["games"][GAME],"different title")
    game=json.loads(report.read_bytes())
    require(file_digest(raw)==game["wire"] and game["termination"]=="budget"
            and game["counts"]["commands"]==50 and set(game["revised"])=={ROOT_METHOD},
            "not the unpaid terminal amendment")
    proof=game["revised"][ROOT_METHOD]
    require("later" not in proof and proof["initial"]["sequence"]==114 and
            proof["initial"]["status"]=="refuted" and proof["rule"].get("transport"),"already used")
    previous=contexts(source,json.loads(overlap.read_bytes()),GAME)
    require(digest(sorted(previous))==spec["visible"][GAME],"missing overlap")
    return spec,raw,proof,previous


def reconstruct(wire,spec,known,submit,branch,claim):
    proof=spec["proofs"]
    issuer=branch(dict(op="learn",teachers=[w["source"] for w in proof[:2]]))
    require(issuer==spec["method"],"changed donor")
    marks,commands=[],[]
    trial=Trial(submit,known)
    study=Study(trial,branch,issuer)
    old=[]
    with gzip.open(wire) as source:
        for step,dispatch,raw,paid in rolls(map(json.loads,source)):
            packet,cmd=dispatch["packet"],dispatch["command"]
            old.append((cmd,digest(packet),raw))
            if step==0:
                event="opening/"+digest((packet,raw))
                require(event==paid["event"] and packet["seal"]==RECOVERY,"other opening")
                trial.start(64,event,data(GAME,RECOVERY,raw))
                require(branch(dict(op="open",opening=event,sequence=64))["id"]==issuer["id"],"changed root")
                previous=cmd
                group=None
            else:
                reconstructed=study.offer(cmd)
                require(encode(reconstructed)==encode(packet),"not original issuance")
                event="measurement/"+digest([event,step,digest(packet),raw])
                group=origin(trial.prior,raw,cmd,previous,group,event)
                require(encode(study.pay(event,group,data(GAME,RECOVERY,raw)))==encode(paid),
                        "changed original program or payment")
                known.add(digest((old[-2][2]["frame"][-1],cmd)))
                commands.append(cmd)
                previous=cmd
            marks.append(grid(raw["frame"]))
    require(len(commands)==50 and study.readers[claim["instance"]]["source"]==ROOT_METHOD and
            study.repaired[ROOT_METHOD]["initial"]==claim and group==event,"not the final live correction")
    return old,study,route(marks,commands,claim["member"]),group


def exercise(output,mode,bundle,seal,example,old,study,known,group,claim):
    path=output/"new.jsonl.gz"
    require(not bundle or not path.exists(),"already opened")
    sdk=PublicSDK(bundle,output/"supplement.sdk") if bundle else None
    cue=example["route"]
    trial=study.trial
    previous=old[-1][0]
    sequence=[]
    with Exchange(path,sdk,GAME) as stream:
        for i,(cmd,packet,raw) in enumerate(old):
            reply=stream.step(i,cmd,dict(registered=seal,replay=packet))
            require(reply==raw,"new environment differs before treatment")
            stream.close_step(i,dict(replayed=True,observed=digest(reply)))
        for k in range(len(cue["prepare"])+1):
            if trial.prior["state"]!="NOT_FINISHED":
                break
            preview=menu(study,claim,previous,known,cue,k)
            if not k:
                require(encode(preview)==encode(example["first"]),"changed prospective commitment")
            cmd=preview["choice"]
            if not cmd:
                sequence.append(dict(menu=preview,status="unavailable"))
                break
            candidate=next(r for r in preview["rows"] if r["command"]==cmd)
            offer=study.offer(cmd)
            require(digest(offer["issue"])==candidate["issue"],"changed menu to issuance")
            target=next((j for j,r in enumerate(offer["rows"]) if r["instance"]==claim["instance"]),None)
            question=preview["purpose"]=="question"
            if question:
                require(target is not None and offer["rows"][target]["source"]==ROOT_METHOD and
                        offer["rows"][target]["answer"]==candidate["expected"],"outside intended correction")
            packet=dict(menu=preview,offer=offer,registered=seal)
            before=trial.previous
            raw=stream.step(51+k,cmd,packet)
            known.add(candidate["context"])
            event="supplement/"+digest((seal,before,digest(packet),raw))
            group=origin(trial.prior,raw,cmd,previous,group,event)
            paid=study.pay(event,group,continuation(trial.prior,raw))
            stream.close_step(51+k,paid)
            previous=cmd
            observed=local(grid(raw["frame"]),claim["member"])
            others=[dict(instance=r["instance"],member=r["member"],source=r["source"],
                         expected=r["answer"],actual=p["actual"],amendment=p["amendment"])
                    for j,(r,p) in enumerate(zip(offer["rows"],paid["calls"]["outcomes"],strict=True))
                    if j!=target]
            result=dict(menu=preview,command=cmd,event=event,group=group,observed=observed,step=51+k,
                        status=preview["purpose"],boundary=paid["closed"]["boundary"],
                        siblings=len(others),secondary=others)
            if target is not None:
                result["payment"]=paid["calls"]["outcomes"][target]
            sequence.append(result)
            if question or result["boundary"]!="continuous":
                break
    return dict(actions=sequence,repeated_prefix=50,wire=file_digest(path),authority=False)


def run(mode,root,source,overlap,output,*,bundle=None,seal=None):
    inspect=mode=="inspect"
    require(mode in ("inspect","collect","review") and bool(bundle)==(mode=="collect")
            and bool(seal)!=inspect,"wrong study phase")
    spec,wire,proof,known=material(root,source,overlap)
    if inspect:
        output.mkdir()
    elif file_digest(output/"registration.json")!=seal:
        raise ValueError("different extension")
    if bundle:
        verify_bundle(bundle,roster()[0])
    folder=output/mode
    folder.mkdir()
    claim=proof["initial"]
    with native(folder) as submit,worker(folder) as branch:
        old,study,cue,group=reconstruct(wire,spec,known,submit,branch,claim)
        first=menu(study,claim,old[-1][0],known,cue,0)
        example=dict(report=REPORT,source=file_digest(wire),program=ROOT_METHOD,case=proof,
                     file=file_digest(Path(__file__)),route=cue,first=first,
                     answer_limit=1,authority=False,eligibility="nonblind_same_opportunity")
        require(cue["length"]==2 and first["purpose"]=="prepare","different planned role")
        identity=bind(output/"registration.json",example,inspect)
        print("registered",identity,cue,flush=True)
        if not inspect:
            require(identity==seal,"uncommitted experiment")
            result=exercise(output,mode,bundle,seal,example,old,study,known,group,claim)
        summary=study.close(spec["proofs"][2]["source"])
        if inspect:
            expected=json.loads((root/(GAME+".json")).read_bytes())
            require(encode(summary["teardown"])==encode(expected["teardown"]),"lost prefix authority")
        else:
            result.update(registration=identity,teardown=summary["teardown"])
            print("report",bind(output/"report.json",result,mode=="collect"))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("inspect","collect","review"))
    for arg in ("root","source","overlap","output"):
        parser.add_argument(arg,type=Path)
    parser.add_argument("--bundle",type=Path)
    parser.add_argument("--seal")
    run(**vars(parser.parse_args()))
