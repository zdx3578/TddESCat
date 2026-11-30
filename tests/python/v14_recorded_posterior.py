"""Audit native posterior dynamics using a fitted circuit on original public events."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import torch

from tddesc_compute import posterior
from tddesc_compute.circuit_adapter import conditional


def load(path):
    return json.loads(path.read_bytes())


def audit(archive, destination, slices):
    assert not (destination/"readback.json").exists()
    destination.mkdir(parents=True,exist_ok=True)
    def blob(ref):
        data=(archive/"blobs"/ref).read_bytes()
        assert hashlib.sha256(data).hexdigest()==ref
        return json.loads(data)
    readback=load(archive/"readback.json")
    report=blob(load(archive/"learning/circuit-jobs"/(readback["job"]+".json"))["ref"])
    job=report["job"]
    assert job["samples"] and readback["qualification"]=="ordered_offline_recomputation"
    spec=next(s for s in job["structures"] if s["source"]=="independent")
    member=report["members"][spec["identity"]]
    model=blob(member["artifact"])
    samples=job["samples"]
    assert model["events"]==[s["event"] for s in samples] and len(set(model["events"]))==len(samples)
    public=Path(readback["source"])
    for s in samples:
        real=load(public/"events"/(s["event"]+".json"))
        command=load(public/"commands"/(real["command_ref"]+".json"))
        assert real["completion"]=="confirmed" and real["event_id"]==s["event"]==command["event_id"]
        assert hashlib.sha256((public/"blobs"/real["response_blob"]).read_bytes()).hexdigest()==real["response_blob"]
    targets=[i-1 for i in job["targets"]]
    policy=job["fitting"]["posterior"]
    payload={"artifact":model["artifact"],"samples":samples,"targets":targets,"policy":policy,
             "schema_sha256":job["schema_digest"],"threads":job["fitting"]["backend"]["threads"]}
    target=posterior.CircuitTarget(model["artifact"],samples,targets,policy["prior_scale"])
    torch.set_num_threads(payload["threads"])
    saved=blob(member["posterior"])
    z=torch.tensor(saved["chains"][0]["draws"][0],dtype=torch.float64)
    _,gradient=target.potential(z)
    # Independent centered difference on free parameter coordinates, using the
    # true marginal denominator and the joint response of the original events.
    errors=[]
    for i in range(len(z)):
        offset=torch.zeros_like(z)
        offset[i]=1e-5
        plus=target.potential(z+offset)[0]
        minus=target.potential(z-offset)[0]
        errors.append(abs(float(gradient[i])-(plus-minus)/(2e-5)))
    assert max(errors)<1e-6, max(errors)
    completed=[c["completed"] for c in saved["chains"]]
    for iteration in range(slices):
        if saved["status"]=="qualified":
            break
        saved=posterior.sample({**payload,"resume":saved})
        assert all(c["completed"]>=n for c,n in zip(saved["chains"],completed,strict=True))
        (destination/"chains.json").write_text(json.dumps(saved,allow_nan=False))
    validations=[]
    if saved["status"]=="qualified":
        decision=load(sorted((archive/"decisions").glob("*.json"))[0])["circuit_prediction"]
        evidence=decision["conditions"]+[None]*(len(job["schema"])-len(decision["conditions"]))
        for random in ([],[0]):
            q=posterior.query({"artifact":model["artifact"],"target":targets,"evidence":[evidence],"random_evidence":[random],"posterior":saved})["rows"][0]
            if q["status"]!="supported":
                validations.append(q)
                continue
            stats=[]
            for chain in saved["chains"]:
                for draw in chain["draws"]:
                    target.set_position(torch.tensor(draw,dtype=torch.float64))
                    f=conditional(target.model,evidence,targets)
                    fixed=[None if i in random else value for i,value in enumerate(evidence)]
                    with torch.no_grad():
                        joint,base=target.model.log_mass([evidence,fixed]).tolist()
                    stats.append((math.exp(joint-base),f["probabilities"]))
            denom=sum(w for w,_ in stats)
            mean=[sum(w*p[j] for w,p in stats)/denom for j in range(len(q["probabilities"]))]
            info=sum(w*sum(v*math.log(v/m) for v,m in zip(p,mean,strict=True) if v>0) for w,p in stats)/denom
            assert max(abs(x-y) for x,y in zip(mean,q["probabilities"],strict=True))<1e-10
            assert abs(info-q["parameter_information"])<1e-10
            validations.append({"status":q["status"],"random_inputs":random,"information":info,"diagnostics":q["diagnostics"]})
    result={"source":readback["source"],"job":readback["job"],"target":saved["target"],"parameters":len(z),
            "max_derivative_error":max(errors),"events":len(samples),"chains":len(saved["chains"]),"completed":[c["completed"] for c in saved["chains"]],
            "status":saved["status"],"diagnostics":saved["parameter_diagnostics"],"validated_queries":validations}
    (destination/"readback.json").write_text(json.dumps(result))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("destination",type=Path)
    parser.add_argument("--slices",type=int,required=True)
    args=parser.parse_args()
    print(json.dumps(audit(args.archive,args.destination,args.slices)))
