"""Compare checked public revision projections on the same sealed events."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root/"python/src")]

from scripts.v14_public_prefix import read_public_check, read_public_file
from scripts.v14_public_validation import revision_ledger


def measure(public, command, *, headers):
    raw = read_public_file(public, Path("checks")/(command+".json"))[0]
    start = perf_counter()
    rows = read_public_check(public, command+".json", raw=raw, revision_headers=headers)["revisions"]
    read_sec = perf_counter() - start
    encoded = revision_ledger(rows, sha256(raw).hexdigest())
    ledger = json.dumps(encoded, separators=(",", ":"), ensure_ascii=False).encode()
    refuted = [row for row in rows if row.get("refuted_queries")]
    if headers and any(("parent_meaning" in r or "replacement_meaning" in r) for r in rows
                       if not r.get("refuted_queries")):
        raise ValueError("Unexpected editable meaning")
    return dict(command=command, rows=len(rows), refuted=len(refuted), linked=sha256(ledger).hexdigest(),
                answers=sha256(json.dumps(refuted, sort_keys=True).encode()).hexdigest(),
                headers=headers, read_sec=read_sec)


if __name__ == "__main__":
    if sys.argv[2] not in ("full", "headers"):
        raise ValueError("Expected full or headers")
    for item in sys.argv[3:]:
        print(json.dumps(measure(Path(sys.argv[1]), item, headers=sys.argv[2] == "headers"), sort_keys=True),
              flush=True)
