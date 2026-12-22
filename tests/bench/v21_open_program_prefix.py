"""Compare only original confirmed bindings. Report duplicated source events separately."""
import argparse
import json
from collections import Counter
from pathlib import Path

from scripts.check_v13_process import public_response
from scripts.v21_open_programs import checked_program, reconstruct
from scripts.v21_scoped_claims import receipt_root


def verified_bindings(public, bindings, *, historical=False):
    totals = Counter()
    roots = set()
    for binding in bindings.values():
        ref = binding["event_ref"]
        event = json.loads((public / "events" / (ref + ".json")).read_bytes())
        root = receipt_root(event)
        public_response(public, event)
        evidence = json.loads((public / "checks" / (event["command_ref"] + ".json")).read_bytes())["evidence"]
        proof = (reconstruct if historical else checked_program)(binding, event, evidence)
        graph = proof["graph"]
        n = len(graph["outputs"])
        totals.update(programs=1, outputs=n, inputs=proof["inputs"], calls=proof["calls"], shared=2*n-proof["inputs"])
        roots.add(root)
    return totals, roots


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("diagrams", nargs="*", type=Path)
    ap.add_argument("--ledger", type=Path, help="Sealed history saved before the diagram protocol")
    args = ap.parse_args()
    counts, events = Counter(), set()
    for source in args.diagrams:
        for r in json.loads(source.read_bytes()):
            tally, seen = verified_bindings(Path(r["public"]), r["bindings"])
            print(r["public"], tally)
            counts.update(tally)
            events.update(seen)
    print("round_trip", counts, "distinct_event_roots", len(events))
    if args.ledger:
        counts.clear()
        events.clear()
        for line in args.ledger.read_text().splitlines():
            public = Path(json.loads(line)["path"])
            for f in sorted((public / "learning").glob("job-*/observations.json")):
                tally, seen = verified_bindings(public, json.loads(f.read_bytes())["bindings"], historical=True)
                counts.update(tally)
                events.update(seen)
        print("historical_inputs", counts, "distinct_event_roots", len(events))
