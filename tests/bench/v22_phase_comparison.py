"""Historical opportunity search and optional before/after compatibility checks.

The retrospective score selects a game to investigate in a separate SDK run.
It is unavailable to either pre-dispatch predictor. Comparing traces requires
a previously verified legacy trace and a newly verified ordered-reader trace.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from scripts.v22_operational import digest, require
from tests.bench.v22_generated_reads import SOURCE, checksum, receipt_of


def archive(source):
    """Count distinct commands with unambiguous responses for a given input."""
    groups = defaultdict(lambda: defaultdict(set))
    first = prior = None
    with gzip.open(source, "rb") as stream:
        for line in stream:
            packet = json.loads(line)
            if packet["kind"] not in ("dispatch", "reset"):
                continue
            _, data = receipt_of(packet, next(stream))
            first = first or data
            if packet["kind"] == "dispatch":
                command = tuple(packet["value"]["action"])
                if command[0] == 6 and data["state"] == "NOT_FINISHED" and (
                        data["levels_completed"] == prior["levels_completed"]):
                    groups[digest(prior["frame"][-1])][command].add(digest(data["frame"]))
            prior = data
    counts = [len(arms) for arms in groups.values()
              if all(len(a) == 1 for a in arms.values()) and len(set().union(*arms.values())) > 1]
    return dict(game=source.name.split("-")[0], file=source.name, sha256=checksum(source),
                eligible=bool(groups) and 6 in first["available_actions"],
                distinct=sum(counts), largest=max(counts, default=0))


def legacy(paid, settled):
    """Remove only the new declaration, then independently reseal the old issue."""
    plan = paid["issue"]
    result = settled["result"]
    if not plan:
        require(result is None, "unissued settlement")
        return None
    old = plan.pop("seal")
    require(old == digest(plan) and old == result["source"], "changed pre-dispatch material")
    require(("region" in plan) == ("region" in result), "missing regional receipt")
    region = plan.pop("region", None)
    answer = result.pop("region", None)
    plan["seal"] = result["source"] = digest(plan)
    if region is None:
        return None
    require(answer["id"] == region["id"] and region["control"] is False, "unbound phase answer")
    return dict(number=paid["number"], status=answer["status"], alternatives=len(region["options"]),
                kind=[o["kind"] for o in region["options"]], additions=[o["added"] for o in region["options"]])


def compare(previous, current):
    require(previous.name == current.name and previous.resolve() != current.resolve(), "need distinct aligned traces")
    rows = []
    dispatches = 0
    extra = 0
    with gzip.open(previous, "rb") as old, gzip.open(current, "rb") as new:
        for prior, issue in zip(old, new, strict=True):
            closed, answer = next(old), next(new)
            a, b, c, d = map(json.loads, (prior, closed, issue, answer))
            require(not (a["issue"] or {}).get("region"), "comparison requires a legacy trace")
            require(legacy(a, b) is None, "unexpected old regional program")
            entry = legacy(c, d)
            require(a == c and b == d, "changed an existing answer or use")
            delta = len(issue)+len(answer)-len(prior)-len(closed)
            if entry is None:
                require(delta == 0, "changed storage without an opportunity")
            else:
                rows.append(entry)
            dispatches += 1
            extra += delta
    return dict(file=current.name, original=checksum(previous), current=checksum(current), dispatches=dispatches,
                unchanged=dispatches-len(rows), additional_bytes=extra,
                outcomes=dict(Counter(r["status"] for r in rows)), rows=rows)


def report(previous=None, current=None):
    require(bool(previous) == bool(current), "incomplete comparison")
    controls = sorted([archive(f) for f in SOURCE.glob("*.jsonl.gz")],
                      key=lambda a: (a["eligible"], a["distinct"], a["largest"], a["game"]), reverse=True)
    selected = next(item["game"] for item in controls if item["eligible"] and item["distinct"])
    comparisons = [] if not current else [compare(previous/f.name, f) for f in sorted(current.glob("events-*.jsonl.gz"))]
    require(not current or comparisons, "missing comparison traces")
    return dict(archive_only=True, selected=selected, controls=controls, comparisons=comparisons)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--current", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = report(args.previous, args.current)
    with args.output.open("x") as out:
        json.dump(summary, out, ensure_ascii=False, separators=(",", ":"))
