"""Compare complete public histories and count gains and losses at fixed commands."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys


def compare(left, right):
    identity = [json.loads((root / "identity.json").read_bytes()) for root in (left, right)]
    for field in ("games", "catalog_sha256", "ordinary_actions", "sdk"):
        if identity[0][field] != identity[1][field]:
            raise ValueError("different collections")
    counts, by_action = Counter(), {}
    for game in identity[0]["games"]:
        name = game + ".jsonl.gz"
        with gzip.open(left / name) as first, gzip.open(right / name) as second:
            pending = None
            for old_record, new_record in zip(first,second,strict=True):
                original, updated = json.loads(old_record), json.loads(new_record)
                kind = original["kind"]
                if (kind, original["number"]) != (updated["kind"], updated["number"]):
                    raise ValueError("events not aligned")
                counts[kind] += 1
                before, after = original["value"], updated["value"]
                if kind in ("receipt", "reset") and before != after:
                    raise ValueError("different public inputs")
                if kind == "dispatch":
                    if pending is not None or before["action"] != after["action"]:
                        raise ValueError("unpaired or unequal issued actions")
                    pending = str(before["action"][0])
                    counts["changed_target"] += before["route"]["target"] != after["route"]["target"]
                    counts["different_menu"] += before["route"]["commands"] != after["route"]["commands"]
                if kind == "settlement" and pending is not None:
                    if before["continuous"] != after["continuous"]:
                        raise ValueError("boundary mismatch")
                    if before["continuous"]:
                        if before["changed"] != after["changed"]:
                            raise ValueError("unequal outcomes")
                        row = by_action.setdefault(pending,Counter())
                        row["compared"] += 1
                        if before["changed"]:
                            row["nonempty"] += 1
                            row["exact_gain"] += after["exact"] and not before["exact"]
                            row["exact_loss"] += before["exact"] and not after["exact"]
                        for field in ("hits", "wrong", "missed"):
                            row[field+"_delta"] += after[field] - before[field]
                    pending = None
            if pending is not None:
                raise ValueError("missing last receipt")
    if counts["dispatch"] != len(identity[0]["games"]) * identity[0]["ordinary_actions"]:
        raise ValueError("incomplete suite")
    return dict(equal_public_inputs=True, equal_actions=True, records=counts, by_action=by_action)


if __name__ == "__main__":
    print(json.dumps(compare(*map(Path,sys.argv[1:])),indent=2))
