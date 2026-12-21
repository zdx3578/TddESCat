"""Rebuild the lower solver experiments on already audited native windows."""
from pathlib import Path
import argparse
import json

from scripts.v19_method_order import generator_body
from scripts.v20_target_audit import load, require
from scripts.v21_cover_modifiers import fit, inputs, program, verify_arms
from tests.bench.v14_computation_process import canonical, digest


def cases(public):
    records = []
    for receipt in (public / "learning/self-diagnosis").glob("*/*committed-*.json"):
        ref = load(receipt)["record"]
        record = load(public / "blobs" / ref, ref)
        if record["phase"] == "settled" and not record["frozen"] and not record["cognition"]["open"]:
            records.append(record)
    records.sort(key=lambda r: r["end_step"])
    for earlier, later in zip(records, records[1:]):
        require(earlier["end_step"] < later["start_step"], "Overlapping windows")
        if all((r.get("discovery") or {}).get("generator", {}).get("parent") == digest(generator_body())
               for r in (earlier, later)):
            yield dict(game=earlier["game"], start=earlier["end_step"], stop=later["end_step"],
                       train=earlier["discovery"]["menu"], held=later["discovery"]["menu"])


def check(case, result):
    parent = digest(generator_body())
    train = inputs(case["train"], parent, training=True)
    held = inputs(case["held"], parent)
    before = program()
    model = fit(before, train, [])
    require(canonical(result["fit"]) == canonical(model), "Different modifier training result")
    tests = result["comparisons"]
    if model["status"] == "generated":
        excluded = {g for trial in model["roots"] for g in trial["row"]["groups"]}
        for x, report in zip((h for h in held if excluded.isdisjoint(h["groups"])), tests, strict=True):
            verify_arms(before, model["next"], x, report)
    else:
        require(not tests, "Transfer without a fitted edit")
    return dict(game=case["game"], train=case["start"], held=case["stop"], status=model["status"],
                compared=len(tests), reduced=sum(t["status"] == "reduced" for t in tests),
                cells=[sum(t["arms"][i]["supplied"] for t in tests) for i in range(3)],
                solves=[sum(t["arms"][i]["solves"] for t in tests) for i in range(3)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", nargs="+", type=Path)
    parser.add_argument("--log", type=Path)
    args = parser.parse_args()
    rows = (case for public in args.public for case in cases(public))
    if args.log:
        for item, line in zip(rows, args.log.read_text().splitlines(), strict=True):
            print(json.dumps(check(item, json.loads(line))))
    else:
        for item in rows:
            print(json.dumps(item))
