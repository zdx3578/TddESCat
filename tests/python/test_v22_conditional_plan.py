"""Admission uses original signatures and candidates, never a post-action achievement."""
import copy
import unittest

from tests.bench.v22_conditional_plan import changed, interventions
from tests.bench.v22_public_control_prior import archived


def originals():
    commands = [[6, i, 8] for i in range(4)]
    actual, fallback, experiment, new = commands
    vote = dict(original=actual, without=fallback, proposed=experiment, choice=experiment,
                old_vote="ballot", deletion="contrast")
    origin = dict(scope="baseline", kind="experiment", command=experiment)
    old = dict(step=7, segment=1, before="before", event="payment", prefix="prefix", decision="decision",
               selected=actual, original="signed", alternate=dict(offer=origin,
               purpose=dict(selection="experiment", replacement="baseline")), vote=vote, changes=[])
    plan = dict(caller=actual, unknown=[new], possible=[], holds=[[0, 0, 5]])
    offer = dict(kind="prepare", command=new, scope="new", plan=plan)
    purpose = dict(previous_kind="experiment", previous="baseline", selection="conditional", admitted=0,
                   missing_terminal=1, control=False, completion=dict(supports=["verified"]))
    adjusted = dict(old, vote=dict(vote, proposed=new, choice=actual),
                    alternate=dict(offer=offer, purpose=purpose),
                    changes=[dict(exclude=["source"], vote=dict(vote, choice=fallback))])
    return old, adjusted


class ConditionalPlan(unittest.TestCase):
    def test_keep_the_prefix_when_the_new_offer_loses_the_vote(self):
        old, new = originals()
        self.assertTrue(changed(old, new))
        self.assertFalse(changed(old, copy.deepcopy(old)))
        result = interventions(old, new, [6, 0, 8])
        self.assertEqual(result["original"], result["candidate"])
        self.assertNotEqual(result["candidate"], result["proposed"])
        self.assertEqual(result["baseline"], result["baseline_offer"])
        self.assertEqual(result["removed"], result["denied-0"])
        self.assertEqual(len(set(map(tuple, result.values()))), 4)

    def test_mismatched_opportunity_or_declared_authority_is_rejected(self):
        old, new = originals()
        for key in ("prefix", "before", "event", "decision", "original"):
            with self.assertRaises(ValueError):
                changed(old, dict(new, **{key: "different"}))
        invalid = copy.deepcopy(new)
        invalid["vote"]["old_vote"] = "other"
        with self.assertRaises(ValueError):
            changed(old, invalid)
        invalid = copy.deepcopy(new)
        invalid["alternate"]["purpose"]["control"] = True
        with self.assertRaises(ValueError):
            changed(old, invalid)

    def test_cannot_import_old_diagnostic_wires_as_actual_permissions(self):
        draft = dict(rule="all_changed_or_repurposed_common_callers_if_legal", credit=True,
                     command_control=False, authority="isolated_measurement", cases=[])
        with self.assertRaises(ValueError):
            list(archived(None, draft, dict(results=[]), {}))


if __name__ == "__main__":
    unittest.main()
