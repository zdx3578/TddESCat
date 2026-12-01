"""Audit native posterior dynamics using a fitted circuit on original public events."""
import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path
import subprocess
import sys
import tomllib

import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"python/compute/src"))
from tddesc_compute import posterior, worker
from tddesc_compute.circuit_adapter import supported_assignment


def load(path):
    return json.loads(path.read_bytes())


def native_request(operation,payload,snapshot,configuration):
    runtime=tomllib.loads((ROOT/"config/runtime.local.toml").read_text())["compute_python"]
    python=runtime["executable"]
    assert Path(sys.executable).resolve()==Path(python).resolve() and sys.prefix==sys.base_prefix
    launcher=ROOT/"python/compute/src/tddesc_compute/launch.py"
    scope={"protocol":worker.PROTOCOL,"request_id":0,"snapshot":snapshot,"operation":operation,
           "backend_pin":worker.backend_pin(),"input_digest":worker.digest(payload),
           "config_digest":hashlib.sha256(configuration).hexdigest(),"evidence_cutoff":snapshot}
    with subprocess.Popen([python,"-I",str(launcher)],stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,text=True) as process:
        output,_=process.communicate(json.dumps({**scope,"payload":payload},allow_nan=False)+"\n",timeout=120)
        assert process.returncode==0 and len(output.splitlines())==1
        result=json.loads(output)
        assert result["requested_scope"]==scope
        if result["execution_status"]=="completed":
            assert result["covered_scope"]==scope and result["completeness"]=="complete"
            assert result["read_dependencies"]==worker.dependencies(payload)
        return result,process.pid


def full_masses(target):
    cells=list(itertools.product(*(range(s) for s in target.model.dimensions)))
    with torch.no_grad():
        probabilities=target.model.log_mass(cells).exp().tolist()
    structure=target.model.structure
    return [(cell,p if supported_assignment(structure,cell) else 0.0)
            for cell,p in zip(cells,probabilities,strict=True)]


