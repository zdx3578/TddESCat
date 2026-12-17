"""Reconcile an archived review with the independent action-domain checker."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from scripts.v14_public_prefix import read_public_file
from scripts.v19_action_coverage import isolated_evidence
from tddesc_tools.obligation_learning import observe, obligation_conflict, propose


def study(public, output, learn=False):
    state = json.loads(read_public_file(public, "supervision.json")[0])
    ledger = read_public_file(public.parent/"grade", state["introspection_log"])[0]
    verdicts = {}
    for line in ledger.splitlines():
        row = json.loads(line)
        if row["kind"] != "checked" or row["superseded"] or not row["obligation"].startswith("settlement/"):
            continue
        result = row["result"]
        if result["status"] != "verified":
            raise ValueError("Prior review did not report a normal settlement")
        key = row["obligation"].split("/", 1)[1]
        if verdicts.setdefault(key, result) != result:
            raise ValueError("Prior review changed")
    if not verdicts:
        raise ValueError("No settled evidence")
    counts = Counter()
    witnesses = []
    for event, held in verdicts.items():
        name = event.rsplit("-",1)[-1]+".json"
        check_raw = read_public_file(public, Path("checks")/name)[0]
        decision_raw = read_public_file(public, Path("decisions")/name)[0]
        receipt = json.loads(read_public_file(public, "events/"+event+".json")[0])
        sha = sha256(check_raw).hexdigest()
        check, decision = json.loads(check_raw), json.loads(decision_raw)
        if (sha != held["check"] or check["event_ref"] != event or receipt["event_id"] != event
                or receipt["dispatch"]["decision_sha256"] != sha256(decision_raw).hexdigest()):
            raise ValueError("Observation differs from sealed verdict")
        isolated = receipt["action"]["id"] == 7
        missed = isolated and isolated_evidence(decision, check, event)["status"] == "violated"
        if learn:
            witnesses.append(dict(event=event, sha256=sha, facts=sorted(observe(decision,check)), missed=missed))
        else:
            start = perf_counter_ns()
            conflict = obligation_conflict(decision,check)
            counts["guard_ns"] += perf_counter_ns()-start
            if bool(conflict) != missed:
                raise ValueError("New guard disagrees with independent obligation")
            counts["learned_hits"] += int(bool(conflict and conflict["matched"]))
        counts["missed"] += int(missed)
        counts["verified_normal"] += int(not missed)
        counts["isolated"] += int(isolated)
    if learn:
        program = propose((r["sha256"],r["facts"],r["missed"]) for r in witnesses)
        value = witnesses
        print(program)
    else:
        train = json.loads((Path(__file__).resolve().parents[1]/"python/src/tddesc_tools/inspection_witnesses.json").read_text())
        train_ids = {r["event"] for r in train}
        value = dict(counts, shared_training_events=len(train_ids & verdicts.keys()),
                     ledger=sha256(ledger).hexdigest(), events=list(verdicts))
    with output.open("x") as stream:
        json.dump(value,stream,indent=2)
        stream.write("\n")
    return counts


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("public",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--learn",action="store_true")
    a=p.parse_args()
    print(study(a.public,a.output,a.learn))
