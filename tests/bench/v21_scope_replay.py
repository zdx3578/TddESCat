"""Compare public turn order on an unchanged paid prefix. No alternate outcomes are inferred."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import read_public_decision_and_prediction
from scripts.v18_public_pair import visible_output
from scripts.v21_scope_rotation import rotation_version
from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking, public_action_key


def prefix(public):
    previous = None
    for path in sorted((public / "events").glob("*.json")):
        event = json.loads(path.read_bytes())
        response = public_response(public, event)
        if previous is not None:
            check_command_binding(public, event, response["game_id"], previous=previous)
        yield event, response
        previous = event, response


def replay(public, event):
    decision, _ = read_public_decision_and_prediction(public, event["command_ref"] + ".json")
    arb = decision["task_arbitration"]
    offers = [p for p in arb["candidates"] if p["ready"]]
    ranking = set(arb["ranking_ready"])
    if not ranking or arb["service_vote_version"] != 1:
        raise ValueError("Need original compatible service choices")

    def choose(record, check):
        selected, _, _ = frozen_offer_ranking(offers, ranking, record["service_index"],
                                               priority=frozen_history_priority(record), compatible=True,
                                               arbitration=record, check_report=check)
        return selected

    posted = choose(arb, True)
    if posted != arb["choice"] or posted["action"] != event["action"]:
        raise ValueError("Original issued decision changed")
    picks = {rotation_version(arb): posted}
    other = 1 - rotation_version(arb)
    picks[other] = choose(dict(arb, scope_rotation_version=other), False)
    return dict(event=event["event_id"], index=arb["service_index"], posted=rotation_version(arb),
                picks=[dict(action=x["action"], reason=x["reason"], question=x["question"]) for x in
                       (picks[0], picks[1])], offers=offers)


def compare(left, right):
    stats = Counter()
    first = {}
    for (a, reply), (b, response) in zip(prefix(left), prefix(right)):
        if a["sequence"] != b["sequence"]:
            raise ValueError("Lost event alignment")
        if a["action"] != b["action"]:
            if not stats["shared"]:
                raise ValueError("Missing shared observation")
            first["sequence"] = a["sequence"]
            rows = [replay(p, e) for p, e in ((left, a), (right, b))]
            x, y = (row.pop("offers") for row in rows)
            first["records"] = rows
            first["activated"] = [len(x), len(y)]
            first["equal_index"] = rows[0]["index"] == rows[1]["index"]

            def fingerprint(p):
                return public_action_key(p["action"]), p["source"], p["reason"], p["unit"]

            first["same_menu"] = Counter(map(fingerprint, x)) == Counter(map(fingerprint, y))
            scopes = Counter((p["reason"], p["comparison_scope"]) for p in x)
            scopes.subtract((p["reason"], p["comparison_scope"]) for p in y)
            first["changed_scopes"] = dict(sum_changes(scopes))
            first["same_command"] = [rows[0]["picks"][i]["action"] == rows[1]["picks"][i]["action"]
                                     for i in (0, 1)]
            break
        if visible_output(reply) != visible_output(response):
            stats["divergent_response"] += 1
            break
        stats["shared"] += 1
    return dict(observations=stats, first=first)


def sum_changes(scopes):
    result = Counter()
    for (reason, _), difference in scopes.items():
        if difference > 0:
            result[reason] += difference
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.left, args.right)))
