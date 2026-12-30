"""Isolated retraction and exhaustive old-language controls on an existing amendment."""
import argparse
import gzip
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import ROOT,file_digest
from scripts.v22_operational import digest,require
from tests.bench.v22_branch_audit import IDENTITY,RECORD,certificate,role_matrix,fixed_read
from tests.bench.v22_branch_extension import GAME,REPORT,ROOT_METHOD
from tests.bench.v22_branch_outcomes import (
    check_transfer,classify,grid,raw_uses,rolls,row_of,
)
from tests.bench.v22_ordered_query import bind,origin
from tddesc_tools.run import julia_command,julia_environment,runtime_paths


REGISTRATION="4f48fc6fd8a42b2dc2b467b0207c2d48ed523a6cc1af0398d17362cf87b1fbe0"


def prior_answers(rows,labels,frames,q,screen,fields):
    matrix=role_matrix(rows,frames,q,screen,fields)
    terms=[fixed_read(matrix,labels,r) for r in ((1,2),(2,1),(-1,2),(-2,1))]
    local=certificate(rows,labels,[b""]*len(rows),q,b"")
    full=certificate(rows,labels,frames,q,screen)
    matches=[i for i,r in enumerate(rows) if r==q]
    support=sorted({s["label"] for s in full["support"] if rows[s["row"]][fields[0]]==q[fields[0]]
                    and s["matched"]})
    return dict(repeated=matches,full_screen_repeat=[i for i in matches if screen==frames[i]],
                conditioned=classify([v for v in terms if v is not None]),joined=terms[2],terms=terms,
                transport=[check_transfer(matrix,labels,axis) for axis in (1,2)],
                local=local["global_values"],full=full["global_values"],anchored=support,
                all_prefix=full["prefix_values"],certificate=full,local_certificate=local)


def reissued(before,after):
    require(before["fields"]==after["fields"],"changed reading ports")
    def project(i):
        return tuple(i["query"][k] if k>=0 else i["visible"][-1-k] for k in [0,*i["fields"]])
    return dict(same_local=before["query"]==after["query"],same_role=project(before)==project(after),
                same_frame=before["visible"]==after["visible"],key=project(after),
                differing_pixels=sum(a!=b for a,b in zip(before["visible"],after["visible"],strict=True)))


def verify_new_step(row,payment,received,eligible):
    expected=row["answer"]
    actual=int(row["row"][0]==received[row["member"]-1]) if eligible and expected is not None else None
    require(row["instance"]==payment["key"] and actual==payment["actual"],"changed payment")
    status="no_answer" if expected is None else "unknown" if actual is None else (
        "supported" if expected==actual else "refuted")
    require((status=="refuted")==bool(payment["amendment"]),"unlicensed replacement")
    return dict(status=status,source=row["source"],instance=row["instance"],call=row["call_id"],
                member=row["member"],expected=expected,actual=actual)


def events(root,extension,report):
    original=root/(GAME+".jsonl.gz")
    with gzip.open(original) as f:
        prefix=list(rolls(map(json.loads,f)))
    require(len(prefix)==51,"not the complete original episode")
    for line in prefix:
        yield line
    if not report:
        return
    trace=extension/"new.jsonl.gz"
    require(file_digest(trace)==report["wire"] and report["registration"]==REGISTRATION,
            "changed extension trace")
    with gzip.open(trace) as f:
        extra=rolls(map(json.loads,f))
        for i,dispatch,raw,settled in prefix:
            j,q,r,s=next(extra)
            require(i==j and dispatch["command"]==q["command"] and raw==r and
                    q["packet"]==dict(registered=REGISTRATION,replay=digest(dispatch["packet"]))
                    and s==dict(replayed=True,observed=digest(r)),"inconsistent replayed prefix")
        for line in extra:
            yield line


