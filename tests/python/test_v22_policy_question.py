"""A relation claim and a co-served question have separate evidence."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_unbound_policy


class PolicyQuestion(unittest.TestCase):
    def test_only_pending_when_no_individual_reading(self):
        action = {"id": 3}
        purpose = dict(kind="distinguish_relation")
        offer = dict(question="other", reason="execute_relation_policy", source="relation_policy",
                     action=action, subject=dict(definition="original", purpose=purpose))
        contract = dict(offer, before_ref="before", queries=[], model=None)
        decision = dict(relation_policy=dict(definition="original", purpose=purpose),
                        task_arbitration=dict(candidates=[dict(offer, ready=True)], served=["winner", "other"]))
        scope = dict(event="after", action=action, definition="original", claim="established")
        check = dict(relation_policy_feedback=dict(event="after", definition="original", claim_scope=scope))
        event = dict(action=action, completion="confirmed", before_ref="before", event_id="after")
        prediction = dict(predicted_values={"question-other": deepcopy(contract)})
        args = [contract, decision, check, event, prediction]
        self.assertEqual(checked_unbound_policy(*args), ("pending", "needs_observation"))
        for row, chain, field, value in [
            (0, [], "model", "other"), (0, [], "queries", ["bound"]),
            (1, ["task_arbitration"], "served", ["winner"]),
            (1, ["task_arbitration", "candidates", 0], "ready", False),
            (1, ["relation_policy"], "definition", "swapped"),
            (2, ["relation_policy_feedback", "claim_scope"], "action", {"id": 4}),
            (2, ["relation_policy_feedback"], "event", "before"),
            (3, [], "completion", "unconfirmed"),
            (4, ["predicted_values", "question-other"], "before_ref", "later")]:
            trial = deepcopy(args)
            target = trial[row]
            for key in chain:
                target = target[key]
            target[field] = value
            with self.assertRaises(ValueError):
                checked_unbound_policy(*trial)
