"""Recheck original public inputs, then grade native removal probes by original slot."""
from collections import Counter
import json
from pathlib import Path
import sys

from scripts.v14_public_prefix import expand_effect_verdicts, effect_declaration_rows, live_cognitive_progress
from scripts.v14_public_prefix import ordered_event_paths
from scripts.v19_query_cost import verified_bytes
from scripts.v22_origin_routes import OriginRouteReview


def receipts(public, counts):
    progress = live_cognitive_progress(public, verify_receipts=True)
    review = OriginRouteReview(public)
    if not progress or not progress["committed_counts_match"] or (review.version, review.routes) != (1, 1):
        raise ValueError("Expected a sealed source ledger without price probes")
    actions = iter(progress["confirmed_actions"])
    for path in ordered_event_paths(public):
        delivery = json.loads(path.read_bytes())
        if not delivery["action"]["id"]:
            review.check(delivery, None, None)
            continue
        action = next(actions)
        event, evidence = action["event"], action["evidence"]
        command = action["command"] + ".json"
        decision = json.loads(verified_bytes(public, Path("decisions")/command, evidence["decision_sha256"]))
        check = json.loads(verified_bytes(public, Path("checks")/command, evidence["check_sha256"]))
        if (action["source"] != "committed_verdict" or event != delivery["event_id"] or
                decision["command_id"] != action["command"] or decision["before_ref"] != action["before"] or
                decision["action"] != evidence["action"]):
            raise ValueError("Source consumer belongs to another event")
        inputs = effect_declaration_rows(public, decision, verdict_only=True)
        check = expand_effect_verdicts(check, inputs, evidence["decision_sha256"])
        reading = review.check(delivery, decision, check)
        r = check["source_independence"]
        # Counts do not encode eligibility interleaving. Reproduce a witness only
        # if declarations already span all the original slots in the same order.
        if list(dict.fromkeys(i for i, _ in r["runs"])) != list(range(1, len(r["proofs"])+1)):
            raise ValueError("Eligibility-only or reordered source witnesses")
        yield dict(game=public.parent.name, ordinal=len(review.steps), evidence=evidence["check_sha256"],
                   event=event, group=review.groups[event], proofs=r["proofs"], runs=r["runs"], uses=r["eligibility"]), reading
    counts.update(review.finish(len(progress["confirmed_actions"]))["counts"])


def collect(output, archives):
    counts = Counter()
    seen = set()
    with output.open("x") as stream, output.with_suffix(".readings.jsonl").open("x") as details:
        for public in archives:
            for row, reading in receipts(public, counts):
                key = row["game"], row["event"]
                if key in seen:
                    raise ValueError("Duplicate paid receipt")
                seen.add(key)
                print(json.dumps(row, sort_keys=True, separators=(",", ":")), file=stream)
                print(json.dumps(dict(game=row["game"], evidence=row["evidence"], **reading),
                                 sort_keys=True, separators=(",", ":")), file=details)
                counts.update(actions=1, occupied=int(bool(row["proofs"])))
    print(dict(counts))


def verify_withdrawals(frozen, probes):
    """In v1 each noninitial slot reuses at least the same event's frozen group."""
    results = Counter()
    for original, paid in zip(frozen, probes, strict=True):
        if any(original[k] != paid[k] for k in ("game", "ordinal", "event", "evidence")):
            raise ValueError("Different source proof consumer")
        event = original["event"]
        for slot, (proof, observed) in enumerate(zip(original["proofs"], paid["uses"], strict=True), 1):
            # The first delivery survives withdrawal of the reuse method. Its
            # original eligibility decision must be rechecked, even if false.
            blocked = slot > 1
            expected = dict(slot=slot, key=blocked, identity=blocked, eligibility=blocked,
                            outside=None if blocked else proof["status"] == "separate")
            if observed != expected or any(type(observed[k]) is not type(v) for k, v in expected.items()):
                raise ValueError(f"{event} stale delivery or leaked withdrawal at slot {slot}")
            results.update(blocked=3*int(blocked), retained=3*int(not blocked))
        if paid["base"] is not (True if original["proofs"] else None):
            raise ValueError(f"{event} initial producer withdrawal mismatch")
        results.update(actions=1, blocked=int(bool(original["proofs"])))
    return dict(results)


if __name__ == "__main__":
    if sys.argv[1] == "--verify":
        with open(sys.argv[2]) as a, open(sys.argv[3]) as b:
            print(verify_withdrawals(map(json.loads, a), map(json.loads, b)))
    else:
        collect(Path(sys.argv[1]), list(map(Path, sys.argv[2:])))