def extract(root,extension,prior=False):
    require(file_digest(RECORD)==IDENTITY and file_digest(root/"report.json")==REPORT and
            file_digest(extension/"registration.json")==REGISTRATION,"different enrollment")
    spec=json.loads(RECORD.read_bytes())
    registration=json.loads((extension/"registration.json").read_bytes())
    require(registration["report"]==REPORT and registration["source"]==file_digest(root/(GAME+".jsonl.gz"))
            and registration["program"]==ROOT_METHOD and registration["authority"] is False,
            "wrong original issuer")
    example=registration["case"]
    claim=example["initial"]
    report=None if prior else json.loads((extension/"report.json").read_bytes())
    native=dict(proofs=[p["source"] for p in spec["proofs"]],teacher=example["prior"],claim=claim,
                transactions=[])
    t,frames={},{}
    prior_image=event=previous=group=trigger=None
    sources=[]
    uses=[]
    auxiliary=[]
    action_set=[]
    for step,dispatch,raw,settled in events(root,extension,report):
        cmd=dispatch["command"]
        packet=dispatch["packet"]
        received=grid(raw["frame"])
        if step==0:
            event="opening/"+digest((packet,raw))
            require(event==settled["event"],"wrong opening")
            native["opening"]=event
            previous,prior_image=cmd,raw
            continue
        image=grid(prior_image["frame"])
        before=event
        if step<=50:
            issue=packet
            event="measurement/"+digest([event,step,digest(packet),raw])
        else:
            issue=packet["offer"]
            require(packet["registered"]==REGISTRATION,"intervention was not registered")
            event="supplement/"+digest((REGISTRATION,before,digest(packet),raw))
        seq=64+step
        plan=issue["issue"]["plan"]
        require((plan["before"],plan["sequence"],plan["command"])==(before,seq,cmd),"post-action query")
        owned=raw_uses(issue["issue"])
        group=origin(prior_image,raw,cmd,previous,group,event)
        closed=settled["closed"]
        require(closed["paid"]["event"]==event and closed["paid"]["group"]==group,"wrong independent group")
        continuous=closed["boundary"]=="continuous"
        calls=[]
        for intro in issue["introduced"]:
            require(intro["name"] not in t and all(e in frames for e in intro["basis"]["events"]),
                    "repeated or future input")
            t[intro["name"]]=intro["basis"]
        for r,p in zip(issue["rows"],settled["calls"]["outcomes"],strict=True):
            calls.append({k:r[k] for k in ("name","instance","member","row")})
            n=r["member"]
            q=r["row"]
            require(q==row_of(image,n,q[0],cmd,previous) and (q[0],n) in owned and
                    r["instance"]==digest((r["name"],n)),"claim not present or different local evidence")
            item=verify_new_step(r,p,received,continuous and group==event)
            if r["instance"]!=claim["instance"]:
                if step>50:
                    auxiliary.append(dict(item,step=step))
                continue
            problem=t[r["name"]]
            fields=r["fields"]
            rows,labels=problem["rows"],problem["labels"]
            pictures=[frames[e] for e in problem["events"]]
            case=dict(query=q,visible=image,fields=fields)
            control=prior_answers(rows,labels,pictures,q,image,fields)
            checked=dict(item,step=step,command=cmd,before=before,event=event,query=q,
                         before_correction=control,fields=fields,actual_ink=received[n-1],
                         controls=r["controls"],group=group)
            if step==50:
                require(item["status"]=="refuted" and p["amendment"]==claim["amendment"] and
                        event==claim["event"] and control["conditioned"]==item["expected"] and
                        control["transport"][0]==item["actual"],"substituted terminal counterexample")
                trigger=dict(case,actual=item["actual"])
                sources.append(dict(checked,basis=problem))
            elif step>50:
                require(trigger and r["source"]==ROOT_METHOD and r["generation"]==2 and
                        control["transport"][0]==item["expected"]!=control["conditioned"],
                        "unlicensed change or ineffective question")
                corrected=prior_answers(rows+[trigger["query"]],labels+[trigger["actual"]],
                                        pictures+[trigger["visible"]],q,image,fields)
                uses.append(dict(checked,augmented=corrected,**reissued(trigger,case)))
        if step>50:
            booked=report["actions"][step-51]
            require(booked["event"]==event and booked["command"]==cmd and booked["menu"]==packet["menu"]
                    and booked["group"]==group and booked["status"] in ("question","prepare"),
                    "changed intervention")
            selected=next(a for a in booked["menu"]["rows"] if a["command"]==cmd)
            action_set.append(dict(step=step,role=booked["status"],command=cmd,
                                   current=selected["primary"],expected=booked["menu"]["required"],
                                   after=booked["observed"],asked=selected.get("asked"),
                                   former=selected.get("cached"),required=selected.get("goal"),
                                   changes=sum(a!=b for a,b in zip(image,received,strict=True)),
                                   issued=len(calls),independent=continuous and group==event))
        native["transactions"].append(dict(
            offer=dict(op="offer",before=before,sequence=seq,visible=image.hex(),
                       tasks=issue["introduced"],calls=calls),wire=issue["native"],
            settle=dict(op="settle",event=event,group=group,sequence=seq,continuous=continuous,
                        result=received.hex()),paid=settled["calls"]))
        frames[event]=image
        previous,prior_image=cmd,raw
    require(len(sources)==1 and len(uses)<=1,"missing original or repeated attempt")
    return native,dict(trigger=sources[0],later=uses,other_members=auxiliary,actions=action_set)


