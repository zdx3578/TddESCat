"""Check every restored invocation against the original decision on a frozen prefix."""
import argparse
import gc
import gzip
from hashlib import sha256
import json
from pathlib import Path
import resource
import time

from scripts.v14_public_prefix import expand_query_branches, public_decision_matches


def timed(contents):
    gc.collect()
    start = time.perf_counter_ns()
    cpu = time.process_time_ns()
    record = expand_query_branches(json.loads(contents))
    result = dict(cpu_ns=time.process_time_ns()-cpu, wall_ns=time.perf_counter_ns()-start,
                  peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    return record, result


def verify(original, candidate, source_digest):
    if sha256(original).hexdigest() != source_digest:
        raise ValueError("Changed source decision")
    observations = []
    for shared in (False, True, True, False, False, True):
        restored, costs = timed(candidate if shared else original)
        observations.append(dict(shared=shared, **costs))
        del restored
    record = json.loads(original)
    trial = json.loads(candidate)
    batch = record["query_batch"]
    result = expand_query_branches(trial)
    if result != record or not public_decision_matches(None, candidate, record):
        raise ValueError("Query tree or unrelated read changed")
    # Check type distinctions that ordinary Python equality (e.g. True == 1)
    # would lose. Dict order in Julia's restored JSON is not semantic.
    def digest(row):
        return sha256(json.dumps(row, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if digest(record) != digest(result):
        raise ValueError("Changed query material")
    ports = [e for a in batch["attempts"] for b in a["bindings"] for r in b["rejections"]
             for e in (r.get("evidence") or {}).get("effects", []) if "search" in e and e["branches"]]
    if not ports:
        raise ValueError("Missing numeric reads")
    return dict(source=source_digest, before=len(original), after=len(candidate),
                candidate=sha256(candidate).hexdigest(), blocks=len(trial["query_branch_storage"]["entries"]),
                requests=len(ports), branches=sum(len(e["branches"]) for e in ports),
                attempts=len(batch["attempts"]), semantic=digest(batch), timings=observations)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    raw = args.source.read_bytes()
    if args.source.suffix == ".gz":
        raw = gzip.decompress(raw)
    print(json.dumps(verify(raw, args.candidate.read_bytes(), args.sha256), sort_keys=True))
