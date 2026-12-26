"""Read-only check of monitor contention across active native diagnostics."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from statistics import median
import sys
from time import monotonic_ns

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT), str(ROOT/"scripts")]

from tddesc_tools.resource_watch import process_tree


def snapshot(pid):
    start = monotonic_ns()
    processes, missing = process_tree(pid)
    assert any(k[0] == pid for k in processes), "diagnostic is no longer running"
    return dict(root=pid, collector=os.getpid(), elapsed_ns=monotonic_ns()-start,
                processes=len(processes), threads=sum(len(p["tasks"]) for p in processes.values()),
                missing=sorted(missing))


def experiment(roots):
    from scripts.v22_acceptance import collectors
    assert len(set(roots)) == len(roots) and len(roots) > 1
    results = {}
    for name, pool in [("threads", ThreadPoolExecutor), ("native", collectors)]:
        begin = monotonic_ns()
        samples = []
        with pool(len(roots)) as executor:
            for i in range(4):
                start = monotonic_ns()
                series = list(executor.map(snapshot, roots, chunksize=1))
                elapsed = monotonic_ns()-start
                assert [r["root"] for r in series] == roots
                samples.append(dict(index=i, wall_ns=elapsed, rows=series))
        results[name] = dict(elapsed_ns=monotonic_ns()-begin, series=samples,
                             median_after_start_ns=median(r["wall_ns"] for r in samples[1:]))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    pids = []
    for path in sorted(args.source.glob("checks/*/resources-diagnostic-*.jsonl")):
        with path.open() as f:
            r = json.loads(f.readline())
        assert r["kind"] == "start" and r["role"] == "diagnostic"
        pids.append(r["root"])
    print(json.dumps(experiment(pids), indent=2))
