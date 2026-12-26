"""Cost preview of physical reconstructions in the first menu sample only."""

import argparse
from collections import Counter
from pathlib import Path
from statistics import median

from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import digest, require, save


def estimate(register, physical):
    registration = read(register)
    n = registration["deficit"]
    reports, total = [], Counter()
    for i, question in enumerate(registration["groups"][:n]):
        path = physical/"groups"/f"{i:04d}"/"part-00000"
        record = read(path/"part.json")
        require(record["seal"] == digest(register) and record["question"] == stamp(question)
                and digest(path/"rows.jsonl.gz") == record["rows"], "modified sample")
        cases = list(records(path/"rows.jsonl.gz"))
        count = len(cases)
        require(count == record["end"] and 0 < count <= registration["sample"]
                and (count == registration["sample"] or record["status"] != "continue"), "short pilot")
        wall = [c["wall_ns"] for c in cases]
        remaining = question["remaining"]-count if record["status"] == "continue" else 0
        payload = (path/"rows.jsonl.gz").stat().st_size
        weights = Counter(sessions=count, remaining=remaining, measured_wall_ns=sum(wall), measured_bytes=payload,
                          estimated_bytes=payload*remaining//count, estimated_ns=round(median(wall)*remaining),
                          mean_ns=round(sum(wall)*remaining/count))
        total.update(weights)
        total.update({"actual_"+k: v for k, v in record["costs"].items()})
        reports.append(dict(group=i, initial=wall[0], ceiling=max(wall), median=median(wall),
                            status=record["status"], counts=weights, peak_rss_kib=record["rss_kib"]))
    return dict(total=total, register=digest(register), groups=reports, worker_peak=max(r["peak_rss_kib"] for r in reports))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("register", "physical", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    report = estimate(args.register, args.physical)
    save(args.output, report)
    print(report["total"], report["worker_peak"], digest(args.output))
