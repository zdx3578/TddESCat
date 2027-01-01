"""Read the causal comparisons from a separate Julia arbitration run."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from scripts.v21_source_routes import alternative, check_readers, check_source_routes, domain
from tests.bench.v14_program_process import Fairness


class SourceRoutes(unittest.TestCase):
    routes = phases = None

    def test_directed_offer_has_a_distinct_owner(self):
        from scripts.v21_source_routes import supplier
        from scripts.v22_operational import digest
        command = [6, 3, 0]
        question = digest(["effect_discrimination", ["reverse_experiment", "hypothesis", command]])
        probe = dict(before="before", problem="hypothesis", binding="observation", question=question,
                     seal="frozen", command=command)
        candidate = dict(reverse_probe=probe, question=question, action=dict(id=6, x=3, y=0),
                         subject=["hypothesis"], control=False, source="effect_discrimination",
                         reason="test_directed_effect")
        self.assertEqual(supplier(candidate), "reverse_experiment")
        for changes in (dict(control=True), dict(question="other"), dict(revision_probe=probe),
                        dict(action=dict(id=6, x=3, y=1)), dict(reverse_probe=dict(probe, problem="other"))):
            with self.assertRaises(ValueError):
                supplier(dict(candidate, **changes))

    def test_real_consumer_has_to_use_the_rebuilt_decision(self):
        paid = dict(question="paid", action={"id": 1})
        removed = dict(question="other", action={"id": 2})
        row = dict(source="circuit", late=paid, replay=dict(choice=removed))
        decision = dict(task_arbitration=dict(choice=paid, source_replay=dict(contrasts=[row])),
                        circuit_experiment=dict(without_circuit=removed["action"]))
        check_readers(decision)
        decision["circuit_experiment"]["without_circuit"] = paid["action"]
        with self.assertRaisesRegex(ValueError, "downstream"):
            check_readers(decision)

    def test_eligibility_from_paid_remainder(self):
        prior = Fairness()
        prior.remaining = {"outstanding": {}}
        prior.blocked.add("revived")

        def proposal(key):
            return dict(question=key, control=False, source="base", reason="uncovered")

        arb = dict(revision_service_version=4)
        offers = [proposal(q) for q in ("outstanding", "waiting", "revived")]
        ready, active, _ = domain(arb, offers, prior, set())
        self.assertEqual(ready, {"outstanding", "revived"})
        self.assertEqual(active, {"outstanding"})
        ready, active, _ = domain(arb, offers[1:], prior, set())
        self.assertEqual(ready, {"waiting", "revived"})
        self.assertFalse(active)
        self.assertEqual(prior.remaining, {"outstanding": {}})
        self.assertEqual(prior.blocked, {"revived"})

    def test_original_and_removed(self):
        if self.routes is None:
            self.skipTest("Run v22_round_audit.py with Julia source comparisons")
        cases = json.loads(Path(self.routes).read_text())
        self.assertEqual(len(cases), 10)
        different = 0
        for case in cases:
            previous = Fairness()
            previous.remaining = dict.fromkeys(case["previous"])
            previous.round_number = case["number"]
            arb = case["arb"]
            result = check_source_routes(arb, previous, set(), enabled=True)
            for row in result["contrasts"]:
                different += row["late"] != row["replay"]["choice"]
                self.assertEqual(alternative(arb, row["source"], row["late"]), row["replay"]["choice"])
            with self.assertRaises(ValueError):
                check_source_routes(arb, previous, set(), enabled=False)
            for edit in (lambda a: a.pop("source_replay"),
                         lambda a: a["source_replay"]["contrasts"].pop(),
                         lambda a: a["source_replay"]["contrasts"][0].update(removed=[]),
                         lambda a: a["source_replay"]["contrasts"][0].update(round=-1),
                         lambda a: a["source_replay"]["contrasts"][0].update(changed_command=0),
                         lambda a: a["source_replay"]["contrasts"][1]["replay"].update(eligible=[]),
                         lambda a: a["source_replay"]["contrasts"][2]["replay"].update(priority=["x"]),
                         lambda a: a["source_replay"]["contrasts"][3]["late"].update(question="x"),
                         lambda a: a["source_replay"]["actual"]["choice"].update(action={"id": 9})):
                invalid = deepcopy(arb)
                edit(invalid)
                with self.assertRaises(ValueError):
                    check_source_routes(invalid, previous, set(), enabled=True)
        self.assertGreater(different, 0)

    def test_phase_routes_and_unsealed_legacy(self):
        if self.phases is None:
            self.skipTest("Run v22_round_audit.py with Julia phase comparisons")
        from scripts.v21_source_routes import phase_comparison

        cases = json.loads(Path(self.phases).read_bytes())
        self.assertEqual(len(cases), 6)
        changed = 0
        for case in cases:
            previous = Fairness()
            previous.remaining = dict.fromkeys(case["previous"])
            previous.round_number = case["number"]
            arb = case["arb"]

            def verify(a):
                return check_source_routes(a, previous, set(), enabled=True, phase=True)

            result = verify(arb)
            observed = phase_comparison(arb, previous, set(), result, sealed=True)
            self.assertTrue(observed["sealed"])
            self.assertEqual(observed["status"], "checked")
            changed += observed["changed_command"]
            old = dict(arb)
            if case["legacy"]:
                old["source_replay"] = case["legacy"]
            else:
                del old["source_replay"]
            parsed = check_source_routes(old, previous, set(), enabled=True)
            legacy = phase_comparison(old, previous, set(), parsed, sealed=False)
            self.assertEqual(legacy, dict(observed, sealed=False))
            with self.assertRaises(ValueError):
                verify(old)
            for key, value in (("changed_command", 0), ("removed", []), ("round", 0),
                               ("source", "query"), ("restored", {}), ("direct_only", {})):
                corrupted = deepcopy(arb)
                corrupted["source_replay"]["contrasts"][-1][key] = value
                with self.assertRaises(ValueError):
                    verify(corrupted)
            changed_control = deepcopy(arb)
            next(p for p in changed_control["candidates"] if "effect_probe" in p)["control"] = True
            with self.assertRaises(ValueError):
                verify(changed_control)
        self.assertGreater(changed, 0)
