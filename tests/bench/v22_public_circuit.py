"""Reconstruct public click or coordinate-free command designs from original receipts."""
import argparse
import hashlib
import json
from pathlib import Path
import resource
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"python/compute/src"))

import torch

from tddesc_compute import posterior
from tddesc_compute.service_work import measured_work


def read(path, content_addressed=False):
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if content_addressed and path.name != digest:
        raise ValueError("Changed circuit blob")
    return digest, json.loads(data)


def replay(decision, model, checkpoint, isolated, circuit_model=None):
    source, raw = read(decision)
    artifact_id, fitted = read(model, True)
    checkpoint_id, chains = read(checkpoint, True)
    artifact = fitted["artifact"]
    prediction = raw["circuit_prediction"]
    members = [m for m in prediction["members"] if m["parameter_checkpoint"] == checkpoint_id]
    n = len(prediction["conditions"])
    before = list(range(n))
    if circuit_model is None:
        if n != 3:
            raise ValueError("Supply --circuit-model for multi-variable action conditions")
        targets = chains["contract"]["receipt"]
    else:
        model_id, bound = read(circuit_model, True)
        if model_id != prediction["model_ref"] or len(members) != 1:
            raise ValueError("Unbound circuit or checkpoint")
        member = bound["members"][members[0]["id"]]
        if (member["artifact"] != artifact_id or member["posterior"] != checkpoint_id
                or member["parameters"] != members[0]["parameters"]
                or bound["job"]["dimensions"] != artifact["dimensions"]):
            raise ValueError("Changed circuit member")
        targets = [t-1 for t in bound["job"]["targets"]]
    if (len(members) != 1 or not (members[0]["parameters"] == posterior.digest(artifact)
                                  == chains["artifact_sha256"] == fitted["parameter_sha256"])
            or prediction["random"] or prediction["outside"] or chains["status"] != "qualified"
            or not n or artifact["dimensions"][0] != 7 or chains["contract"]["before"] != before
            or chains["contract"]["receipt"] != list(range(n, len(artifact["dimensions"])))):
        raise ValueError("Not a bound action/x/y posterior")
    expected = members[0]["forecast"]
    suffix = [None]*len(chains["contract"]["receipt"])
    selected = prediction["conditions"][0]
    if selected == 5:
        if n < 3 or artifact["dimensions"][:3] != [7, 64, 64] or any(
                v is not None for v in prediction["conditions"][3:]):
            raise ValueError("Not a public click-only projection")
        inputs = [[a["id"]-1, a["x"], a["y"], *prediction["conditions"][3:], *suffix]
                  for item in raw["candidates"] if (a := item["action"])["id"] == 6]
    else:
        if circuit_model is None or any(v is not None for v in prediction["conditions"][1:]):
            raise ValueError("Expected a bound public action with no other measured values")
        inputs = []
        for item in raw["candidates"]:
            action = item["action"]
            if set(action) != {"id"} or type(action["id"]) is not int or action["id"] not in (1, 2, 3, 4, 5, 7):
                raise ValueError("Expected a coordinate-free menu")
            inputs.append([action["id"]-1, *prediction["conditions"][1:], *suffix])
    if len(inputs) != len(set(map(tuple, inputs))):
        raise ValueError("Duplicate input command")
    anchor = inputs.index(prediction["conditions"]+suffix)
    inputs.insert(0, inputs.pop(anchor))
    request = dict(artifact=artifact, evidence=inputs, target=targets,
                   posterior=chains, contract=prediction["posterior_contract"],
                   schema_sha256=prediction["schema_digest"],
                   projections=[r["quotient"] if "quotient" in r else r["positions"] for r in expected["projections"]])
    initial_threads = torch.get_num_threads()
    work = {}
    token = measured_work.set(work)
    try:
        start = perf_counter()
        if isolated:
            result = dict(status="supported", rows=[
                posterior.query(dict(request, evidence=[r]))["rows"][0] for r in inputs])
        else:
            result = posterior.query(request)
        elapsed = perf_counter()-start
    finally:
        measured_work.reset(token)
    if torch.get_num_threads() != chains["threads"]:
        raise ValueError("Query ignored the posterior execution policy")
    if result["rows"][0] != expected or len(result["rows"]) != len(inputs):
        raise ValueError("Original paid prediction or command coverage changed")
    return result, dict(decision=source, model=artifact_id, checkpoint=checkpoint_id, isolated=isolated,
                        request=posterior.digest(request), output=posterior.digest(result), seconds=elapsed,
                        initial_threads=initial_threads, threads=torch.get_num_threads(),
                        rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, work=work, inputs=len(inputs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("decision", "model", "checkpoint", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--isolated", action="store_true")
    parser.add_argument("--circuit-model", type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    answer, report = replay(args.decision, args.model, args.checkpoint, args.isolated, args.circuit_model)
    raw = posterior.stable_bytes(answer)
    if args.reference and raw != args.reference.read_bytes():
        raise ValueError("Posterior designs changed")
    with args.output.open("xb") as stream:
        stream.write(raw)
    print(json.dumps(report, sort_keys=True))
