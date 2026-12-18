"""Re-evaluate every captured order operation from tests/julia/v21_order_replay.jl."""
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

from tests.bench.v14_program_process import Evidence, order_read, verify


def audit(root):
    counts = Counter()
    evidence = Evidence()
    for path in sorted(root.glob("*/audit.json")):
        sample = json.loads(path.read_bytes())
        verify(sample["game"] == path.parent.name, "Different public game")
        checked = dynamic = 0
        for receipt in sorted((path.parent / "learning" / "operations").glob("*.json")):
            raw = receipt.read_bytes()
            entry = json.loads(raw)
            verify(entry.get("family") == "orders" and entry.get("operation") == "recall"
                   and sha256(raw).hexdigest() == receipt.stem, "Changed or omitted order operation")
            info = entry["body"]
            order_read(info, evidence, {}, sample["seq"], entry["cutoff"])
            checked += 1
            dynamic += int(len(info["requests"]) > 6)
        verify(checked == sample["calls"] and dynamic == sample["dynamic"], "Incomplete replay")
        counts.update(games=1, checked=checked, dynamic=dynamic, reported_reorders=sample["changed"])
    verify(counts["games"] and counts["checked"], "No order operations")
    return counts


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])), sort_keys=True))
