"""Keep the interrupted opening, then run only previously unopened titles.

No environment is bound during the first title's mandatory read-only replay.
The single changed admission checks the actual selected screen input.
"""
import argparse
from collections import Counter
import gzip
from importlib.metadata import version
import json
from pathlib import Path
import shutil

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import plan as roster
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import PINS, verify_bundle
from tests.bench.v22_branch_audit import IDENTITY, RECORD
from tests.bench.v22_branch_sdk import census,code,play
from tests.bench.v22_branch_study import Study,unseen_input
from tests.bench.v22_branch_transfer import (
    SOURCE_LIST, agenda, cohort, normalized, prepare, teaching, visibility,
)
from tests.bench.v22_branch_worker import worker
from tests.bench.v22_cold_sdk import Exchange,contexts
from tests.bench.v22_ordered_panel import Trial,data,encode,native
from tests.bench.v22_ordered_query import bind,origin
from tests.bench.v22_unpaid_questions import PILOT
from scripts.v22_generated_methods import observed_row


INTERRUPTED = "cn04-65d47d14"
STEPS = 39
PREFIX = "c62cef82041d74873e0ad2378a9e2c0d2be3d1debf4ed2cc57aef13b47a7279a"
PATCH = "a75e525865c301a8783aaacc70e9f1212921f45acac1c5aded75d120eb15a0d6"
FIX = "tests/bench/v22_branch_study.py"


def signature(previous,frozen):
    require(file_digest(RECORD)==file_digest(frozen/"identity.json")==IDENTITY and
            previous==json.loads(RECORD.read_bytes()), "different enrollment")
    files = code()
    changed = {name for name in previous["code"] if previous["code"][name]!=files[name]}
    require(changed=={FIX} and files[FIX]==PATCH and set(files)==set(previous["code"]),
            "unregistered source change")
    wire = frozen/(INTERRUPTED+".jsonl.gz")
    require(previous["cohort"][0]==INTERRUPTED and set(frozen.glob("*.jsonl.gz"))=={wire}
            and file_digest(wire)==PREFIX, "unexpected enrollment or unsealed attempt")
    with gzip.open(wire) as stream:
        for step in range(STEPS+1):
            for kind in ("dispatch","receipt","settlement"):
                row = json.loads(next(stream))
                require(row["kind"]==kind and row["number"]==step,"missing or incomplete action")
        require(not stream.read(1),"additional attempted action")
    return dict(parent=IDENTITY,original_status="incomplete",preserved=INTERRUPTED,steps=STEPS,prefix=PREFIX,
                error="unpaid role was already covered",phase="before_dispatch",
                additional=previous["cohort"][1:],remaining_budget=10*previous["blueprint"]["limit"],
                source={FIX:PATCH,str(Path(__file__).relative_to(ROOT)):file_digest(Path(__file__)),
                        "tests/bench/v22_branch_audit.py":file_digest(Path(__file__).with_name("v22_branch_audit.py"))},
                method=previous["method"]["id"],authority=False)


def diagnosis(study,cmd):
    ledger = study.trial.state.live
    image = study.trial.prior["frame"][-1]
    visible = visibility(image)
    witnesses = []
    for item in ledger.active.values():
        if item["purpose"]!="reuse" or not item["failure"] or len(item["failure"]["ports"])!=1:
            continue
        if item["failure"]["ports"][0]>=8:
            continue
        b = prepare(normalized(item),study.history)
        if not b or b.fields[-1]>0:
            continue
        for n in item["members"]:
            row = observed_row(image,n,cmd,ledger.previous["command"],dict(item,sensors=()),None)
            if row not in b.rows or not unseen_input(b,row,visible):
                continue
            i = b.rows.index(row)
            column = -b.fields[-1]
            witnesses.append(dict(task=item["id"],member=n,history=item["events"][i],visible=row,column=column,
                                  previous=b.raw[i][column-1],current=visible[column-1]))
    require(witnesses and all(v["previous"]!=v["current"] for v in witnesses),
            "unreproduced pre-action regression")
    return dict(command=cmd,issued=False,witnesses=witnesses)


