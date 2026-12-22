"""Compare isolated ticket reconstruction with all paid commands and their untouched checks."""
import argparse
import json
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import ordered_event_paths, read_public_file
from scripts.v21_stationary_opportunities import StationaryCensus


def inspect(public, stream):
    counts = Counter()
    audit = StationaryCensus()
    previous = None
    rows = iter(stream)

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
        data, _ = read_public_file(public, Path("decisions") / name)
        if sha256(data).hexdigest() != event["dispatch"]["decision_sha256"]:
            raise ValueError("Unsealed dispatch")
        decision = json.loads(data)
        check = json.loads(read_public_file(public, Path("checks") / name)[0])
        row = json.loads(next(rows, "{}"))
        if set(row) != {"ref", "result"} or row["ref"] != event["event_id"]:
            raise ValueError("Missing or reordered stationary reconstruction")
        result = row["result"]
        emitted = {} if result is None else {"stationary_response": result}
        audit.consume(decision, event, prior, response, {**emitted, "spatial_feedback": check.get("spatial_feedback")},
                      receipt, enabled=True)
        counts["actions"] += 1
        if result is not None:
            counts["reviews"] += 1
            counts["issued"] += result["issued"]
            counts["sponsored"] += result["sponsored"]
            if result["issued"]:
                counts[result["receipt"]["status"]] += 1
        if check.get("stationary_response") != result or ("stationary_response" in check) != bool(emitted):
            counts["original_mismatches"] += 1
    if next(rows, None) is not None or not counts["actions"]:
        raise ValueError("Empty or extra dispatches")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("reconstruction", type=Path)
    args = parser.parse_args()
    with args.reconstruction.open() as stream:
        counts = inspect(args.public, stream)
    print(json.dumps(counts))
    if counts["original_mismatches"]:
        raise SystemExit(1)
