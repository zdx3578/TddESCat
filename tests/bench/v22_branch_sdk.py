"""A sealed prospective experiment with no game-specific port or action choice."""
import argparse
from collections import Counter
from importlib.metadata import version
import json
from pathlib import Path
from time import perf_counter_ns

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import plan as roster
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import PINS, verify_bundle
from tests.bench.v21_unseen_stream import PublicSDK
from tests.bench.v22_branch_study import Study
from tests.bench.v22_branch_transfer import BLUEPRINT, SOURCE_LIST, agenda, attestation, cohort, teaching
from tests.bench.v22_branch_worker import worker
from tests.bench.v22_cold_sdk import Exchange, contexts, sources
from tests.bench.v22_ordered_panel import Trial, data, encode, native
from tests.bench.v22_ordered_query import bind, origin
from tests.bench.v22_unpaid_questions import PILOT


def code():
    pinned = sources()
    files = [Path(__file__).with_name("v22_branch_"+suffix)
             for suffix in ("transfer.jl","transfer.py","study.py","worker.py","search.py","sdk.py")]
    files += [ROOT/"scripts"/("v22_"+suffix+".py") for suffix in
              ("method_clients","revision_bounds","revision_binding","operational")]
    files += [ROOT/"julia"/"TddESCat"/"src"/(stem+".jl")
              for stem in ("BranchRevisions","RevisionPrograms","KnowledgeDependencies","KnowledgeAdmission")]
    pinned.update({str(f.relative_to(ROOT)):file_digest(f) for f in files})
    return pinned


def census(games):
    def subtotal(keys):
        c = Counter()
        for key in keys:
            c.update(games[key]["counts"])
            c["no_obligation"] += int(not games[key]["counts"]["obligations"])
            c["no_attempt"] += int(not games[key]["counts"]["attempted"])
            c["no_payment"] += int(not games[key]["counts"]["independent"])
        return dict(games=list(keys),counts=c)
    ordered = list(games)
    best = max(sorted(ordered),key=lambda g:games[g]["counts"]["supported"])
    n = BLUEPRINT["first"]
    return dict(first=subtotal(ordered[:n]),additional=subtotal(ordered[n:]),total=subtotal(ordered),
                omitted=best,without_largest=subtotal([g for g in ordered if g!=best]))


def play(submit,branch,method,alternate,game,slot,known,output,seal,bundle,cost):
    wire = output/(game+".jsonl.gz")
    require(bundle is None or not wire.exists(),"incomplete or repeated trial")
    sdk = PublicSDK(bundle,output/(game+".sdk")) if bundle is not None else None
    trial = Trial(submit,known)
    study = Study(trial,branch,method)
    previous = [0,-1,-1]
    reason = "budget"
    menu = Counter()
    group = None
    with Exchange(wire,sdk,game) as stream:
        opening = dict(seal=seal,slot=slot,method=method["id"])
        raw = stream.step(0,previous,opening)
        event = "opening/"+digest((opening,raw))
        trial.start(64,event,data(game,seal,raw))
        require(branch(dict(op="open",opening=event,sequence=64))==dict(id=method["id"]),
                "unverified method import")
        stream.close_step(0,dict(event=event,sequence=64,rule=study.rule))
        for step in range(1,BLUEPRINT["limit"]+1):
            if raw["state"]!="NOT_FINISHED":
                reason = raw["state"]
                break
            available = raw["available_actions"]
            menu["observed"] += 1
            menu["ordinary"] += len(set(available).intersection(BLUEPRINT["ordinary"]))
            menu["repeat"] += int(previous[0] in available)
            menu["click"] += int(6 in available)
            menu["isolated"] += int(7 in available)
            cmd = agenda(method["id"],game,step,previous,available)
            if not cmd:
                reason = "insufficient_menu"
                break
            begin = perf_counter_ns()
            packet = study.offer(cmd)
            cost["issue_ns"] += perf_counter_ns()-begin
            # No environment handle or later field reaches offer(). The complete
            # issue, direct controls and any refusals are durable before dispatch.
            raw = stream.step(step,cmd,packet)
            event = "measurement/"+digest([event,step,digest(packet),raw])
            group = origin(trial.prior,raw,cmd,previous,group,event)
            begin = perf_counter_ns()
            paid = study.pay(event,group,data(game,seal,raw))
            cost["settle_ns"] += perf_counter_ns()-begin
            stream.close_step(step,paid)
            previous = cmd
            if paid["closed"]["boundary"]!="continuous":
                reason = paid["closed"]["boundary"]
                break
        result = study.close(alternate)
        require(result["counts"]["commands"]+1==stream.index,"unissued or missing observations")
    return dict(result,menu=menu,termination=reason,state=raw["state"],level=raw["levels_completed"],
                wire=file_digest(wire))


def run(mode,source,panel,overlap,output,*,bundle=None,seal=None):
    preparing = mode=="inspect"
    require(mode in ("inspect","collect","review") and (mode=="collect")==bool(bundle)
            and bool(seal)!=preparing and file_digest(overlap)==PILOT,"wrong mode or overlap")
    if bundle:
        verify_bundle(bundle,roster()[0])
    if preparing:
        output.mkdir()
    elif file_digest(output/"identity.json")!=seal:
        raise ValueError("different precommitment")
    folder = output/mode
    folder.mkdir()
    costs = Counter()
    fingerprint = code()
    with native(folder) as submit, worker(folder) as branch:
        witnesses = [teaching(submit,source,panel,coord) for coord in SOURCE_LIST]
        a,b,extra = witnesses
        expected = attestation(a,b)
        method = branch(dict(op="learn",teachers=[a["source"],b["source"]]))
        require(tuple(method["body"]["rule"]["program"])==expected==attestation(a,extra),
                "different independent branch induction")
        games,excluded = cohort(source,panel,method["id"])
        pilot = json.loads(overlap.read_bytes())
        known = {g:contexts(source,pilot,g) for g in games}
        identity = dict(blueprint=BLUEPRINT,proofs=witnesses,method=method,cohort=games,
                        excluded=excluded,versions={p:version(p) for p in ("arc-agi","arcengine")},
                        overlap=PILOT,code=fingerprint,registry=file_digest(PINS),
                        visible={g:digest(sorted(v)) for g,v in known.items()})
        stamp = bind(output/"identity.json",identity,preparing)
        print("identity",stamp,method["id"],games,flush=True)
        if preparing:
            return
        require(stamp==seal and code()==fingerprint and len(games)==11,"wrong sealed enrollment")
        reports = {}
        for i,game in enumerate(games):
            r = play(submit,branch,method,extra["source"],game,i,known[game],output,seal,bundle,costs)
            bind(output/(game+".json"),r,mode=="collect")
            reports[game] = r
            c = r["counts"]
            print(game,r["termination"],{k:c[k] for k in (
                "commands","attempted","supported","refuted","unknown","corrected_programs","returned")},
                flush=True)
    require(code()==fingerprint and file_digest(overlap)==PILOT and file_digest(output/"identity.json")==seal
            and (games,excluded)==cohort(source,panel,method["id"]),"changed source or executable")
    (folder/"processing-time.json").write_text(encode(costs)+"\n")
    report = dict(identity=seal,authority=False,games={g:file_digest(output/(g+".json")) for g in games},
                  **census(reports))
    print("report",bind(output/"report.json",report,mode=="collect"))


if __name__=="__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("mode",choices=("inspect","collect","review"))
    for k in ("source","panel","overlap","output"):
        args.add_argument(k,type=Path)
    args.add_argument("--bundle",type=Path)
    args.add_argument("--seal")
    run(**vars(args.parse_args()))
