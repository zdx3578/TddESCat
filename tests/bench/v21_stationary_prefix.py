"""Recheck stationary opportunities against already paid public responses."""
import argparse
import json
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import ordered_event_paths, read_public_file
from scripts.v21_stationary_opportunities import StationaryCensus


def inspect(run):
    public = Path(run["path"])
    counts = Counter()
    previous = None
    audit = StationaryCensus()
    wanted = {r["ref"]: r for r in run["rows"]}

    @lru_cache(maxsize=32)
    def receipt(ref):
        event = json.loads(read_public_file(public, Path("events") / (ref + ".json"))[0])
        return event, public_response(public, event)

    for path in ordered_event_paths(public):
        event, response = receipt(path.stem)
        check_command_binding(public, event, response["game_id"], previous=previous)
        prior = previous[1] if previous else None
        previous = event, response
        if not event["action"]["id"]:
            audit.reset(prior, response)
            continue
        name = event["command_ref"] + ".json"
        row = wanted.pop(event["event_id"], None)
        if row:
            data, _ = read_public_file(public, Path("decisions") / name)
            if sha256(data).hexdigest() != event["dispatch"]["decision_sha256"]:
                raise ValueError("Unsealed spatial proposal")
            decision = json.loads(data)
            counts["offers"] += 1
            counts["ordinary"] += bool(row["input"]["domain"])
            expected = audit.rebuild(row["input"], event, prior, receipt)
            if expected != row["basis"]:
                raise ValueError(f"Different stationary reconstruction at {path}")
            review = decision.get("spatial_probe_review")
            counts["eligible"] += expected is not None
            counts["reported"] += review is not None
            counts["omitted"] += expected is not None and review is None
            counts["invalid"] += review is not None and review["basis"] != expected
        check = json.loads(read_public_file(public, Path("checks") / name)[0])
        audit.observe(event, prior, response, check)
    if wanted:
        raise ValueError("Spatial opportunity without actual command")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    total = Counter()
    for line in args.input.open():
        run = json.loads(line)
        record = inspect(run)
        print(run["path"], dict(record), flush=True)
        total.update(record)
    print(json.dumps(total))
