"""Restore the exact ordered revision record against a paid public receipt."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import gc

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                    str(Path(__file__).resolve().parents[2]/"python/src")]

from scripts.v14_public_prefix import read_public_check, read_public_file
from scripts.v14_public_validation import materialized_revisions, revision_ledger


def literal(rows):
    # Hash the exact compact JSON array in row order, not a set of definitions.
    total = 2
    digest = sha256(b"[")
    for i, row in enumerate(rows):
        data = json.dumps(row, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        if i:
            digest.update(b",")
            total += 1
        total += len(data)
        digest.update(data)
    digest.update(b"]")
    return total, digest.hexdigest()


def measure(public, command):
    raw = read_public_file(public, Path("checks")/(command+".json"))[0]
    source = sha256(raw).hexdigest()
    packed = json.loads(raw)
    count = packed["revision_terms"]["count"]
    del packed
    rows = read_public_check(public, command+".json", raw=raw)["revisions"]
    original = literal(rows)
    pointer = revision_ledger(rows, source)
    ref = rows[0]["event_ref"]
    event = dict(command=command, event=ref, **pointer)
    del rows, raw
    gc.collect()
    encoded = json.dumps(pointer, separators=(",", ":"), ensure_ascii=False).encode()
    reread = materialized_revisions(public, event)
    if original != literal(reread):
        raise ValueError("Ordered meanings or an occurrence changed")
    return dict(event=ref, check=source, rows=len(reread), terms=count, inline=original[0],
                ledger=len(encoded), meanings=original[1], linked=sha256(encoded).hexdigest())


if __name__ == "__main__":
    for item in sys.argv[2:]:
        print(json.dumps(measure(Path(sys.argv[1]), item), sort_keys=True), flush=True)