def interception(root,extension,report,trigger):
    """Replay actual commands separately, then project just the blocked cache obligation."""
    from scripts.v22_generated_methods import MethodReview
    from tests.bench.v22_binding_controls import Unrestricted
    from tests.bench.v22_method_chains import Direct

    held=report["actions"][-1]
    require(held["status"]=="unavailable" and held["menu"]["satisfied"] and
            held["menu"]["choice"] is None, "not the originally blocked opportunity")
    candidate=next(r for r in held["menu"]["rows"] if r["command"]==trigger["command"])
    n=trigger["member"]
    goal=candidate["goal"]
    require(candidate["ordinary"] and candidate["fresh"] and candidate["asked"] and
            candidate["reason"]=="previous_answer" and not candidate["eligible"] and
            candidate["expected"]==candidate["retained"]!=candidate["original"],
            "different question or missing refusal")
    ledgers=dict(live=MethodReview(7),concrete=Unrestricted(7),delayed=MethodReview(7))
    ledgers["delayed"].library=Direct(7)
    timing={}
    receipts=[]
    inputs={}
    for step,dispatch,raw,paid in events(root,extension,report):
        cmd=dispatch["command"]
        if not step:
            before,prior=paid["event"],raw
            continue
        issued=dispatch["packet"] if step<=50 else dispatch["packet"]["offer"]
        closed=paid["closed"]
        settled=closed["paid"]
        event=settled["event"]
        timing[event]=step
        for name,engine in ledgers.items():
            p,result=engine.simulate(64+step,before,event,settled["group"],cmd,prior["frame"][-1],raw["frame"],
                                     closed["boundary"]=="continuous",issued["issue"]["ticket"],closed["check"])
            if name=="live":
                require(p==issued["issue"]["plan"] and digest(result)==digest(settled),
                        "different pre-existing reader")
                if step>50:
                    receipts.extend(dict(step=step,**r) for r in result["uses"] if n in r["members"])
            else:
                require(p["seal"]==issued["controls"][name] and digest(result)==paid["controls"][name],
                        "changed no-method baseline")
        if step:
            inputs[step]=grid(prior["frame"])
        before,prior=event,raw
    require(step==52 and candidate["sequence"]==117 and candidate["before"]==before and
            candidate["query"]==row_of(grid(prior["frame"]),n,goal,candidate["command"],cmd),
            "changed held menu or earlier input")
    q,fields=candidate["query"],trigger["fields"]
    task=trigger["basis"]
    same=reissued(dict(query=trigger["query"],fields=fields,visible=inputs[50]),
                  dict(query=q,fields=fields,visible=grid(prior["frame"])))
    require(same["same_role"] and same["same_local"] and not same["same_frame"],"not the known local problem")
    larger=prior_answers(task["rows"]+[trigger["query"]],task["labels"]+[trigger["actual"]],
                         # The original pre-dispatch grid is used, not the post-action result.
                         [inputs[timing[e]] for e in task["events"]]+[inputs[50]],q,grid(prior["frame"]),fields)
    def forecast(engine,omit=()):
        active=engine.active
        try:
            engine.active={k:t for k,t in active.items() if k not in omit}
            p=engine.forecast(117,before,candidate["command"],prior["frame"][-1],{("reuse",goal):{n}},None)
        finally:
            engine.active=active
        found=[c for c in p["calls"] if c["purpose"]=="reuse" and n in c["members"] and c["inputs"][0]==goal]
        require(len(found)<=1,"two answers to the same obligation")
        return found[0] if found else None
    competing={}
    for name,engine in ledgers.items():
        call=forecast(engine)
        expected=candidate["retained"] if name=="live" else candidate["controls"][name]
        require(call and call["expected"]==expected,"different assignment to covered question")
        t=engine.active[call["id"]]
        roots={k for k,r in engine.active.items() if trigger["event"] in r["roots"]|r["teaching"]}
        without_one=forecast(engine,{call["id"]})
        without_event=forecast(engine,roots)
        record={key:t[key] for key in ("id","events","at","generation","method","program","ports",
                                        "purpose","cross_purpose","unseen","new_role","rows","target")}
        record.update(at_steps=[timing[e] for e in t["events"]],detached=without_one,
                      without_trigger_readers=without_event,affected=len(roots),expected=expected)
        if name=="live":
            require(trigger["event"] in t["events"] and t["at"]==229 and t["cross_purpose"] and
                    not t["unseen"] and not without_one and not without_event,"different lost authorization")
            record["teacher_purposes"]=[[
                dict(event=x["verified_event"],step=timing[x["verified_event"]],purpose=x["purpose"])
                for x in proof["examples"]] for proof in engine.library.methods[t["method"]]["proofs"]]
        competing[name]=record
    return dict(baselines=competing,same=same,augmented=larger,original_menu=candidate,paid_others=receipts,
                issued=False,actual=None)


