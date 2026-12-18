"""Audit native dispatch or recompute the prefix diagnostic from public records."""
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import sys

from tests.bench.v14_residual_process import digest, frames, read, rows, verify


def validate(public, capture, heldout=None):
    game = read(public / "arc-source.json")["game_id"]
    definitions = capture["generated"]
    verify(capture["scope"] == "offline_forward_reconstruction" and capture["game"] == game,
           "Not a diagnostic on the designated public case")

    @lru_cache(maxsize=None)
    def original(ref, case=public):
        event = read(case / "events" / (ref + ".json"))
        before, after = frames(case, event)
        verify(event["event_id"] == ref and before["guid"] == after["guid"]
               and not after.get("full_reset") and before["state"] == "NOT_FINISHED"
               and before["levels_completed"] == after["levels_completed"]
               and event["action"]["id"] in before["available_actions"]
               and event["action"]["id"] not in (0, 7), "Incomparable public source")
        return event, before, after

    def evaluate(ref, definition, case=public):
        event, before, after = original(ref, case)
        action = event["action"]
        level, kind, profile = definition["trigger"]
        verify(level == before["levels_completed"] and action["id"] == kind, "Command scope changed")
        start = before["frame"][-1]
        input_rows = rows(start, action, definition["syntax"], profile)
        x0, y0 = action.get("x", 0), action.get("y", 0)
        expected = [[x+x0, y+y0, flag, value] for x, y, flag, value in input_rows]
        phase = definition["phase"]
        response = after["frame"]
        verify(expected and 0 <= phase <= len(response), "Unbound or missing public reading")
        target = response[phase-1]
        verify(all(len(f) == len(start) and all(len(row) == len(start[0]) for row in f)
                   for f in response[:phase or len(response)]), "Unaligned public window")
        status = "established" if all(target[y][x] == v for x, y, _, v in expected) else "refuted"
        return digest(input_rows), digest(expected), status

    training = set()
    for key, definition in definitions.items():
        syntax = definition["syntax"]
        verify(syntax[0] != syntax[1] and len(syntax[2]) == 1 and syntax[2][0]["kind"] == "relative_image"
               and key == digest([definition["trigger"], definition["phase"], "support-expression", syntax]),
               "Unexpected program or changed expression identity")
        signature, _, status = evaluate(definition["source"], definition)
        verify(status == "established", "Program does not reconstruct its original public source")
        training.add((key, signature))

    def verify_checks(checks, case):
        seen, events, statuses, programs, rebound = set(), set(), Counter(), set(), set()
        bindings = set()
        for row in checks:
            ref, key = row["event"], row["key"]
            definition = definitions[key]
            source, start, _ = original(definition["source"])
            event, before, _ = original(ref, case)
            if case == public:
                verify(event["sequence"] > source["sequence"] and event["command_ref"] != source["command_ref"],
                       "Source used as its own test")
            else:
                verify(before["guid"] != start["guid"] and source["intervention_group"] != event["intervention_group"]
                       and before["game_id"] == start["game_id"], "No separate public session")
            verify((key, ref) not in seen and event["before_ref"] == row["prior"], "Invalid or repeated use")
            signature, claim, status = evaluate(ref, definition, case)
            verify((row["signature"], row["claim"], row["status"]) == (signature, claim, status),
                   "Reported prediction differs from independent public reconstruction")
            if signature != evaluate(definition["source"], definition)[0]:
                rebound.add((key, ref))
            seen.add((key, ref))
            programs.add(key)
            bindings.add((key, signature))
            events.add(ref)
            statuses[status] += 1
        verify(seen, "Missing later confirmations")
        unseen = len(bindings - training)
        if case == public:
            training.update(bindings)
        return dict(tested=len(programs), events=len(events), outcomes=statuses, changed_bindings=len(rebound),
                    distinct_unseen_bindings=unseen)

    report = dict(definitions=len(definitions), prefix=verify_checks(capture["checks"], public), scope=capture["scope"])
    if capture["heldout"]:
        verify(heldout is not None and heldout != public and game == read(heldout / "arc-source.json")["game_id"],
               "A separate source case is required")
        report["heldout"] = verify_checks(capture["heldout"], heldout)
    return report