def preserved(submit,branch,known,source,wire):
    game = INTERRUPTED
    require(file_digest(wire)==PREFIX,"replacement prefix")
    trial = Trial(submit,known)
    method = source["method"]
    study = Study(trial,branch,method)
    previous,group = [0,-1,-1],None
    with Exchange(wire,None,game) as replay:
        opening = dict(seal=IDENTITY,slot=0,method=method["id"])
        raw = replay.step(0,previous,opening)
        event = "opening/"+digest((opening,raw))
        trial.start(64,event,data(game,IDENTITY,raw))
        require(branch(dict(op="open",opening=event,sequence=64))==dict(id=method["id"]),"changed import")
        replay.close_step(0,dict(event=event,sequence=64,rule=study.rule))
        for step in range(1,STEPS+1):
            cmd = agenda(method["id"],game,step,previous,raw["available_actions"])
            packet = study.offer(cmd)
            raw = replay.step(step,cmd,packet)
            event = "measurement/"+digest([event,step,digest(packet),raw])
            group = origin(trial.prior,raw,cmd,previous,group,event)
            replay.close_step(step,study.pay(event,group,data(game,IDENTITY,raw)))
            previous = cmd
    gap = diagnosis(study,agenda(method["id"],game,STEPS+1,previous,raw["available_actions"]))
    summary = study.close(source["proofs"][-1]["source"])
    require(summary["counts"]["commands"]==STEPS and file_digest(wire)==PREFIX,"mutated prefix")
    return dict(summary,termination="interrupted_before_dispatch",state=raw["state"],level=raw["levels_completed"],
                diagnosis=gap,wire=PREFIX)


def run(mode,source,panel,overlap,frozen,output,*,bundle=None,seal=None):
    planning = mode=="inspect"
    require(mode in ("inspect","collect","review") and bool(bundle)==(mode=="collect") and
            bool(seal)!=planning and file_digest(overlap)==PILOT,"wrong mode or altered material")
    prior = json.loads(RECORD.read_bytes())
    if planning:
        output.mkdir()
    contract = signature(prior,frozen)
    stamp = bind(output/"continuation.json",contract,planning)
    print("continuation",stamp,flush=True)
    if planning:
        return
    require(stamp==seal and file_digest(PINS)==prior["registry"] and
            all(version(p)==v for p,v in prior["versions"].items()),"new key or SDK")
    if bundle:
        verify_bundle(bundle,roster()[0])
    folder = output/mode
    folder.mkdir()
    wire = output/(INTERRUPTED+".jsonl.gz")
    if bundle:
        require(not wire.exists() and not list(output.glob("*.jsonl.gz")),"previous SDK exposure")
        shutil.copyfile(frozen/wire.name,wire)
    games,exclusions = cohort(source,panel,contract["method"])
    old = json.loads(overlap.read_bytes())
    known = {g:contexts(source,old,g) for g in games}
    require(games==prior["cohort"] and exclusions==prior["excluded"] and
            {g:digest(sorted(v)) for g,v in known.items()}==prior["visible"],"different cohort or history")
    costs,reports = Counter(),{}
    with native(folder) as submit, worker(folder) as branch:
        proof = [teaching(submit,source,panel,v) for v in SOURCE_LIST]
        method = branch(dict(op="learn",teachers=[v["source"] for v in proof[:2]]))
        require(encode(proof)==encode(prior["proofs"]) and method==prior["method"],"foreign donor")
        prefix = preserved(submit,branch,known[INTERRUPTED],prior,wire)
        bind(output/(INTERRUPTED+".json"),prefix,mode=="collect")
        print("preserved",INTERRUPTED,STEPS,len(prefix["diagnosis"]["witnesses"]),flush=True)
        for i,game in enumerate(games[1:],1):
            require(game!=INTERRUPTED and contract["additional"][i-1]==game,"replacement title")
            r = play(submit,branch,method,proof[-1]["source"],game,i,known[game],output,seal,bundle,costs)
            bind(output/(game+".json"),r,mode=="collect")
            reports[game] = r
            c = r["counts"]
            print(game,r["termination"],{k:c[k] for k in (
                "commands","attempted","supported","refuted","unknown","corrected_programs","returned")},
                flush=True)
    require(signature(prior,frozen)==contract and file_digest(output/"continuation.json")==stamp and
            cohort(source,panel,contract["method"])==(games,exclusions),"unsealed change during run")
    (folder/"processing-time.json").write_text(encode(costs)+"\n")
    full = {INTERRUPTED:prefix,**reports}
    report = dict(identity=IDENTITY,continuation=stamp,authority=False,original_status="incomplete",
                  games={g:file_digest(output/(g+".json")) for g in games},observed=census(full),
                  preserved=prefix["counts"],fresh=census(reports)["total"],
                  remaining_first=census({g:reports[g] for g in games[1:4]})["total"])
    print("report",bind(output/"report.json",report,mode=="collect"))


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode",choices=("inspect","collect","review"))
    for arg in ("source","panel","overlap","frozen","output"):
        cli.add_argument(arg,type=Path)
    cli.add_argument("--bundle",type=Path)
    cli.add_argument("--seal")
    run(**vars(cli.parse_args()))
