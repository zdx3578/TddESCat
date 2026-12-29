"""Replay archived HMC jobs from their original public frozen input, without an SDK."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import resource
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"python/compute/src"))
from tddesc_compute import posterior


def read_blob(public, ref):
    if not re.fullmatch("[a-f0-9]{64}", ref):
        raise ValueError("Invalid circuit reference")
    raw = (public/"blobs"/ref).read_bytes()
    if hashlib.sha256(raw).hexdigest() != ref:
        raise ValueError("Changed content-addressed circuit")
    return json.loads(raw)


def replay(public, job_id):
    if not re.fullmatch("[a-f0-9]{64}", job_id):
        raise ValueError("Invalid circuit job")
    head = json.loads((public/"learning"/"circuit-jobs"/(job_id+".json")).read_bytes())
    report = read_blob(public, head["ref"])
    if not job_id == head["id"] == report["id"]:
        raise ValueError("Circuit job changed")
    job = report["job"]
    config = job["fitting"]
    models = 0
    for key, binding in report["members"].items():
        if not binding.get("posterior"):
            continue
        expected = read_blob(public, binding["posterior"])
        fit = read_blob(public, binding["artifact"])
        artifact = fit["artifact"]
        if not (posterior.digest(artifact) == expected["artifact_sha256"]
                == fit["parameter_sha256"] == binding["parameters"]):
            raise ValueError("Fitted parameters changed")
        request = dict(artifact=artifact, samples=job["samples"], contract=job["posterior_contract"],
                       schema_sha256=job["schema_digest"], threads=config["backend"]["threads"],
                       policy=config["posterior"])
        if posterior.target_identity(request) != expected["target"]:
            raise ValueError("Archived posterior has a different sampling target")
        state = None
        start = perf_counter()
        slices = 0
        while True:
            state = posterior.sample(dict(request, resume=state))
            slices += 1
            if state["status"] not in ("continuation_required", "readaptation_required"):
                break
            if (state["generation"] >= expected["generation"]
                    and state["chains"][0]["completed"] >= expected["chains"][0]["completed"]):
                break
        seconds = perf_counter()-start
        if posterior.stable_bytes(state) != posterior.stable_bytes(expected):
            raise ValueError(f"Rebuilt chain, RNG, layout, diagnosis or status changed for {key}")
        models += 1
        yield dict(job=job_id, report=head["ref"], member=key, artifact=binding["artifact"],
                   original=binding["posterior"], output=posterior.digest(state), status=state["status"],
                   slices=slices, chains=len(state["chains"]), transitions=sum(c["completed"] for c in state["chains"]),
                   parameter_groups=len(state["layout"]), seconds=seconds,
                   peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    if not models:
        raise ValueError("No original posterior checkpoints in this job")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("job", nargs="+")
    args = parser.parse_args()
    for identity in args.job:
        for entry in replay(args.public, identity):
            print(json.dumps(entry, sort_keys=True), flush=True)
