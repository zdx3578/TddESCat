"""Cross-check constructed Julia guard evidence, including deliberate corruptions."""

import json
import sys
from copy import deepcopy
from pathlib import Path

from tests.bench.v14_construction_process import components
from tests.bench.v16_relation_evidence import compiled_guard, composed_guard_evidence


def main(public):
    fixture = json.loads((public / "held-out.json").read_bytes())
    events = fixture["events"]
    checked = []
    for case in fixture["cases"]:
        packet = json.loads((public / "publication/constructed" / (case["certificate"] + ".json")).read_bytes())
        cert = packet["certificate"]
        candidate = next(c for c in cert["candidates"] if c["entry"]["stable_id"] == case["definition"])
        rec = next(v for v in cert["incidence_views"] if v["connectivity"] == candidate["connectivity"])
        calls = {case["definition"]: [(case["heldout"], "held-out-query", case["read"])]}
        rows = composed_guard_evidence(public, packet, rec, events, calls, {}, components)
        result = next(r for r in rows if r["definition"] == case["definition"])
        assert result["uses"] == [dict(event=case["heldout"], query="held-out-query", truth="proven")]
        for field in ("left", "output", "truth"):
            corrupt = deepcopy(candidate)
            if field == "left":
                corrupt["composition"]["comparisons"][0]["left"] = "unknown_truth"
                changed = dict(cert, candidates=[corrupt])
                action = lambda: composed_guard_evidence(public, dict(packet, certificate=changed),
                                                           rec, events, calls, {}, components)
            elif field == "output":
                corrupt["entry"]["definition"]["body"]["args"].reverse()
                action = lambda: compiled_guard(public, packet, corrupt)
            else:
                charges = {case["definition"]: [(case["heldout"], "held-out-query", dict(case["read"], truth="disproven"))]}
                action = lambda: composed_guard_evidence(public, packet, rec, events, charges, {}, components)
            try:
                action()
            except ValueError:
                continue
            raise AssertionError(f"Accepted altered {field}")
        checked.append(result["definition"])
    assert len(set(checked)) == 2
    print("Verified two published guards and their held-out calls; rejected six alterations.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
