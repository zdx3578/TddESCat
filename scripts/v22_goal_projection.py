"""Read the alternatives of an actually signed public successor question."""
import numpy as np

from scripts.v22_health import identity, require
from scripts.v22_operational import action, legal
from tests.bench.v14_policy_evidence import comparison_outcomes, observable_successor, successor_key


def _compatible_source(row, source, history):
    past = row["history"]
    return (row["before"] == source["frame"] and (not past or history[-len(past):] == past)
            and row["source_shape"] == source["shape"] and row["source_actions"] == source["actions"])


def _read_successors(note, feedback, prior, data, history):
    """Never use a surviving model if the actual predecessor was outside the bound scope."""
    rows = note["comparisons"]
    modern = note.get("observable_successor_version") == 1
    answer = observable_successor(data)
    if modern:
        actual = answer if data["state"] == "NOT_FINISHED" else None
        require(feedback["successor"] == actual and feedback["comparisons"] == rows,
                "borrowed successor or model")
        source = observable_successor(prior)
        inputs = rows if "policy_conflict_probe" in note else rows[:1]
        matched = all(_compatible_source(r, source, history) for r in inputs)
        # The original checker verifies the suffix version. Unknown version matches cannot create credit.
        if any(r["source_history_version"] is not None for r in inputs) and set(feedback["verdicts"]) == {"unknown"}:
            matched = False
        public = successor_key(actual) if matched and actual is not None else None
    else:
        public = answer["frame"]
    verdicts = ["unknown" if public is None or r["domain"] != "proven"
                else "compatible" if public in comparison_outcomes(r)
                else "counterexample" if r["complete"] else "unknown" for r in rows]
    return verdicts, [r["state"] for r in rows], identity(public)


def _settle(row, note, check, event, prior, data, history, continuous):
    if not continuous:
        return dict(row, status="boundary")
    found = check.get("abstraction_feedback")
    require(found and found["event"] == event["event_id"] and found["question"] == row["problem"]
            and found["command"] == row["command"] == note["command"]
            and found["after"] == observable_successor(data)["frame"], "missing or different projected consumer")
    if note["operation"] == "test_joint_interface":
        x, y = note["point"]
        frame = data["frame"][-1]
        value = frame[y][x] if 0 <= y < len(frame) and 0 <= x < len(frame[0]) else None
        models = note["competing_values"]
        observations = ["unknown" if value is None else "compatible" if x == value else "counterexample"
                        for x in models]
        key = identity(value)
    else:
        require(note["operation"] == "test_control_abstraction", "unknown projected experiment")
        observations, models, key = _read_successors(note, found, prior, data, history)
    require(len(models) >= 2 and found["verdicts"] == observations, "changed projected successor verdict")
    survivors = [m for m, v in zip(models, observations, strict=True) if v == "compatible"]
    status = ("unread" if "unknown" in observations else "all_refuted" if not survivors
              else "distinguished" if "counterexample" in observations else "same_answer")
    return dict(row, status=status, observed=key, models=models, results=observations, survivors=survivors)


def projected_trials(decision, event, check, prior, data, continuous, history, handled):
    """An unselected offer remains an opportunity, even when a different reader issues its command."""
    arb = decision["task_arbitration"]
    note = decision.get("policy") or {}
    issued = {c["question"]: c for c in decision["question_contracts"] if c.get("projected_distinction")}
    trials, seen = [], set()
    for p in arb["candidates"]:
        mark = p.get("projected_distinction")
        if not mark or not p["ready"]:
            continue
        key = p["question"]
        require(key not in seen, "repeated projected question")
        seen.add(key)
        if (mark["question"], mark["digest"]) in handled and key not in issued:
            continue
        terminal = mark["phase"] == "intervention"
        command = list(action(p["action"]))
        available = legal(command, np.asarray(prior["frame"][-1]), prior["available_actions"])
        row = dict(problem=mark["question"], definition=mark["digest"], origin=mark["origin"],
                   consumer=key, node=mark["node"], command=command, reachable=terminal and available,
                   executed=False)
        if key not in issued:
            status = ("menu_changed" if not available else "not_issued"
                      if event["action"] != p["action"] else "missing_reader")
            trials.append(dict(row, status=status))
            continue
        contract = issued[key]
        require(available and contract["projected_distinction"] == mark and key in arb["served"]
                and event["action"] == contract["action"] == p["action"]
                and event["before_ref"] == contract["before_ref"] and mark["question"] == note["question"]
                and mark["phase"] == note["phase"], "swapped projected command or scope")
        if terminal:
            row["executed"] = True
            trials.append(_settle(row, note, check, event, prior, data, history, continuous))
        else:
            feedback = check["abstraction_feedback"]
            require(mark["phase"] == "preparation" and feedback["event"] == event["event_id"]
                    and feedback["node"] == mark["node"] and feedback["preparation_sha256"] == mark["digest"],
                    "swapped preparation")
            status = ("boundary" if not continuous else "preparing" if feedback["next_node"] is not None
                      else "preparation_"+feedback["status"])
            trials.append(dict(row, status=status, next_node=feedback["next_node"]))
    require(issued.keys() <= seen, "issued projected goal without an offer")
    return trials
