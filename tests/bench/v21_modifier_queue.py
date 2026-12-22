"""Compare pending proofs to the real, original modifier and full menu."""

from collections import Counter
import json
from pathlib import Path

from scripts.v20_target_audit import require
from scripts.v21_generator_ledger import check_transition, logical_ledger
from scripts.v21_generator_lineage import active_lineage
from scripts.v21_modifier_publication import expected_record, state, verify_record
from tests.bench.v14_computation_process import canonical, digest


def compare(chain, windows):
    sums = Counter()
    original = Counter()
    load = chain["records"].__getitem__
    ledger = {}
    for tx, w in zip(chain["receipts"], windows, strict=True):
        ref, event = tx["ref"], tx["event"]
        r = load(ref)
        require(w["record"] == ref and w["sequence"] == r["source_sequence"] < event["sequence"]
                and ledger == tx["before"], "Changed modifier cut")
        prior, invalid = logical_ledger(ledger), set(tx["invalid"])
        lineage = active_lineage(prior, invalid, load)
        paid = verify_record(r, lineage, prior, invalid, totals=original)
        active = state(lineage, prior, invalid, version=paid["version"])
        discovery = dict(r["discovery"], factors={"version": 2}, modifier=w["report"])
        new = expected_record(dict(r, discovery=discovery), active, prior, invalid)
        require(canonical(new) == canonical(w["report"]) and w["retained"] is (new.get("claim") == paid.get("claim")),
                "Changed re-evaluated modifier")
        calls = [x for c in new.get("candidates", ()) for x in c["calls"]]
        work = [dict(modifier=c["modifier"], cohort=x["cohort"])
                for c in new.get("candidates", ()) for x in c["calls"] if x["reason"] == "eligible"]
        require(len(calls) == w["count"] and canonical(work) == canonical(w["executed"])
                and len({(e["modifier"], e["cohort"]) for e in work}) == len(work), "Wrong shared opportunity")
        for k in ("elapsed_ns", "allocated"):
            require(type(w[k]) is int and w[k] >= 0, "Missing replay cost")
            sums[k] += w[k]
        sums["windows"] += 1
        sums["proofs"] += len(new.get("candidates", ()))
        sums["multiple"] += len(new.get("candidates", ())) > 1
        sums["same_selection"] += w["retained"]
        sums.update("row_"+c["reason"] for c in calls)
        following = tx["after"]
        ticket = (None if following == ledger else dict(version=1, source=ref, event=event["event_id"],
                  results=tx["results"], before=digest(ledger), after=digest(following)))
        check_transition(ledger, following, ticket, ref, event["event_id"], event["sequence"], invalid,
                         load, chain["groups"], r["game"])
        ledger = following
    return dict(replayed=sums, original=original)


if __name__ == "__main__":
    import sys
    print(json.dumps(compare(*(json.loads(Path(x).read_bytes()) for x in sys.argv[1:]))))
