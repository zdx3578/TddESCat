"""Read back the independent mathematical checks on real, separately stored computation."""
import argparse
import hashlib
from functools import lru_cache
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/"python/src"),str(ROOT/"python/compute/src")]
from tests.bench.v14_computation_process import (
    authenticated, check_frozen_future_tests, circuit_observation, class_cells, close, enumerated, historical_output,
    history_matrix, load, numerical_journal, raw_class,
)


def audit(path,histories):
    from tddesc_compute import posterior
    record=load(path/"readback.json")
    public=Path(record["source"])
    ledger,_=authenticated(public)
    @lru_cache(maxsize=128)
    def blob(ref):
        data=(path/"blobs"/ref).read_bytes()
        assert hashlib.sha256(data).hexdigest()==ref
        return json.loads(data)
    values=lru_cache(None)(lambda e:class_cells(public,ledger,e))
    cache={}
    forecasts=[]
    extra=[]
    for f in sorted((path/"learning/circuit-feedback").glob("*.json")):
        fb=load(f)
        p=load(path/"decisions"/(fb["command"]+".json"))["circuit_prediction"]
        forecasts.append(circuit_observation(path,ledger,blob,fb["event"],p,fb,values,cache))
        assert not forecasts[-1]["live"]
        if extra:
            continue
        report=blob(p["model_ref"])
        job=report["job"]
        if "posterior_contract" not in job:
            continue
        evidence=p["conditions"]+[None]*(len(job["schema"])-len(p["conditions"]))
        targets=[i-1 for i in job["targets"]]
        for member in report["members"].values():
            if member.get("parameter_status")!="qualified":
                continue
            post=blob(member["posterior"])
            if not post["chains"]:
                continue
            artifact=blob(member["artifact"])["artifact"]
            for columns in ([],[0]):
                native=posterior.query({"artifact":artifact,"target":targets,"evidence":[evidence],
                    "random_evidence":[columns],"posterior":post,"contract":job["posterior_contract"],
                    "schema_sha256":job["schema_digest"]})["rows"][0]
                if native["status"]!="supported":
                    continue
                exact=enumerated(artifact,post,evidence,targets,columns)
                assert all(close(x,y) for x,y in zip(native["probabilities"],exact[0],strict=True))
                assert close(exact[1],native["parameter_information"])
                extra.append({"target":post["target"],"random_evidence":columns,"nats":exact[1],"draws":sum(len(c["draws"]) for c in post["chains"])})
            if extra:
                break
    history=[]
    measured_future=[]
    for archive in histories:
        ref=load(archive/"readback.json")
        rows={}
        for source in ref["sources"]:
            rows.update(authenticated(Path(source))[0])
        def model_blob(key):
            raw=(archive/"blobs"/key).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==key
            return json.loads(raw)
        def decision(eid):
            return load(archive/"decisions"/(rows[eid][0]["command_ref"]+"-"+eid+".json"))["history_prediction"]
        for feedback in ref["scores"]:
            if not feedback.get("future_tests"):
                continue
            eid=feedback["snapshot"]
            frozen=decision(eid)
            assert frozen["provenance"]=="ordered_recorded_recomputation" and feedback["prediction"]==frozen["digest"]
            measured_future.extend(check_frozen_future_tests(rows,eid,frozen,feedback,model_blob,decision))
        for f in sorted((archive/"learning/histories").glob("*.json")):
            h=load(f)
            assert all(s["event"] in rows for ep in h["episodes"] for s in ep["steps"])
            verified=0
            for ep in h["episodes"]:
                for s in ep["steps"]:
                    if s["output"]==historical_output(rows,s["event"],h.get("scopes",{})):
                        verified+=1
                    else:
                        assert "scopes" not in h
            history.append({"source":str(archive),"cutoff":h["snapshot"],"raw_outputs_reproduced":verified,"spectrum":history_matrix(h)})
    partial=None
    point=record.get("partial_fit") or {}
    if point.get("score"):
        selected=point["score"]
        feedback=load(path/"partial-fit/learning/circuit-feedback"/(selected["event"]+".json"))
        prediction=load(path/"partial-fit/decisions"/(selected["command"]+".json"))["circuit_prediction"]
        assert prediction["digest"]==selected["prediction"] and prediction["model_ref"]==point["report"]
        partial=circuit_observation(path,ledger,blob,selected["event"],prediction,feedback,values,cache)
        assert partial["partial"] and not partial["live"] and partial["verified"] and partial["accuracy"] is None
    return {"source":str(public),"qualification":"ordered_recorded_recomputation","forecasts":forecasts,
            "partial_fit":partial,
            "posterior_enumerated":extra,"real_journal":numerical_journal(path,blob,ledger),"histories":history,
            "future_test_feedback":measured_future}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("circuit",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--history",type=Path,action="append",default=[])
    args=p.parse_args()
    data=audit(args.circuit,args.history)
    with args.output.open("x") as f:
        json.dump(data,f,ensure_ascii=False,indent=2)
    print(len(data["forecasts"]),len(data["posterior_enumerated"]),len(data["histories"]))