def finite_mass(table,mask):
    return sum(p for cell,p in table if all(x is None or x==v for x,v in zip(mask,cell,strict=True)))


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
    config=(ROOT/"config/circuit-posterior.toml").read_bytes()
    policy=tomllib.loads(config.decode())
    contract={"version":posterior.CONTRACT,"missing":posterior.MISSING,
              **{phase:[i for i,v in enumerate(job["schema"]) if v["phase"]==phase] for phase in ("before","receipt")}}
    payload={"artifact":model["artifact"],"samples":samples,"contract":contract,"policy":policy,
             "schema_sha256":job["schema_digest"],"threads":job["fitting"]["backend"]["threads"]}
    target=posterior.CircuitTarget(model["artifact"],samples,contract,policy["prior_scale"])
    torch.set_num_threads(payload["threads"])
    old=blob(member["posterior"])
    if old["format"]!=posterior.FORMAT:
        rejected,_=native_request("sample_circuit",{**payload,"resume":old},job["snapshot"],config)
        assert rejected["execution_status"]=="invalid_input"
    reply,pid=native_request("sample_circuit",payload,job["snapshot"],config)
    assert reply["execution_status"]=="completed"
    saved=reply["value"]
    processes=[pid]
    for _ in range(slices):
        if saved["status"] not in ("continuation_required","readaptation_required"):
            break
        before=saved
        reply,pid=native_request("sample_circuit",{**payload,"resume":saved},job["snapshot"],config)
        assert reply["execution_status"]=="completed" and pid not in processes
        processes.append(pid)
        saved=reply["value"]
        assert saved["target"]==before["target"]
        if before["status"]=="continuation_required":
            assert saved["generation"]==before["generation"]
            assert all(new["draws"][:len(old["draws"])]==old["draws"]
                       for new,old in zip(saved["chains"],before["chains"],strict=True))
        else:
            assert saved["generation"]==before["generation"]+1 and saved["history"][-1]["chains"]==before["chains"]
    (destination/"chains.json").write_text(json.dumps(saved,allow_nan=False))
    draw=next((d for c in saved["chains"] for d in c["draws"]),None)
    z=torch.tensor(draw,dtype=torch.float64) if draw else torch.zeros(target.dimension,dtype=torch.float64)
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
    target.set_position(z)
    table=full_masses(target)
    masks=list(itertools.product(*((None,*range(size)) for size in target.model.dimensions)))
    native=target.model.log_mass(masks).exp().detach().tolist()
    mask_error=max(abs(a-finite_mass(table,mask)) for a,mask in zip(native,masks,strict=True))
    assert mask_error<1e-10 and abs(sum(p for _,p in table)-1)<1e-10
    for mask,before,p in zip(target.data,target.designs,target.diagnostic_prediction(),strict=True):
        assert abs(p-finite_mass(table,mask)/finite_mass(table,before))<1e-10
    validations=[]
    if saved["status"]=="qualified":
        decision=load(sorted((archive/"decisions").glob("*.json"))[0])["circuit_prediction"]
        evidence=decision["conditions"]+[None]*(len(job["schema"])-len(decision["conditions"]))
        for random in ([],[0]):
            query={"artifact":model["artifact"],"target":targets,"evidence":[evidence],"random_evidence":[random],
                   "posterior":saved,"contract":contract,"schema_sha256":job["schema_digest"]}
            projections=[[],[0]]
            reply,_=native_request("query_circuit",{**query,"projections":projections},job["snapshot"],config)
            assert reply["execution_status"]=="completed"
            q=reply["value"]["rows"][0]
            if q["status"]!="supported":
                validations.append(q)
                continue
            stats=[]
            for chain in saved["chains"]:
                for draw in chain["draws"]:
                    target.set_position(torch.tensor(draw,dtype=torch.float64))
                    table=full_masses(target)
                    fixed=[None if i in random else value for i,value in enumerate(evidence)]
                    joint,base=finite_mass(table,evidence),finite_mass(table,fixed)
                    probabilities=[]
                    for outcome in itertools.product(*(range(target.model.dimensions[i]) for i in targets)):
                        mask=evidence.copy()
                        for i,value in zip(targets,outcome,strict=True):
                            mask[i]=value
                        probabilities.append(finite_mass(table,mask)/joint)
                    stats.append((joint/base,probabilities))
            denom=sum(w for w,_ in stats)
            mean=[sum(w*p[j] for w,p in stats)/denom for j in range(len(q["probabilities"]))]
            info=sum(w*sum(v*math.log(v/m) for v,m in zip(p,mean,strict=True) if v>0) for w,p in stats)/denom
            assert max(abs(x-y) for x,y in zip(mean,q["probabilities"],strict=True))<1e-10
            assert abs(info-q["parameter_information"])<1e-10
            cells=list(itertools.product(*(range(target.model.dimensions[i]) for i in targets)))
            for projection,row in zip(projections,q["projections"],strict=True):
                assert row["positions"]==projection
                if row["status"]!="supported":
                    continue
                fibres={}
                for index,cell in enumerate(cells):
                    fibres.setdefault(tuple(cell[i] for i in projection),[]).append(index)
                expected=0.0
                for indices in fibres.values():
                    m=sum(mean[i] for i in indices)
                    for weight,values in stats:
                        conditional=sum(values[i] for i in indices)
                        if conditional>0:
                            expected+=weight*conditional*math.log(conditional/m)/denom
                assert abs(expected-row["parameter_information"])<1e-10
            observed = [samples[0]["values"][i] for i in targets]
            if len(observed)>1:
                observed[-1] = None
            direct,_=native_request("query_circuit",{**query,"outcome_evidence":[observed]},job["snapshot"],config)
            assert direct["execution_status"]=="completed"
            value=direct["value"]["rows"][0]
            if value["status"]=="supported":
                outcomes=itertools.product(*(range(target.model.dimensions[i]) for i in targets))
                expected=sum(p for cell,p in zip(outcomes,mean,strict=True)
                             if all(x is None or x==v for x,v in zip(observed,cell,strict=True)))
                assert abs(value["event_probability"]-expected)<1e-10
                assert abs(value["log_evidence"]-q["log_evidence"])<1e-10
            validations.append({"status":q["status"],"random_inputs":random,"information":info,
                                "diagnostics":q["diagnostics"],"event_mass":value,"observed":observed,
                                "projections":q["projections"]})
    result={"source":readback["source"],"job":readback["job"],"target":saved["target"],"parameters":len(z),
            "max_derivative_error":max(errors),"events":len(samples),"chains":len(saved["chains"]),"completed":[c["completed"] for c in saved["chains"]],
            "status":saved["status"],"diagnostics":saved["parameter_diagnostics"],"validated_queries":validations,
            "contract":contract,"masks":len(masks),"max_mask_error":mask_error,"worker_processes":processes,
            "artifact":member["artifact"],"original_chain":member["posterior"],"original_target":old["target"],
            "qualification":"archived_artifact_numerical_equivalence"}
    (destination/"readback.json").write_text(json.dumps(result))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    parser.add_argument("destination",type=Path)
    parser.add_argument("--slices",type=int,required=True)
    args=parser.parse_args()
    print(json.dumps(audit(args.archive,args.destination,args.slices)))
