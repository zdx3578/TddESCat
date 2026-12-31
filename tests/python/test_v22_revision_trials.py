from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

import numpy as np

from scripts import v22_revision_trials as r
from scripts import v22_search_experiments as search
from scripts.v21_source_routes import check_source_routes, supplier
from tests.bench.v14_program_process import Fairness
from scripts.v22_generated_reads import original
from scripts.v22_operational import digest

UP = (1, -1, -1)
DOWN = (2, -1, -1)
GROUPS = {"e1": "g1", "e2": "g2"}


def frame(offset, bottom=False):
    screen = np.zeros((16, 16), np.uint8)
    screen[offset:offset+4, 6:10] = 2
    screen[offset+3*int(bottom), 6:10] = 1
    return screen


HISTORY = [frame(8), frame(4), frame(8, True)]


def setup():
    samples = [original(dict(event_id=f"e{i+1}", before_ref=f"e{i}"), list(c), HISTORY[i].ravel(),
                        [HISTORY[i+1].ravel()]) for i, c in enumerate((UP, DOWN))]
    plan = dict(anchor="e0", before="e2", reads=["e0", "e1", "e2"], mode="full", protection=dict(remaining=8))
    return plan, samples


def propose(*, mode="full", remaining=8, offer=None, groups=GROUPS, invalid=()):
    plan, samples = setup()
    plan.update(mode=mode, protection=dict(remaining=remaining))
    return r.propose(r.motion.MotionReview(), {}, plan, samples, HISTORY[-1], [UP, DOWN],
                     dict(offer=offer, rebind=None), groups, invalid)


def prediction(writes):
    models = []
    for name, event in (("a", "e1"), ("b", "e2")):
        call = dict(command=UP, composition=dict(status="defined", sources=[event], forecast=writes,
                                                ref=name+"/implementation"))
        models.append(dict(id=name, predictions=[call]))
    c = r.motion.commitment(dict(version=2, control=False, models=models), UP)
    return r.bind({}, setup()[0], GROUPS, HISTORY[-1], c, UP, "prediction", set())


class RevisionTrials(unittest.TestCase):
    def test_frozen_evidence_and_masks(self):
        trial = propose()["trial"]
        self.assertEqual(trial["command"], list(UP))
        self.assertEqual(trial["sources"], ["e1", "e2"])
        self.assertEqual(trial["forecast"], [])
        self.assertIsNone(propose(remaining=1))
        for mode in ("shadow", "no_discovery", "no_retention"):
            self.assertIsNone(propose(mode=mode))
        for active in ("prepare", "continue"):
            self.assertIsNone(propose(offer=dict(kind=active)))
        for groups in ({}, dict(e1="g1", e2="g1")):
            q = propose(groups=groups)
            self.assertFalse(q and q["trial"])
        for ref in ("e1", "g1", trial["binding"], trial["problem"]):
            q = propose(invalid=[ref])
            self.assertFalse(q and q["trial"])
        offer = dict(revision_probe={}, source="effect_discrimination", reason=r.REASON, control=False)
        self.assertEqual(supplier(offer), "revision_experiment")
        for key in ("whole_probe", "generated_probe", "factor_probe", "search_probe", "control"):
            with self.assertRaises(ValueError):
                supplier(dict(offer, **{key: True}))

    def test_receipt_roots_and_distinct_alternatives(self):
        use = prediction([[0, 0, 0, 0, 4]])
        for w in use["witnesses"]:
            w["refs"] = [w["id"]+"/members", w["id"]+"/path"]
        before = HISTORY[-1]
        order = dict(revision=dict(version=2, seal="p", trial=None, admission=None, model=None, prediction=use),
                     authority=False, selected=list(UP), before="e2", seal="s", reads=["e0", "e1", "e2"],
                     protection=dict(image=use["prior"]))
        after = before.copy()
        after[0, :2] = [2, 5]

        def payment(group, screen, boundary="continuous"):
            return r.measure(order, "e3", boundary, {"frame": [screen]}, dict(GROUPS, e3=group), before)
        bad = payment("g3", after)
        self.assertEqual(bad["prediction"]["wrong"], [1])
        self.assertEqual(bad["prediction"]["missed"], [2])
        self.assertEqual(payment("g3", before)["prediction"]["extra"], [1])
        for group in (None, "g1"):
            self.assertEqual(payment(group, after)["prediction"]["status"], "unknown")
        self.assertIsNone(payment("g3", after, "isolated")["prediction"]["correct"])
        ledger = {}
        paid = dict(event="e3", selected=list(UP), boundary="continuous", revision=bad)
        r.retain(ledger, order, paid)
        with self.assertRaises(ValueError):
            r.retain(ledger, order, paid)
        grant = ledger[use["key"]]
        self.assertTrue(r.live(grant, {"a"}))
        self.assertFalse(r.live(grant, {"a", "b/implementation"}))
        self.assertFalse(r.live(grant, {"g1", "e2"}))
        self.assertTrue(r.live(grant, {"g1", "e1"}))
        self.assertTrue(r.live(grant, {"a/members", "a/path"}))
        self.assertFalse(r.live(grant, {"a/members", "b/path"}))
        old = dict(grant, prior=use["prior"])
        partial = dict(setup()[0], before="e3", reads=["e0", "e1", "e2", "e3"])
        current = dict(use, sources=["e3"], proof_paths=[["e3"]],
                       witnesses=[dict(id="a", ref="new", sources=["e3"])])
        def rebind(p, **changes):
            return r.bind({use["key"]: old}, p, dict(GROUPS, e3="g3"), before,
                          dict(current, **changes), UP, "prediction", set())
        self.assertIsNone(rebind(partial))
        self.assertEqual(rebind(dict(partial, mode="no_failure"))["stage"], "new")
        self.assertEqual(rebind(partial, forecast=[])["stage"], "revised")
        self.assertEqual(rebind(dict(partial, before="e4", reads=partial["reads"]+["e4"]))["stage"], "retested")
        order["revision"]["prediction"] = prediction([])
        self.assertTrue(payment("g3", before)["prediction"]["correct"])
        self.assertFalse(payment("g3", after)["prediction"]["correct"])
        for edits in ([[0, 0, 0, 9, 4]], [[0, 0, 0, 0, 3]]*2, [[1, 0, 0, 0, 2]], [[0, -1, 0, 0, 2]]):
            with self.assertRaises(ValueError):
                prediction(edits)

    def test_previous_implementations_do_not_supply_a_trial(self):
        self.assertFalse(r.supplied("9b805f0b2aa6ed754422b77c4fdd98865dc01065"))
        self.assertFalse(r.supplied("2dd2da18b924ec7cdbf34ba41adc6f68160182ff"))


