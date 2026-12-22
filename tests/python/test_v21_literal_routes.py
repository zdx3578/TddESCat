"""Independent replay of failed factor calls, including the first failed request."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_public_validation import checked_scientific_questions
from scripts.v21_literal_routes import MEANING, check_literal_route, routing_version
from tests.bench.v14_computation_process import digest
from tests.bench.v18_query_costs import literal_bindings, literal_cost


class LiteralRoutes(unittest.TestCase):
    def test_predeclared_evaluators_and_meanings(self):
        expected = {"domain": {"census": ["a", "b"]}}
        route = dict(version=1, request="q", before="b", backend="finite_rows", reason="local", absent=[],
                     meaning=MEANING, domain=digest(expected["domain"]))

        def deliver(r, backend="finite_rows"):
            check_literal_route("q", "b", expected, dict(route=r, status="delivered"), dict(backend=backend))

        deliver(route)
        deliver(dict(route, reason="missing_operations", absent=["release"]))
        native = dict(route, reason="declared_kernel", backend="factor_kernel")
        deliver(native, "factor_kernel")
        for wrong in (native, dict(route, request="other"), dict(route, version=True), dict(route, before="x"),
                      dict(route, absent=["release"]), dict(route, reason="missing_operations"),
                      dict(route, reason="missing_operations", absent=["invented"]), dict(route, domain="other"),
                      *(dict(route, meaning=dict(MEANING, **{k: "other"})) for k in MEANING)):
            with self.assertRaises(ValueError):
                deliver(wrong)
        for version in (True, -1, 1.0, None):
            with self.assertRaises(ValueError):
                routing_version(dict(literal_routing_version=version))

    @unittest.skipUnless(os.getenv("TD_TEST_LITERAL_FAILURE") and os.getenv("TD_TEST_LITERAL_DESIGN"),
                         "Requires Julia literal-count extracts")
    def test_native_failure_does_not_select_an_alternative(self):
        fixture = json.loads(Path(os.environ["TD_TEST_LITERAL_DESIGN"]).read_bytes())
        failures = json.loads(Path(os.environ["TD_TEST_LITERAL_FAILURE"]).read_bytes())

        def check(arb):
            checked_scientific_questions(arb, fixture["event"], fixture["before"], cutoff=3, require_literals=True)
            bindings = literal_bindings(arb, "before")
            self.assertEqual(len(bindings), 2)

        original = fixture["dispatch"]["task_arbitration"]
        check(original)
        self.assertEqual(set(failures), {"interrupt", "conflict"})
        for arm, data in failures.items():
            check(data)
            self.assertNotIn("scientific_question", data["choice"])
            self.assertEqual(data["literal_comparisons"], {})
            for key, attempt in data["literal_routes"].items():
                self.assertEqual(attempt["status"], "unavailable" if arm == "interrupt" else "disagreement")

                def change(field, value):
                    d = deepcopy(data)
                    d["literal_routes"][key][field] = value
                    return d

                def offer(field, value):
                    d = deepcopy(data)
                    p = next(p for p in d["candidates"] if p.get("scientific_question") == key)
                    p[field] = value
                    return d

                delivered = {key: original["literal_comparisons"][key]}
                for invalid in (dict(data, literal_comparisons=delivered), dict(data, literal_routes={}),
                                change("stage", "other"), change("calls", []), change("elapsed_ns", -1),
                                change("owed", None), change("scope", dict(attempt["scope"], snapshot="other")),
                                offer("ready", True), offer("literal_count", {}), offer("separation", 0),
                                offer("control", True), offer("contrast", True), offer("unvisited", True),
                                offer("information", 1), offer("unit", "excluded_models")):
                    with self.assertRaises(ValueError):
                        check(invalid)

    @unittest.skipUnless(os.getenv("TD_TEST_LITERAL_FAILURE"), "Requires Julia failed count extracts")
    def test_failed_work_is_charged_once_without_a_price_trial(self):
        failures = json.loads(Path(os.environ["TD_TEST_LITERAL_FAILURE"]).read_bytes())
        for data in failures.values():
            bindings = literal_bindings(data, "before")
            scopes = [c["scope"] for a in bindings.values() for c in a["calls"] if c["scope"]["request_id"]]
            worker = dict(generation=1, pin=scopes[0]["backend_pin"], config_digest=scopes[0]["config_digest"],
                          startup_ns=0, startup_allocated=0, peak_bytes=None)
            workers, issued = {}, set()
            for (cutoff, request, output), attempt in bindings.items():
                calls = attempt["calls"]
                elapsed = sum(c["elapsed_ns"] for c in calls)
                sample = dict(phases=[dict(name=k, ns=elapsed if k == "worker" else 0, allocated=0)
                                      for k in ("generate", "worker", "finite", "verify_and_score", "seal")],
                              start_ns=0, stop_ns=elapsed, wall_ns=elapsed, allocated=0, process_peak_bytes=0)
                detail = dict(worker=worker, calls=calls, request=request, output=output, trial=None, values=None,
                              reference=None, backend="factor_kernel", failure=attempt["status"])
                lane, work, comparison, gap = literal_cost(detail, cutoff, sample, bindings, workers, issued)
                self.assertEqual((lane, work["bridge_ns"], comparison, gap),
                                 ("unscored", elapsed, None, attempt["status"]))
                for mutation in (dict(detail, values="x"), dict(detail, trial=1), dict(detail, reference="x"),
                                 dict(detail, failure="changed"), dict(detail, backend="finite_rows")):
                    with self.assertRaises(ValueError):
                        literal_cost(mutation, cutoff, sample, bindings, {}, set())
                if any(c["scope"]["request_id"] for c in calls):
                    with self.assertRaises(ValueError):
                        literal_cost(detail, cutoff, sample, bindings, workers, issued)
            self.assertEqual(len(issued), len(scopes))