def audit(root,extension,output,prior=False):
    payload,observation=extract(root,extension,prior)
    if not prior:
        report=json.loads((extension/"report.json").read_bytes())
        observation["blocked"]=interception(root,extension,report,observation["trigger"])
    output.mkdir()
    material=output/"claims.json"
    bind(material,payload,True)
    runtime=runtime_paths(ROOT)
    cmd=julia_command(ROOT,runtime,"-O0",str(Path(__file__).with_suffix(".jl")),str(material))
    bind(output/"launch.json",cmd,True)
    with (output/"native.log").open("xb") as log:
        p=subprocess.run(cmd,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=log,
                         env=julia_environment(runtime),check=True)
    raw=json.loads(p.stdout)
    require((raw["source"]=="observed_call")==bool(observation["later"]) and
            len(raw["record"]["controls"])==4 and raw["record"]["child"]==ROOT_METHOD,
            "native and independent observed payment differ")
    result=dict(registration=REGISTRATION,trace=None if prior else file_digest(extension/"report.json"),
                claims=file_digest(material),observation=observation,retraction=raw)
    print("validated",bind(output/"report.json",result,True))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("root","extension","output"):
        p.add_argument(name,type=Path)
    p.add_argument("--prior",action="store_true")
    audit(**vars(p.parse_args()))
