"""Pair archived branch proposals with new pre-dispatch native diagrams."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import json

from scripts.v21_action_category import require, verify_ticket
from scripts.v21_common_actions import verify_worker


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def semantic(row):
    """Exclude measured durations and process identity. Keep the Rust operation and both wire values."""
    row = dict(row)
    row.pop("elapsed_ns")
    if "backend" in row:
        backend = row["backend"].copy()
        backend.pop("elapsed_ns")
        backend.pop("generation")
        row["backend"] = backend
    return row


def wire(row):
    return json.dumps(row, allow_nan=False, sort_keys=True, separators=(",", ":"))


def check(old, current, session, expected):
    counts = Counter()
    with gzip.open(old) as past, gzip.open(current) as live:
        for raw, issued in zip(past, live, strict=True):
            a, b = json.loads(raw), json.loads(issued)
            arms = a.pop("arms")
            offers = b.pop("arms")
            require(wire(a) == wire(b), "Different public prefix")
            counts["receipts"] += 1
            for ref, proposal in zip(arms, offers, strict=True):
                mode = proposal["mode"]
                prefix = mode + "_"
                category = proposal.pop("category")
                counts.update(verify_ticket(dict(category=category, control=proposal,
                                                 version=session["common_action_version"]), session))
                require(wire(semantic(ref)) == wire(semantic(proposal)),
                        f"Changed plan or worker decision at input {current.name} {b['index']} {mode}")
                counts[prefix + "checked"] += 1
                if "backend" in proposal:
                    result = verify_worker(proposal["backend"], str(b["index"]))
                    require(result == proposal["command"], "Different outcome of Rust selection")
                    counts[prefix + "worker"] += 1
                plan = proposal.get("plan")
                if plan:
                    counts[prefix + "plans"] += 1
                    counts[prefix + "shared"] += bool(plan.get("shared_bindings"))
    require(counts["receipts"] == expected, "Incomplete native proposals")
    return counts


def compare(source, archived, live):
    session = json.loads((live / "session.json").read_bytes())
    seal = json.loads((archived / "sealed.json").read_bytes())
    result = []
    total = Counter()
    for i, (p, t) in enumerate(zip(source, seal["tallies"], strict=True), 1):
        name = f"offers-{i}.jsonl.gz"
        require(digest(p) == t["source"] and digest(archived/name) == t["result"], "Unsealed source")
        counts = check(archived/name, live/name, session, t["count"])
        result.append(dict(source=digest(p), matrix=digest(live/name), counts=counts))
        total.update(counts)
    require(0 < total["observed_shared"] <= total["observed_plans"] and total["cap_bindings"] > 0,
            "No shared plans with native evidence")
    return dict(total=total, batches=result, session=session)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("archived", "live"):
        parser.add_argument(key, type=Path)
    parser.add_argument("inputs", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.inputs, args.archived, args.live), sort_keys=True, indent=2))
