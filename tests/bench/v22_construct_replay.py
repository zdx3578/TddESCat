"""Rebuild each historical attempt independently from a read-only public directory."""
import argparse
import json
from pathlib import Path

from scripts.v22_construct_effects import Effects, _load, batch
from scripts.v22_construct_replay import checked_join, origin_readings
from scripts.v22_health import require
from scripts.v22_receipts import inspect


def counterexamples(review, report):
    """Change only a fresh in-memory copy of a real public operand, never the archive."""
    rejected = []
    for task, item in report["tasks"].items():
        target = next((r for r in item["events"] if task != "45" or r["kind"] == "support"), None)
        if target is None:
            continue
        ref = target["event"]
        event, data = review._receipt(ref)
        decision = review._decision(ref)
        check = _load(review.public, "checks/" + event["command_ref"] + ".json")
        _, prior = review._receipt(event["before_ref"])
        step = report["steps"][target["step"]-1]
        if task == "43":
            readings = review.sources.steps[target["step"]-1]["slots"]
            changed = check["source_independence"]
            changed["derivations"]["calls"].pop()
            expected = "missing consumer declaration"
        elif task == "44":
            body = _load(review.public, "learning/operations/" + target["operation"] + ".json")["body"]
            if not body["join"]["pairs"]:
                continue
            body["join"]["pairs"].pop()
            expected = "row expansion"
        elif task == "45":
            trial = next(r for r in decision["public_relation_task"]["transitions"] if r["key"] == target["key"])
            trial.pop("support_relation")
            expected = "omitted its frozen factor"
        else:
            decision.pop("response_operator")
            expected = "missing or unbound operator"
        try:
            if task == "43":
                origin_readings(changed, readings, check["effect_query_checks"])
            elif task == "44":
                checked_join(body)
            elif task == "45":
                review._supports(event, decision, check, prior, data)
            else:
                review.search.check(event, decision, check, prior, data, step)
        except ValueError as err:
            require(expected in str(err), f"{task} unexpected failure on {ref}: {err}")
            rejected.append(dict(task=task, step=step["step"], event=ref, error=str(err)))
        else:
            raise AssertionError(f"{task} admitted missing proof at {ref}")
    return rejected


def replay(public, directory, reference=None):
    review = Effects(public, 5)
    calls = []
    review.on_count = lambda address, rec, snapshot: calls.append([address, rec["cutoff"], snapshot.get("output_snapshot")])
    from scripts.v22_phase_contract import public_reader_contracts
    strict, projected, available = public_reader_contracts(public)
    summary = inspect(public, directory / "receipts", require_projections=True, health_review=review,
                      strict_regions=strict, strict_projection=projected, strict_availability=available)
    if reference:
        recorded = json.loads(reference.read_bytes())
        actual = json.loads(json.dumps(summary))
        require(all(recorded[k] == actual[k] for k in ("game", "actions", "resets", "last_prefix", "commitments",
                                                       "by_action", "counts")), "changed historical attempt")
    report = review.finish(summary)
    require(json.loads(json.dumps(report)) == report, "unstable JSON")
    health = dict(construct_effects=report, relations=dict(origins=review.sources.finish(summary["actions"])))
    delivery = batch([dict(game=summary["game"], receipts=summary, health=health)])
    negatives = counterexamples(review, report)
    for name, content in (("construct", report), ("batch", delivery), ("counts", calls), ("rejected", negatives)):
        (directory / (name + ".json")).write_text(json.dumps(content, ensure_ascii=False, indent=2))
    print(summary["game"], summary["actions"], summary["last_prefix"],
          {task: record["counts"] for task, record in report["tasks"].items()}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    replay(args.public, args.directory, args.reference)