def online(public):
    """Audit directly dispatched relative images and exclude joint aliases."""
    from scripts.v14_public_prefix import read_public_decision_and_prediction
    from scripts.v14_public_validation import support_condition_ports, transition_condition_scene
    from tests.bench.v14_numeric_process import checked_endpoint_windows, support_phase_aligned

    def projection(rule, frame, action):
        scene = transition_condition_scene(frame, action)
        ports = [(x, y, int(active), ink) for (x, y), active, ink in support_condition_ports(rule, frame, scene)]
        verify(ports and all(active and ink is not None for x, y, active, ink in ports),
               "Cannot bind the declared image of a public role")
        return ports

    events = {e["event_id"]:e for e in (read(path) for path in sorted((public / "events").glob("*.json")))}
    earlier, definitions, actions = set(), {}, []
    for ref, event in sorted(events.items(), key=lambda item: item[1]["sequence"]):
        name = event["command_ref"] + ".json"
        if event["action"]["id"] == 0:
            earlier.add(ref)
            continue
        decision, prediction = read_public_decision_and_prediction(public, name)
        trials = (decision.get("public_relation_task") or {}).get("transitions", [])
        relevant = [t for t in trials if (d := t.get("domain_definition") or {}).get("rule_type") == "SupportTransform"
                    and any(term["kind"] == "relative_image" for term in d["rule"]["selectors"])]
        if not relevant:
            earlier.add(ref)
            continue
        check = read(public / "checks" / name)
        prior, response = frames(public, event)
        answers = {r["query"]:r for r in checked_endpoint_windows(
            decision, check, prediction, event, prior, response, earlier, support_questions=True)}
        main = decision["task_arbitration"]["choice"]
        chosen = {q for c in decision["question_contracts"] if c["question"] == main["question"] for q in c["queries"]}
        adopted = {r["query_ref"] for r in decision["adopted_proofs"] if r["kind"] == "endpoint"}
        outcomes = []
        for trial in relevant:
            key, domain, claim = trial["key"], trial["domain_definition"], trial["expected"]
            source_before, seed = trial["reads"][:2]
            source = events[seed]
            verify(set(trial["reads"]) <= earlier & set(prediction["event_reads"]) and
                   source["before_ref"] == source_before and source["action"]["id"] == event["action"]["id"]
                   and domain["key"] == key and trial["domain_ref"] == digest(domain)
                   and trial["transfer"] is None and prediction["predicted_values"]["endpoint-" + key] == claim
                   and prediction["predicted_values"]["endpoint-domain-" + key]["domain_definition"] == domain,
                   "Source attribution or pre-action definition changed")
            rule, phase = domain["rule"], domain["phase"]
            if key not in definitions:
                original, result = frames(public, source)
                bound = projection(rule, original["frame"][-1], source["action"])
                stage = phase-1 if phase else len(result["frame"])-1
                verify(original["guid"] == result["guid"] == prior["guid"] and
                       original["levels_completed"] == result["levels_completed"] == prior["levels_completed"] and
                       source["action"]["id"] not in (0, 7) and not result.get("full_reset") and
                       support_phase_aligned(original["frame"][-1], result["frame"], stage) and
                       all(result["frame"][stage][y][x] == ink for x,y,_,ink in bound),
                       "Definition did not predict the cited training input")
                definitions[key] = dict(seed=seed, phase=phase, rule=rule)
            verify(definitions[key] == dict(seed=seed, phase=phase, rule=rule), "A program changed under a frozen identity")
            ports = projection(rule, prior["frame"][-1], event["action"])
            x0, y0 = event["action"].get("x", 0), event["action"].get("y", 0)
            signature = digest([(x-x0, y-y0, flag, value) for x, y, flag, value in ports])
            declared = {q["query_ref"] for q in trial["query_refs"] if q["window"] != "recovery"}
            verify(signature == trial["signature"] and digest(ports) == digest(claim["cells"]) and len(ports) == len(declared)
                   and all(answers[q]["key"] == key and answers[q]["version"] == trial["version"] for q in declared),
                   "Predecessor image differs from the frozen output ports")
            votes = Counter(answers[q]["outcome"] for q in declared)
            outcomes.append(dict(key=key, signature=trial["signature"], pixels=votes,
                                 main=bool(chosen & declared), adopted=bool(adopted & declared)))
        actions.append(dict(event=ref, command=event["command_ref"], primary=main["source"], outcomes=outcomes))
        earlier.add(ref)
    verify(actions, "No relative-image prediction was observed")
    return dict(scope="confirmed_native_dispatch", definitions=definitions, actions=actions)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        report = online(Path(sys.argv[1]))
    else:
        test_case = Path(sys.argv[3]) if len(sys.argv)>3 else None
        report = validate(Path(sys.argv[1]), read(Path(sys.argv[2])), test_case)
    print(json.dumps(report, sort_keys=True))