@unittest.skipUnless(os.environ.get("TDDE_REVISION_CASES"), "Julia revision order stream")
class NativeRevisions(unittest.TestCase):
    def test_receipts(self):
        records = json.loads(Path(os.environ["TDDE_REVISION_CASES"]).read_bytes())
        self.assertEqual(len(records), 3)
        p = propose()
        for i, item in enumerate(records):
            order = item["order"]
            arb = item["ar"]
            self.assertIs(arb["compatible_service_votes"], True)
            arb["service_vote_version"] = int(arb["compatible_service_votes"])
            previous = Fairness()
            previous.round_number = 2
            initial = (r.probe_for("e2", p["trial"])["question"] if i == 2
                       else digest(["base", ["coverage", (UP, DOWN)[i]]]))
            previous.remaining = {initial: {}}
            routes = check_source_routes(arb, previous, set(), enabled=True)
            self.assertEqual([v["source"] for v in routes["contrasts"]],
                             ["search_experiment"]*int(i == 2) + ["revision_experiment"])
            expected = r.admission(arb, "e2", order["selected"], p)
            self.assertEqual(digest(expected), digest(order["revision"]))
            ar_bad = deepcopy(arb)
            cut, = [v for v in ar_bad["source_replay"]["contrasts"] if v["source"] == "revision_experiment"]
            cut["changed_command"] = not cut["changed_command"]
            with self.assertRaises(ValueError):
                check_source_routes(ar_bad, previous, set(), enabled=True)
            with self.assertRaises(ValueError):
                r.admission(ar_bad, "e2", order["selected"], p)
            measured = r.measure(dict(order, revision=expected), "e3", "continuous", {"frame": [HISTORY[1]]},
                                 dict(GROUPS, e3="g3"), HISTORY[-1])
            self.assertEqual(digest(measured), digest(item["payment"]))
            replay = r.measure(order, "e3", "continuous", {"frame": [HISTORY[1]]},
                               dict(GROUPS, e3="g3"), HISTORY[-1])
            self.assertEqual(digest(measured), digest(replay))
            self.assertEqual(digest(expected), digest(order["revision"]))
            if i == 2:
                # The selected question and a companion can legitimately have different outcomes.
                transient = {"selected", "question", "ranked", "served", "without", "changed",
                             "changed_question", "authority", "companion", "revision", "placements", "seal"}
                body = {k: v for k, v in order.items() if k not in transient}
                complete = search.admission(arb, body, list(UP), companions=True,
                                            revision_preview=p, placements=order["placements"])
                self.assertEqual(digest(complete), digest(order))
                self.assertTrue(complete["companion"])
                outcome = search.measure(complete, "e3", "continuous", {"frame": [HISTORY[1]]},
                                         dict(GROUPS, e3="g3"), prior=HISTORY[-1].ravel())
                self.assertEqual(outcome["status"], "refuted")
                self.assertEqual(outcome["revision"]["trial"]["status"], "distinguished")
                self.assertEqual(digest(outcome["revision"]), digest(measured))
            counts = r.counts(dict(issue=expected, payment=measured))
            self.assertEqual(counts["revision_independent_receipts"], int(i != 1))
            self.assertEqual(counts["revision_companion"], int(i == 0))
            self.assertEqual(counts["revision_ranked"], int(i == 2))
            self.assertTrue(all(supplier(q) == "revision_experiment" for q in arb["candidates"]
                                if "revision_probe" in q))
            ledger = {}
            payment = dict(event="e3", selected=order["selected"], boundary="continuous", revision=measured)
            audit_order = dict(order, seal=order.get("seal", "s"))
            r.retain(ledger, audit_order, payment)
            if i != 1:
                grant = ledger[expected["trial"]["key"]]
                self.assertTrue(r.live(grant, set()))
                self.assertFalse(r.live(grant, {expected["trial"]["evidence"]}))
                contract, = [c for c in item["contracts"] if "revision_probe" in c]
                decision = dict(search_experiment=dict(order, seal="s"), action=contract["action"], task_arbitration=arb)
                event = dict(event_id="e3", before_ref="e2", action=contract["action"])
                check = dict(search_experiment=dict(before="e2", event="e3", seal="s", revision=measured))
                self.assertEqual(r.verify_service(decision, contract, event, check), ("resolved", "revision_measured"))
                with self.assertRaises(ValueError):
                    r.verify_service(decision, contract, dict(event, event_id="other"), check)
            else:
                self.assertEqual(ledger, {})


if __name__ == "__main__":
    unittest.main()
