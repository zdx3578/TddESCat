from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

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


def setup(history=HISTORY):
    samples = [original(dict(event_id=f"e{i+1}", before_ref=f"e{i}"), list(c), history[i].ravel(),
                        [history[i+1].ravel()]) for i, c in enumerate((UP, DOWN))]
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


def image_at(t):
    screen = np.zeros((14, 16), np.uint8)
    screen[4:6, t+1:t+3] = [2, 1] if t % 2 else [1, 2]
    screen[0, :2*t//3] = 3
    return screen


def composition(unknown=None, *, tick=4, ledger=None):
    groups = {f"e{i}": f"g{i}" for i in range(1, 9)}
    groups["e2"] = groups["e1"]
    if unknown is not None:
        groups[unknown] = None
    plan = dict(anchor="e0", before=f"e{tick}", reads=[f"e{i}" for i in range(tick+1)],
                mode="full", protection=dict(remaining=8))
    samples = [original(dict(event_id=f"e{i+1}", before_ref=f"e{i}"), list(UP), image_at(i).ravel(),
                        [image_at(i+1).ravel()]) for i in range(tick)]
    preview = r.propose(r.motion.MotionReview(), ledger or {}, plan, samples, image_at(tick), [UP, DOWN],
                        dict(offer=None, rebind=None), groups)
    revision = r.admission(dict(candidates=[]), plan["before"], list(UP), preview)
    order = dict(revision=revision, selected=list(UP), reads=plan["reads"], before=plan["before"], seal="order",
                 authority=False, protection=dict(image=revision["prediction"]["prior"]))
    return order, groups, preview


class RevisionTrials(unittest.TestCase):
    def test_observations_and_distinct_roots(self):
        order, groups, _ = composition()
        def payment(current, sources):
            return r.measure(current, "e5", "continuous", dict(frame=[image_at(5)]), sources, image_at(4))
        def paid(result):
            return dict(revision=result, event="e5", selected=list(UP), boundary="continuous")
        ledger = {}
        for ref in ("e1", "e4"):
            missing, origins, _ = composition(ref)
            call = missing["revision"]["prediction"]
            self.assertEqual(call["stage"], "observation")
            self.assertNotIn("member_checks", call)
            self.assertIsNone(call["parent"])
            measured = payment(missing, origins)
            self.assertTrue(measured["prediction"]["correct"])
            self.assertEqual(measured["prediction"]["status"], "unknown")
            r.retain(ledger, missing, paid(measured))
            self.assertEqual(ledger, {})
            measured["prediction"].update(status="supported", separation="separate")
            with self.assertRaises(ValueError):
                r.retain(ledger, missing, paid(measured))
        for repeated in ("g1", "g3", "g4", None):
            result = payment(order, dict(groups, e5=repeated))
            self.assertEqual(result["prediction"]["status"], "unknown")
            r.retain(ledger, order, paid(result))
            self.assertEqual(ledger, {})
        value = payment(order, groups)
        self.assertEqual(value["prediction"]["status"], "supported")
        self.assertEqual(value["prediction"]["roots"], 3)
        r.retain(ledger, order, paid(value))
        with self.assertRaises(ValueError):
            r.retain(ledger, order, paid(value))
        use = order["revision"]["prediction"]
        grant = ledger[use["key"]]
        for ref in use["witnesses"][0]["refs"]:
            self.assertFalse(r.live(grant, {ref}))
        fresh, _, _ = composition(tick=7, ledger=ledger)
        self.assertEqual(fresh["revision"]["prediction"]["parent"], grant["grant"])
        self.assertEqual(fresh["revision"]["prediction"]["stage"], "reused")
        gap, _, _ = composition("e6", tick=7, ledger=ledger)
        self.assertIsNone(gap["revision"]["prediction"]["parent"])
        self.assertEqual(gap["revision"]["prediction"]["stage"], "observation")


    def test_diagnosis_requires_a_decomposition_and_continuity(self):
        order, groups, _ = composition()
        data = dict(frame=[image_at(5)])
        verified = r.measure(order, "e5", "continuous", data, groups, image_at(4))
        path, = verified["prediction"]["diagnosis"]["paths"]
        self.assertTrue(path["matches"]["complete"])
        self.assertEqual(path["needs"], [])
        check, = order["revision"]["prediction"]["member_checks"]
        paid, = verified["prediction"]["member_checks"]
        self.assertEqual(check["seal"], paid["seal"])
        self.assertEqual(check["call"]["refinement"]["events"], ["e1", "e2", "e3", "e4"])
        damaged = deepcopy(order)
        damaged["revision"]["prediction"]["witnesses"][0]["sources"].pop()
        with self.assertRaises(ValueError):
            r.measure(damaged, "e5", "continuous", data, groups, image_at(4))
        self.assertTrue(paid["refined"]["positions"])
        self.assertFalse(paid["refined"]["authority"])
        with patch.dict(check, seal="changed"):
            with self.assertRaisesRegex(ValueError, "detached part check"):
                r.measure(order, "e5", "continuous", data, groups, image_at(4))
        order["revision"]["prediction"].pop("member_checks")
        test = deepcopy(order)
        # The old contract did not carry a decomposition. It must not
        # acquire a diagnostic fabricated after opening the receipt.
        order["revision"]["prediction"]["witnesses"][0].pop("decomposition")
        with patch("scripts.v22_motion_composition.diagnosis", return_value=dict(checked=True)) as diagnose:
            r.measure(order, "e5", "continuous", data, groups, image_at(4))
            self.assertFalse(diagnose.called)
            use = test["revision"]["prediction"]
            self.assertEqual(use["witnesses"][0]["decomposition"]["version"], 1)
            r.measure(test, "e5", "isolated", data, groups, image_at(4))
            self.assertFalse(diagnose.called)
            receipt = r.measure(test, "e5", "continuous", data, groups, image_at(4).ravel())
            self.assertTrue(receipt["prediction"]["diagnosis"]["checked"])
            self.assertEqual(diagnose.call_count, 1)
            source, before, after = diagnose.call_args.args
            self.assertIs(source, use)
            for point, tick in ((before, 4), (after, 5)):
                self.assertEqual(point.dtype, np.uint8)
                self.assertTrue(np.array_equal(point, image_at(tick)))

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
        def rebind(p, *, invalidate=(), **changes):
            return r.bind({use["key"]: old}, p, dict(GROUPS, e3="g3", e4="g4"), before,
                          dict(current, **changes), UP, "prediction", set(invalidate))
        self.assertIsNone(rebind(partial))
        self.assertEqual(rebind(dict(partial, mode="no_failure"))["stage"], "new")
        self.assertEqual(rebind(partial, forecast=[])["stage"], "revised")
        for model, expected in (("a", "new"), ("b", "revised"), ("other", "new")):
            alternative = rebind(partial, forecast=[], invalidate=["a/path"], id=model,
                                 witnesses=[dict(id=model, ref="rebuilt", sources=["e3"])])
            self.assertEqual(alternative["key"], use["key"])
            self.assertEqual(alternative["stage"], expected)
        self.assertEqual(rebind(dict(partial, before="e4", reads=partial["reads"]+["e4"]))["stage"], "retested")
        order["revision"]["prediction"] = prediction([])
        self.assertTrue(payment("g3", before)["prediction"]["correct"])
        self.assertFalse(payment("g3", after)["prediction"]["correct"])
        for edits in ([[0, 0, 0, 9, 4]], [[0, 0, 0, 0, 3]]*2, [[1, 0, 0, 0, 2]], [[0, -1, 0, 0, 2]]):
            with self.assertRaises(ValueError):
                prediction(edits)

    def test_exclude_only_distinguishable_answers_in_scope(self):
        guard = dict(alternatives=[dict(answer=n) for n in (1, 2, None, 2)])
        q = dict(kind="moves", guaranteed=1)
        p = dict(purpose="moves", guaranteed=1, guard=guard)
        c = r.compare_alternatives(q, p, dict(actual=(2, 1)))
        self.assertEqual(c, dict(domain="measured", known=[1, 2, 4], unknown=1, classes=2, matched=[2, 4],
                                 excluded=1, excluded_classes=1))
        self.assertIsNone(r.compare_alternatives(q, p, dict(actual=None))["excluded"])
        with self.assertRaises(ValueError):
            r.compare_alternatives(dict(q, guaranteed=2), p, dict(actual=(0, 0)))
        q = dict(kind="displacement", guaranteed=1)
        p = dict(purpose=q["kind"], guaranteed=1, motion=dict(guard, steps=[(0, 2), (0, 3)]))
        self.assertIsNone(r.compare_alternatives(q, p, dict(actual=(0, 0)))["excluded"])
        self.assertEqual(r.compare_alternatives(q, p, dict(actual=(1, 1)))["excluded_classes"], 2)
        q = dict(kind="assignment", guaranteed=1)
        p = dict(purpose=q["kind"], guaranteed=1, nominal=(0, 1), assignment=dict(permits=["repeat", "identity"]))
        self.assertIsNone(r.compare_alternatives(q, p, dict(actual=(1, 1)))["excluded"])

    def test_bridge_contract_is_read_from_the_frozen_sources(self):
        self.assertEqual(r.supplied("8e0d423c4e86bde5e46ae173e903f7ec0d63c886"), 1)
        self.assertEqual(r.supplied("d984105df45406e9927705255222189230ac3273"), 2)
        self.assertEqual(r.supplied("8fcae35e25e3bcda1cf1a83f50aac04d8fc83bef"), 3)
        self.assertEqual(r.supplied("02e0322d33b2ddc2173d61c0df35d230bb5c20a2"), 4)
        root = Path(__file__).resolve().parents[2]
        sources = {}

        def read(_, names):
            if not sources:
                sources.update({p: (root/p).read_bytes() for p in names})
            return sources

        with patch("scripts.v22_capabilities.snapshot", side_effect=read):
            self.assertEqual(r.supplied("with-incidence"), 5)
            with patch.dict(sources, {"julia/TddESCat/src/GuardChoices.jl": b""}):
                with self.assertRaisesRegex(ValueError, "partial guard chooser"):
                    r.supplied("missing-worst-case")
            with patch.dict(sources, {"julia/TddESCat/src/PartCoordinates.jl": b""}):
                with self.assertRaisesRegex(ValueError, "partial part coordinates"):
                    r.supplied("missing-position-evidence")
            with patch.dict(sources, {"julia/TddESCat/src/MotionRelations.jl": b""}):
                with self.assertRaisesRegex(ValueError, "partial relation"):
                    r.supplied("missing-link-evidence")
            sources["julia/TddESCat/src/MotionDomains.jl"] = b""
            with self.assertRaisesRegex(ValueError, "partial bridge"):
                r.supplied("missing-generator")

    def test_previous_implementations_do_not_supply_a_trial(self):
        self.assertFalse(r.supplied("9b805f0b2aa6ed754422b77c4fdd98865dc01065"))
        self.assertFalse(r.supplied("2dd2da18b924ec7cdbf34ba41adc6f68160182ff"))


@unittest.skipUnless(os.environ.get("TDDE_REVISION_CASES"), "Julia revision order stream")
class NativeRevisions(unittest.TestCase):
    def test_receipts(self):
        records = json.loads(Path(os.environ["TDDE_REVISION_CASES"]).read_bytes())
        self.assertEqual(len(records), 5)
        transient = records.pop()
        left, moved, prior = [x.copy() for x in HISTORY]
        for grid in (left, moved, prior):
            grid[0, [0, 2]] = 6
        plan, samples = setup([left, moved, prior])
        expected = r.propose(r.motion.MotionReview(), {}, plan, samples, prior, [UP, DOWN],
                             dict(offer=None, rebind=None), GROUPS)
        arb = transient["ar"]
        arb["service_vote_version"] = int(arb["compatible_service_votes"])
        revision = r.admission(arb, "e2", list(UP), expected)
        self.assertEqual(digest(revision), digest(transient["order"]["revision"]))
        mid, last = prior.copy(), moved.copy()
        mid[0, 1], last[0, 1] = 6, 7
        response = dict(frame=[mid, last])
        args = (transient["order"], "e3", "continuous", response, dict(GROUPS, e3="g3"), prior)
        actual = r.measure(*args)
        self.assertEqual(digest(actual), digest(transient["payment"]))
        observation = actual["trial"]["observation"]
        self.assertEqual(observation["bridges"], 2)
        self.assertTrue(observation["relation"]["same"])
        self.assertEqual(observation["relation"]["split"]["separate"], [[1, 2]])
        self.assertEqual(observation["relation"]["join"]["blocks"][0]["solutions"], [[1]])
        earlier = r.measure(*args, member_relations=False)["trial"]["observation"]
        self.assertNotIn("relation", earlier)
        self.assertEqual(earlier["recovery"], observation["recovery"])
        self.assertTrue(all(e["unrestored"] == [2] for e in observation["recovery"]["episodes"]))
        self.assertNotIn("recovery", r.measure(*args, bridge_version=1)["trial"]["observation"])
        self.assertNotEqual(digest(r.measure(*args, bridge_version=1)), digest(actual))
        with patch.dict(response, frame=[last, mid]):
            self.assertNotEqual(digest(r.measure(*args)), digest(actual))
        image = records.pop()
        expected, groups, preview = composition()
        order = image["order"]
        self.assertEqual(digest(expected["revision"]), digest(order["revision"]))
        native = r.admission(image["ar"], order["before"], order["selected"], preview)
        self.assertEqual(digest(native), digest(order["revision"]))
        actual = r.measure(order, "e5", "continuous", dict(frame=[image_at(5)]), groups, image_at(4))
        self.assertEqual(digest(actual), digest(image["payment"]))
        self.assertEqual(actual["prediction"]["roots"], 3)
        self.assertTrue(actual["prediction"]["member_checks"][0]["refined"]["positions"])
        linked, = actual["prediction"]["relations"]
        self.assertFalse(linked["authority"])
        self.assertEqual(linked["join"]["step"], (1, 0))
        self.assertNotIn("relations", r.measure(order, "e5", "continuous", dict(frame=[image_at(5)]),
                                               groups, image_at(4), member_relations=False)["prediction"])
        self.assertTrue(actual["prediction"]["correct"])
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
                self.assertEqual(outcome["revision"]["trial"]["observation"]["comparison"]["matched"], [2, 3])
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
