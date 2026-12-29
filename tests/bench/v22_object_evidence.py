"""Publish complete, per-edge status tables after the two independent archived reviews."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT
from scripts.v22_operational import require
from tests.bench.v22_generated_reads import checksum
from tests.bench.v22_guard_occurrences import line
from tests.bench.v22_phase_holdout import ENROLLMENT

LOCK = ENROLLMENT.with_name("29-object-intent.json")
STAMP = "754b213b00241043d2f3620acbadbf413674e62b5652a266ad744cccc444cc9a"
SOURCES = {
    "legacy": ("1a41d3d5e75e7f0f3c5f04ffde49b9f1e85a83cf4acbbf6f4ca5e240fb0564b5",
               "b9d6b29fa2736532e246c8062178923300f051fe21546481e7a18fd8efaf08d8"),
    "ordinary": ("3e3b3ed453204650426bc7b7bc583a092e77d38189cce9530a66c7fdecd7a674",
                 "40c659a192877de25a86253233f072ef58fbda7742c85c99a75310f3f291f06a"),
}


def compact(root, name, spec):
    label = "archive" if name == "legacy" else name
    require(checksum(LOCK.with_name(spec[label])) == spec[label+"_sha256"], "different enrolled cases")
    summary, blind = SOURCES[name]
    folder, report = root/(name+"-01"), root/("blind-"+name+"-01.json")
    require(checksum(folder/"summary.json") == summary and checksum(report) == blind, "different assessment")
    raw, review = json.loads((folder/"summary.json").read_bytes()), json.loads(report.read_bytes())
    audit = review["member_observations"]
    require(raw["actions"] == spec[label+"_commands"] and len(raw["games"]) == spec[label+"_cases"] and
            audit["summary"] == summary and not raw["selected"] and raw["counts"] == audit["charges"] and
            review["complete_capture"], "incomplete scheduled data")
    cases = {}
    for game in raw["games"]:
        row = json.loads((folder/(game+".json")).read_bytes())
        require(checksum(folder/(game+".jsonl.gz")) == audit["games"][game]["trace"] == row["trace"],
                "different event record")
        cases[game] = dict(trace=row["trace"], issued=row["issued"], actions=row["actions"],
                           objects=row["objects"], phases=row["phases"], charges=row["charges"],
                           decisive=audit["games"][game]["counts"])
    tables = {}
    for field, size in (("dimensions", 63), ("dependencies", 189), ("feedback", 140), ("layers", 7)):
        items = review[field]
        counts = Counter(r["status"] for r in items)
        require(len(items) == size and counts["unverified"] == review["unresolved"]["counts"][field] and
                all(counts[k] == v for k, v in review["counts"][field].items()), "missing graph evidence")
        tables[field] = [dict({k: r[k] for k in ("index", "name", "view", "layer", "source", "target", "reason")
                               if k in r}, status=r["status"], examples=r["examples"]) for r in items]
    return dict(report=blind, summary=summary, actions=raw["actions"], counts=raw["counts"], games=cases,
                grades=review["counts"], unresolved=review["unresolved"]["counts"], tables=tables,
                views=review["views"], examples={k: v for k, v in review["outside"]["projections"].items()
                                                if k.startswith("recurrence_")})


def produce(root, path):
    require(checksum(LOCK) == STAMP, "changed criteria")
    spec = json.loads(LOCK.read_bytes())
    require(all(checksum(ROOT/k) == v for k, v in spec["rule_sha256"].items()), "changed observer")
    result = dict(enrollment=STAMP, identity=False, causality=False, control=False, new_sdk=False,
                  **{name: compact(root, name, spec) for name in SOURCES})
    with path.open("xb") as output:
        output.write(line(result))
    return checksum(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    print(produce(args.root, args.path))
