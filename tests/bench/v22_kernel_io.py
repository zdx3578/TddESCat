"""Paired pipe measurements, with all original inputs and work replies preserved."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]/"python/src"),
                    str(Path(__file__).resolve().parents[2])]

from scripts.v22_operational import digest, require
from tests.bench.v22_pair_audit import ROOT, ask_gain, kernel, panels


def consume(service, batch):
    ask, meter = service
    before = meter["sent"], meter["received"]
    start = perf_counter_ns()
    rows = [ask_gain(ask, n, body, True) for _, _, n, body, _ in batch]
    timing = perf_counter_ns()-start
    wire = [meter["sent"]-before[0], meter["received"]-before[1]]
    require(all(reply[:3]+reply[7:] == case[-1] for reply, case in zip(rows, batch, strict=True)),
            "changed frozen result")
    return rows, [timing, *wire]


def compare(settings, parent):
    sha = subprocess.check_output(["git", "-C", parent, "rev-parse", "HEAD"], text=True).strip()
    require(sha == "7ea6ca0669f699746b67b05ac6eec3fafd2e0705" and
            not subprocess.check_output(["git", "-C", parent, "status", "--porcelain"]),
            "unfrozen comparison")
    data = ROOT/"tests/fixtures/v22_pairs/production.tsv.gz"
    batch = [case for panel in panels(data) for case in panel]
    with ExitStack() as stack:
        services = [stack.enter_context(kernel(settings, root=root)) for root in (parent, ROOT)]
        baseline, _ = consume(services[0], batch)
        actual, _ = consume(services[1], batch)
        require(actual == baseline, "changed work")
        samples = [[], []]
        for r in range(10):
            for i in (r % 2, 1-r % 2):
                rows, costs = consume(services[i], batch)
                require(rows == baseline, "unstable stream")
                samples[i].append(costs)
    # Byte counts include the pid and sequence; these can have different
    # decimal lengths across independent sessions.
    return dict(parent=sha, replies=digest(baseline), requests=len(batch), samples=samples,
                median_ns=[median(row[0] for row in group) for group in samples])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("settings", type=Path)
    parser.add_argument("parent", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.settings, args.parent)))
