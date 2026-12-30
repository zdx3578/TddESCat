"""An existing whole caller is the only permitted source of rebinding."""
from copy import deepcopy
from hashlib import sha256
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest
from scripts.v22_rebind_trials import candidates, frontier, validate_binding, settlement


def example(last=3):
    prior = np.array([0, 1, 1], dtype=np.uint8)
    events = []
    cmd = [2, -1, -1]
    for i, (m, v) in enumerate(((1, 4), (0, 1), (2, 4), (last, 1))):
        frame = np.array([m, v, v], dtype=np.uint8)
        events.append(original(dict(before_ref=f"a{i}", event_id=f"a{i+1}"), cmd, prior, [frame]))
        prior = frame
    prefix = Prefix(events, prior.reshape(1, -1), cmd)
    sites = [2, 3]
    prior = int(prior[-1])
    observations = [s.edits[2] for s in events]
    (status, path, active, _, conflict), made, removed = prefix.rebound_query(observations, sites)
    old = dict(sites=sites, prior=prior, id=digest([sites, 0, prior, None]), path=path, projection=None,
               value=None, status="inapplicable" if status == "known" else status, conflict=conflict,
               causes=[r["id"] for r in made], support=[i+1 for i in active])
    assert not removed
    issue = dict(before="a4", reads=[f"a{i}" for i in range(5)], command=cmd, anchor="a0", extent=[1, 3],
                 image=sha256(prefix.current.tobytes()).hexdigest(), rows=[old])
    issue["seal"] = digest(issue)
    return prefix, issue


class Rebinding(TestCase):
    def test_all_occurrences_bind_the_whole_original_group(self):
        for final, expected in ((3, "unseen"), (1, "inapplicable")):
            prefix, plan = example(final)
            self.assertEqual(plan["rows"][0]["status"], expected)
            claim = candidates(prefix, plan)
            self.assertEqual(claim, validate_binding(prefix, plan, claim))
            row, = claim["rows"]
            self.assertEqual((row["mode"], row["support"], row["value"], row["sites"]),
                             ("strict", [1, 3], 4, [2, 3]))
            for lost in ("a1", row["caller"], row["program"], claim["id"]):
                self.assertRaises(ValueError, validate_binding, prefix, plan, claim, [lost])
            for k, v in (("sites", [1, 2]), ("support", [3]), ("value", 1), ("mode", "diagnostic")):
                forged = deepcopy(claim)
                forged["rows"][0][k] = v
                forged["id"] = "generated-read/rebind/"+digest({k: v for k, v in forged.items() if k != "id"})
                self.assertRaises(ValueError, validate_binding, prefix, plan, forged)
            paid = settlement(claim, np.array([3, 4, 1]), "a5")
            self.assertEqual(paid["uses"][0]["status"], "refuted")
            self.assertEqual(settlement(claim, None, "a5")["uses"][0]["status"], "unknown")
            self.assertRaises(ValueError, settlement, claim, np.array([3, 4, 4]), "a4")

    def test_keeps_every_incomparable_branch(self):
        def solve(masks, labels):
            return frontier(masks, labels, list(range(1, len(labels)+1)), 1)
        masks = [[1], [1], [2], [2], []]
        q = solve(masks, [3, 3, 3, 3, 4])
        self.assertEqual((q["mode"], q["keys"], q["support"]), ("diagnostic", [[1], [2]], [1, 2, 3, 4]))
        self.assertEqual(solve(masks, [3, 3, 4, 4, 4])["mode"], "conflict")
        self.assertEqual(solve(masks, [1, 1, 1, 1, 4])["mode"], "unchanged")
        self.assertEqual(solve([[1], [1], [2], []], [3, 3, 3, 4])["mode"], "insufficient")
        self.assertEqual(solve(masks, [3]*5)["mode"], "strict")

    def test_old_projection_and_singletons_leave_no_authority(self):
        prefix, plan = example()
        plan["rows"][0]["projection"] = {"value": 2}
        plan["seal"] = digest({k: v for k, v in plan.items() if k != "seal"})
        self.assertFalse(candidates(prefix, plan)["rows"])
        plan["rows"][0]["projection"] = None
        plan["rows"][0]["sites"] = [2]
        plan["seal"] = digest({k: v for k, v in plan.items() if k != "seal"})
        self.assertRaises(ValueError, candidates, prefix, plan)
