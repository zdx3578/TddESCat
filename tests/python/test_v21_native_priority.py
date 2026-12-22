"""Reject interventions with mixed readers, changed qualifications or a later unrelated split."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_metered_motion import MASK, PRIORITY_MASK
from tests.bench.v21_native_priority import ROLES, Trial, compare, contract, question_domains


def synthetic(role):
    masked = role == "masked"
    target = dict(verified=True, definition="d", proof="p", training=[1, 2], measurement=3)
    first = dict(reader="q", target="t", scope="s", payment=dict(request="r", resolution="p"),
                 primary=True, first=True, withheld=False, status="fresh", issued=[])
    methods = [dict(method=m, prior="new", prior_groups=0, eligible=True, outcome="supported", prediction="image")
               for m in ("same_site", "displacement")]
    forecasts = dict(control="f", sample=dict(input=10, actual="image", observed=9,
                                              preferred="same_site", rows=methods))
    use = dict(status="dispatched", independent=True, supported=True, previous=3, return_step=4,
               forecasts=forecasts, measurement=10, proof="root",
               fact=dict(id="f", event="e5", sequence=5, scope="s", reader="q"))
    paid = dict(seq=5, step=3, command=(1, -1, -1), winner="unchanged", prefix="before", group=5,
                confirmation=5, segment=1, event="e5", visible="v", encounter=use, priority=first,
                ballot=dict(service=5, domain="one"))
    extra = dict(seq=6, step=4, command=(2, -1, -1), winner="inverse", prefix="after", group=6,
                 confirmation=6, segment=1, event="e6", visible="x", encounter=None)
    read = dict(first, status="supported", first=masked, withheld=masked, primary=masked,
                issued=[dict(id="f", event="e5", sequence=5, retained=True)],
                comparison=dict(changed_command=True, changed_reader=True))
    regular = dict(eligible=["ordinary"], branches=[], choice="ordinary")
    alternate = dict(eligible=["ordinary", "motion"], branches=["motion"], choice="motion")
    ballot = dict(service=7, domain="two", actual=alternate if masked else regular,
                  alternative=regular if masked else alternate)
    repeat = dict(use, status="dispatched" if masked else "other_command", proof="new",
                  fact=dict(use["fact"], id="next", event="e7", sequence=7))
    repeat["forecasts"] = dict(control="next", sample=dict(forecasts["sample"], rows=[
        dict(r, prior="supported", prior_groups=1) for r in methods]))
    coords = [3, 4] if masked else [6, 7]
    action = 1 if masked else 3
    effect = dict(event="e7", command=(action,), input="frame", role="mover", origin=[4, 4], destination=[3, 4],
                  readable=True, exact=masked, value=8, cost=1, landing=coords, debit=1, phases=[dict(pixels=action)])
    final = dict(seq=7, step=5, segment=1, event="e7", command=(action, -1, -1), prefix="same", group=7,
                 winner=action, confirmation=7, visible=action, ballot=ballot, priority=read,
                 encounter=repeat, motion_observation=effect)
    return dict(chain=role, contract="one", build="build", game="session", budget=5, target=target,
                events=[paid, extra, final])


class PaidPriorityTrial(unittest.TestCase):
    def test_explicit_intervention(self):
        def policy(role, **extra):
            cut = {PRIORITY_MASK: 5} if role == "masked" else {}
            build = dict(case_sha256=role, diagnostic_overrides=cut)
            session = dict(frozen=False, motion_priority_version=1, motion_application_version=1,
                           response_operator_version=49, source_route_version=1, **cut)
            config = dict(environment=dict(base_url="http://127.0.0.1:7133"),
                          execution=dict(max_ordinary_actions=7, **cut, **extra))
            return contract(build, session, config, role, 5)
        self.assertEqual(policy("recorded"), policy("masked"))
        self.assertEqual(policy("recorded"), policy("restored"))
        for role in ROLES:
            with self.assertRaises(ValueError):
                policy(role, **{MASK: 3})
        with self.assertRaises(ValueError):
            Trial(5).policy(dict(motion_priority=dict(version=1)), {}, {}, "recorded", 5)

    def test_replaced_member_scope_does_not_inherit_a_paid_prediction(self):
        runs = {k: synthetic(k) for k in ROLES}
        for role, run in runs.items():
            payment = run["events"][0]["encounter"]["forecasts"]
            payment["sample"]["rows"][1]["member"] = dict(changes=[[4, 6]])
            payment["scopes"] = [role+"-site", role+"-member"]
        later = runs["masked"]["events"][-1]["encounter"]["forecasts"]
        later["scopes"] = ["masked-site", "masked-debit"]
        with self.assertRaisesRegex(ValueError, "another scope"):
            compare(runs, 5)
        later["sample"]["rows"][1].update(prior="new", prior_groups=0)
        result = compare(runs, 5)
        self.assertTrue(result["method_update"]["reads"][1]["replaced_scope"])
        later["scopes"][1] = "masked-member"
        with self.assertRaisesRegex(ValueError, "Mixed member"):
            compare(runs, 5)

    def test_split_and_restore(self):
        runs = {k: synthetic(k) for k in ROLES}
        result = compare(runs, 5)
        self.assertEqual(result["status"], "confirmed_service_priority_effect")
        self.assertEqual(result["intervention"]["status"], "different_landing")
        self.assertEqual(result["qualifications"], [1, 2, 1])
        self.assertFalse(result["method_update"]["different_method"])
        self.assertTrue(result["method_update"]["reads"][0]["selected"])
        drift = deepcopy(runs)
        drift["masked"]["events"][-1]["encounter"]["forecasts"]["sample"]["rows"][0]["prior_groups"] = 2
        with self.assertRaisesRegex(ValueError, "earlier forecast"):
            compare(drift, 5)
        self.assertEqual(result["matched_through"], 6)
        self.assertEqual(result["first_split"]["sequence"], result["first_activation"])
        for i, key, changes, expected in (
                (0, "encounter", dict(independent=False), "no_confirmed_application"),
                (0, "encounter", dict(return_step=3), "different_original_service"),
                (0, "priority", dict(status="supported"), "no_confirmed_application"),
                (0, "ballot", dict(domain="other"), "different_prior_ranking"),
                (2, "ballot", dict(domain="other"), "ranking_not_reproduced"),
                (2, "ballot", dict(alternative=None), "ranking_not_reproduced"),
                (2, "priority", dict(payment={}), "unmatched_service"),
                (2, "priority", dict(withheld=False), "split_without_same_step_priority"),
                (2, "priority", dict(issued=[]), "unmatched_service"),
                (2, "priority", dict(primary=False), "no_direct_priority_effect"),
                (2, "encounter", dict(proof="wrong"), "different_fresh_proof")):
            changed = deepcopy(runs)
            changed["masked"]["events"][i][key].update(changes)
            self.assertEqual(compare(changed, 5)["status"], expected)
        changed = deepcopy(runs)
        changed["masked"]["events"][1]["visible"] = "other"
        self.assertEqual(compare(changed, 5)["status"], "different_receipts")
        changed = deepcopy(runs)
        changed["restored"]["chain"] = "recorded"
        with self.assertRaises(ValueError):
            compare(changed, 5)
        changed = deepcopy(runs)
        changed["masked"]["events"][-1]["encounter"]["fact"]["id"] = "f"
        with self.assertRaises(ValueError):
            compare(changed, 5)

    @unittest.skipUnless(os.getenv("TDDE_PRIORITY_RESTORE"), "independent native repeat")
    def test_question_partition_matches_with_distinct_originals(self):
        source = json.loads(Path(os.environ["TDDE_MOTION_ROUND"]).read_bytes())
        other = json.loads(Path(os.environ["TDDE_PRIORITY_RESTORE"]).read_bytes())
        self.assertGreater(len(source), 1)
        for x, y in zip(source, other, strict=True):
            self.assertNotEqual(x["event"]["event_id"], y["event"]["event_id"])
            original = question_domains(x["arb"])
            self.assertEqual(original, question_domains(y["arb"]))
            y["arb"]["candidates"][-1]["separation"] += 1
            self.assertNotEqual(original, question_domains(y["arb"]))
