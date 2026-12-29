"""The same action labels do not prove that a current consumer was served before."""
from copy import deepcopy
from unittest import TestCase

from tests.bench.v22_reversible_opportunities import pair_key, repeated, valuation


class Repeated(TestCase):
    def setUp(self):
        self.arm = [6, 1, 0]
        self.caller = [1, -1, -1]
        self.history = [dict(action=a, event=f"e{k}", response=dict(frame=[[f]], levels_completed=0,
                        full_reset=False, state="NOT_FINISHED")) for k, (a, f) in enumerate([
                            ([0, -1, -1], [3, 3, 8]), (self.arm, [4, 4, 8]), (self.caller, [3, 3, 8])])]
        self.effect = dict(id="role", members=[[0, 0], [1, 0]], value=3)
        self.plan = dict(wanted=[[0, 0, 4], [1, 0, 4]], holds=[[2, 0, 8]], caller=self.caller, sources=["e1", "e2"])
        self.offer = dict(kind="prepare", scope="new", command=self.arm, effect=self.effect, plan=self.plan)
        self.live = dict(offer=self.offer, reads=["e0", "e1", "e2"])
        self.ledger = {"e1": dict(status="ready", offer=self.offer), "e2": dict(status="executed", opened="e1")}

    def test_prior_physical_return_is_weaker_than_a_previous_signed_use(self):
        evidence = repeated(self.history, self.live, self.ledger)
        self.assertEqual((len(evidence["physical"]), len(evidence["paid"]), len(evidence["same"])), (1, 1, 1))
        other = deepcopy(self.ledger)
        other["e1"]["offer"]["effect"].update(id="other", members=[[0, 0]])
        other["e1"]["offer"]["scope"] = "first"
        indirect = repeated(self.history, self.live, other)
        self.assertEqual((len(indirect["paid"]), len(indirect["same"])), (1, 0))
        for status in ("violated", "expired", "boundary"):
            old = deepcopy(self.ledger)
            old["e1"]["status"] = status
            evidence = repeated(self.history, self.live, old)
            self.assertEqual((len(evidence["physical"]), len(evidence["paid"])), (1, 0))

    def test_another_consumer_cannot_close_this_pair(self):
        other = deepcopy(self.ledger)
        other["e2"]["opened"] = "unrelated"
        with self.assertRaisesRegex(ValueError, "crossed continuation"):
            repeated(self.history, self.live, other)
        other = deepcopy(self.ledger)
        other["e1"]["offer"]["plan"]["caller"] = [5, -1, -1]
        with self.assertRaisesRegex(ValueError, "paid commands"):
            repeated(self.history, self.live, other)

    def test_changed_coordinate_transient_or_support_reopens_the_measurement(self):
        for proposal in (dict(self.offer, command=[6, 0, 1]), dict(self.offer, plan=dict(self.plan, sources=["e1"]))):
            old = repeated(self.history, dict(self.live, offer=proposal), self.ledger)
            self.assertEqual(old["physical"], [])
        first = deepcopy(self.history)
        first[1]["response"]["frame"].insert(0, [[4, 4, 0]])
        self.assertEqual(repeated(first, self.live, self.ledger)["physical"], [])

    def test_same_physical_pair_is_counted_once_independently_of_the_vote_orientation(self):
        row = dict(game="g", prefix="p", selected=self.arm, alternative=self.caller, caller=self.caller)
        self.assertEqual(pair_key(row), pair_key(dict(row, selected=self.caller, alternative=self.arm)))
        for fields in (dict(game="h"), dict(prefix="later"), dict(caller=[6, 0, 1])):
            self.assertNotEqual(pair_key(row), pair_key(dict(row, **fields)))

    def test_same_final_hits_do_not_pay_for_missed_preparation_or_late_repair(self):
        uses = dict(goals=self.plan["wanted"], holds=self.plan["holds"], output=[[0, 0, 3], [1, 0, 3]])
        scope = dict(endpoint=[[2, 0, 8]], throughout=self.plan["holds"])
        before = [[3, 3, 8]]
        after = [[[3, 3, 8]]]
        clean = valuation(scope, uses, before, [[[4, 4, 8]]], after)
        self.assertEqual(clean["achieved"], 2)
        self.assertEqual(clean["net"], 0)
        self.assertTrue(clean["compatible"])
        missed = valuation(scope, uses, before, [[[3, 3, 8]]], after)
        self.assertEqual(missed["achieved"], 2)
        self.assertFalse(missed["compatible"])
        late = valuation(scope, uses, before, [[[4, 4, 0]]], after)
        self.assertEqual(late["recovered"], 1)
        self.assertFalse(late["compatible"])

    def test_complete_commands_and_scheduled_evidence_bind_the_receipt(self):
        import json
        from hashlib import sha256
        from tests.bench.v22_reversible_opportunities import authenticate
        command = dict(id=6, x=1, y=0)
        response = json.dumps(dict(game_id="g", action_input=dict(id=6, data=dict(x=1, y=0))))
        decision = json.dumps(dict(before_ref="e0", command_id="c", action=command))
        parent = dict(sequence=1, response_blob="p", event_id="e0")
        dispatch = dict(before_response="p", decision_sha256=sha256(decision.encode()).hexdigest())
        event = dict(sequence=2, action=command, dispatch=dispatch, before_ref="e0", event_id="e1", command_ref="c",
                     completion="confirmed", response_blob=sha256(response.encode()).hexdigest())
        row = dict(step=1, game="g", response=response, event=event, decision=decision,
                   check=dict(action=command, event_ref="e1"))
        self.assertEqual(authenticate(row, parent)[0], (6, 1, 0))
        for changed in (dict(response=response+" "), dict(decision=decision+" "), dict(game="h"),
                        dict(event=dict(event, action=dict(command, x=0, y=1))), dict(event=dict(event, before_ref="e2")),
                        dict(check=dict(row["check"], event_ref="e2"))):
            with self.assertRaises(ValueError):
                authenticate(dict(row, **changed), parent)
