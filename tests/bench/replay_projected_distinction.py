"""Independently replay the native projected distinction fixture."""
from copy import deepcopy
import json
from pathlib import Path
import sys

from scripts.v14_public_validation import checked_question_outcomes, semantic_digest
from tests.bench.v14_policy_evidence import checked_projected_distinction


def replay(run):
    raw = {row["event"]["event_id"]: (row["event"], row["response"]) for row in run["raw"]}
    prepared, results = {}, []
    events = list(raw.values())[-len(run["steps"]):]
    for (event, after), step in zip(events, run["steps"], strict=True):
        prior = raw[event["before_ref"]][1]
        decision, check, prediction = (step[k] for k in ("decision", "check", "prediction"))
        outcomes = checked_projected_distinction(decision, check, prediction, event, prior, after,
                                                  raw.__getitem__, prepared, required=True)
        answer = checked_question_outcomes(decision, check, event, prior, after, (), [], receipt=raw.__getitem__,
                                            prediction=prediction, projected_distinctions=outcomes)
        results.append((event["event_id"], answer[step["question"]][1]))
    return results


def replace_proof_digest(step):
    decision = step["decision"]
    note = decision["policy"]
    digest = note["preparation_sha256"] = semantic_digest(note["preparation"])
    contract, = [c for c in decision["question_contracts"] if c.get("projected_distinction")]
    proposals = [p for p in decision["task_arbitration"]["candidates"] if p["question"] == contract["question"]]
    mark = contract["projected_distinction"]
    mark["digest"] = digest
    identity = [contract["subject"], mark["question"], mark["phase"], digest, mark["node"]]
    contract["question"] = semantic_digest(["public_goal", identity])
    for p in proposals:
        p["projected_distinction"] = mark
        p["question"] = contract["question"]


def mutation_checks(run):
    def change_policy(edit):
        target = deepcopy(run)
        step = target["steps"][0]
        edit(step["decision"]["policy"]["preparation"])
        replace_proof_digest(step)
        return target

    branch = change_policy(lambda p: p["nodes"][0]["branches"].pop())
    witness = change_policy(lambda p: p["nodes"][0]["scopes"][0]["versions"].pop("rb1"))
    rank = change_policy(lambda p: p["nodes"][0].update(rank=2))
    wrong_read = deepcopy(run)
    wrong_read["steps"][0]["prediction"]["event_reads"].remove("rb2")
    forced_branch = deepcopy(run)
    raw_answer = forced_branch["steps"][0]["check"]["abstraction_feedback"]
    raw_answer["next_node"] += 1
    changed_target = deepcopy(run)
    changed_target["steps"][-1]["decision"]["policy"]["command"][0] = 4
    for variant, required_error in ((branch, "successor branch"), (witness, "public witness"), (rank, "decreasing rank"),
                                    (wrong_read, "event reads"), (forced_branch, "public successor"),
                                    (changed_target, "confirmed preparation")):
        try:
            replay(variant)
        except ValueError as error:
            if required_error not in str(error):
                raise
        else:
            raise AssertionError(f"Accepted mutation of {required_error}")
    return 6


def main(path):
    passed, refuted, *conditional = json.loads(Path(path).read_text())
    assert [reason for _, reason in replay(passed)] == ["experiment_preparation_confirmed"] * 3 + [
        "prepared_distinction_observed"]
    assert replay(refuted) == [("prepare-refuted", "experiment_preparation_refuted")]
    rejected = mutation_checks(passed)
    if conditional:
        foreign, reachable = conditional
        assert replay(foreign) == [("shared-prepare-1", "experiment_preparation_confirmed"),
                                   ("shared-refuted", "experiment_preparation_refuted")]
        assert replay(reachable) == [("shared-prepare-1", "experiment_preparation_confirmed"),
                                     ("shared-prepare-2", "experiment_preparation_confirmed")]
        nodes = foreign["steps"][0]["decision"]["policy"]["preparation"]["nodes"]
        foreign_node, = (n["id"] for n in nodes if n["belief"] == [5])
        for variant, step, edit in (
            (foreign, 1, lambda row: row.update(status="confirmed", next_node=foreign_node, next_states=[5])),
            (reachable, 0, lambda row: row.update(next_states=[2, 3])),
            (reachable, 1, lambda row: row.update(inputs=[3])),
        ):
            modified = deepcopy(variant)
            edit(modified["steps"][step]["check"]["abstraction_feedback"])
            try:
                replay(modified)
            except ValueError as error:
                if "public successor" not in str(error):
                    raise
            else:
                raise AssertionError("Accepted a changed concrete receipt transition")
            rejected += 1
    print(json.dumps(dict(cases=2 + len(conditional), confirmed_steps=3 + 3 * bool(conditional),
                          final_distinction=1, refuted_preparation=1 + bool(conditional), mutations_rejected=rejected)))


if __name__ == "__main__":
    main(sys.argv[1])
