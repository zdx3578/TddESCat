"""Reconstruct a complete public click design comparison from original receipts."""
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


def replay(decision, model, checkpoint, isolated):
    source, raw = read(decision)
    artifact_id, fitted = read(model, True)
    checkpoint_id, chains = read(checkpoint, True)
    artifact = fitted["artifact"]
    prediction = raw["circuit_prediction"]
    members = [m for m in prediction["members"] if m["parameter_checkpoint"] == checkpoint_id]
    if (len(members) != 1 or not (members[0]["parameters"] == posterior.digest(artifact)
                                  == chains["artifact_sha256"] == fitted["parameter_sha256"])
            or prediction["random"] or prediction["outside"] or chains["status"] != "qualified"
            or artifact["dimensions"][:3] != [7, 64, 64] or chains["contract"]["before"] != [0, 1, 2]):
        raise ValueError("Not a bound action/x/y posterior")
    expected = members[0]["forecast"]
    suffix = [None]*len(chains["contract"]["receipt"])
    inputs = [[a["id"]-1, a["x"], a["y"], *suffix] for item in raw["candidates"]
              if (a := item["action"])["id"] == 6]
    if len(inputs) != len(set(map(tuple, inputs))):
        raise ValueError("Duplicate input command")
    anchor = inputs.index(prediction["conditions"]+suffix)
    inputs.insert(0, inputs.pop(anchor))
    request = dict(artifact=artifact, evidence=inputs, target=chains["contract"]["receipt"],
                   posterior=chains, contract=prediction["posterior_contract"],
                   schema_sha256=prediction["schema_digest"], projections=[r["quotient"] for r in expected["projections"]])
    torch.set_num_threads(chains["threads"])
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
    if result["rows"][0] != expected or len(result["rows"]) != len(inputs):
        raise ValueError("Original paid prediction or command coverage changed")
    return result, dict(decision=source, model=artifact_id, checkpoint=checkpoint_id, isolated=isolated,
                        request=posterior.digest(request), output=posterior.digest(result), seconds=elapsed,
                        rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, work=work, inputs=len(inputs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("decision", "model", "checkpoint", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--isolated", action="store_true")
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    answer, report = replay(args.decision, args.model, args.checkpoint, args.isolated)
    raw = posterior.stable_bytes(answer)
    if args.reference and raw != args.reference.read_bytes():
        raise ValueError("Posterior designs changed")
    with args.output.open("xb") as stream:
        stream.write(raw)
    print(json.dumps(report, sort_keys=True))
