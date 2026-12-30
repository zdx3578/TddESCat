"""Counterexamples for the independent V22 computation and use ledger."""
from copy import deepcopy
from itertools import product
from types import SimpleNamespace
from unittest import TestCase

from scripts.v21_click_domains import separation_proof
from scripts.v22_construct_effects import TASK_RATES, _tables, _task, batch
from scripts.v22_construct_replay import (
    ContactSearch, check_concepts, closure, join_pairs, origin_plan, validate_search,
)
from scripts.v22_health import identity


def edge(name, out, *inputs):
    return dict(name=name, version=1, effect="pure", output=out, inputs=list(inputs))


def step(n):
    return dict(event=f"event-{n}", step=n, segment=1, action=[6, n, 0], group=f"g{n}",
                domain=49, origin_outputs=0, boundary="continuous", decision=f"d{n}")


def revision(n):
    original = n == 3
    return dict(step=n, event=f"event-{n}", key="k", version=1 if original else 2,
                kind="support", phase=0, proof="p" if original else "q", rank=1, pivots=[[3, 1]],
                extent=["event-1"], possible=["event-1"], total=1, queries=["port"],
                sources=["event-1", "event-2"] + ([] if original else ["event-3"]),
                parent=None if original else ["event-3", "k", 1], admission="event-4" if n == 5 else None,
                verdict=not original, wrong=dict(predicted=1, measured=2) if original else None)


def fixture():
    steps = [step(n) for n in range(1, 6)]
    tasks = {k: _task(k, [revision(3)] if k == "45" else [], steps, 5,
                      dict(accounts=[], omissions={}) if k == "44" else None) for k in TASK_RATES}
    receipts = dict(actions=5, game="g", last_prefix="root")
    report = dict(**receipts, control_gain=None, width=5, version=1, steps=steps, tasks=tasks)
    report["seal"] = identity(report)
    return dict(game="g", receipts=receipts,
                health=dict(construct_effects=report, evidence=dict(events=deepcopy(steps))))


class ConstructEffectsTest(TestCase):
    def test_conjunction_cycle_and_pinned_alternative(self):
        routes = [edge("read", "ready", "source", "signature"), edge("bad", "ready", "raw"),
                  edge("other", "ready", "fallback"), edge("final", "result", "ready"),
                  edge("cycle", "fallback", "result")]
        routes[1]["status"] = "incompatible"
        self.assertNotIn("result", closure(["source", "raw"], routes))
        self.assertIn("result", closure(["source", "signature"], routes))
        self.assertNotIn("result", closure(["source", "signature"], routes, removed={("read", 1)}))
        self.assertIn("result", closure(["fallback"], routes, removed={("read", 1)}))
        self.assertNotIn("result", closure(["fallback"], routes, bindings={"ready": ("read", 1)}))

    def test_source_cut_matters_even_if_requested_output_is_reachable(self):
        selected = [edge("read_confirmation_origins", "origins", "event", "groups", "sources"),
                    edge("assess_source_independence", "source_independence", "origins")]
        plan = dict(steps=selected, frontier=[dict(p, status="selected", missing=[]) for p in selected])
        self.assertEqual(origin_plan(plan, "base")["cuts"], [p["name"] for p in selected])
        plan["frontier"].append(dict(edge("extra", "x", "impossible"), status="blocked", missing=[]))
        with self.assertRaisesRegex(ValueError, "unmet ports"):
            origin_plan(plan, "base")
        with self.assertRaisesRegex(ValueError, "producer"):
            origin_plan(plan, "reuse")

    def test_multiplicity_and_first_mismatch(self):
        pairs = list(product((1, 2), (1, 2, 3)))
        self.assertEqual(join_pairs([7, 7], [7]*3, pairs)["correct"], 6)
        self.assertEqual(join_pairs([7], [7]*3, pairs[:3])["expected"], 3)
        broken = join_pairs([7, 7], [7, 7, 7, 9], pairs[:-2] + [(1, 1), (2, 4)])
        self.assertEqual([broken[k] for k in ("correct", "extra", "wrong", "missing")], [4, 1, 1, 2])
        self.assertEqual(join_pairs([7, 7], [7]*3, pairs[:-1])["first"], [2, 3])
        self.assertEqual(join_pairs([1], [True], [(1, 1)])["wrong"], 1)

    def test_source_identity_and_incomplete_delivery(self):
        table = dict(scope="scope", columns=["x"], role="input", enumerated=True, domain_complete=True,
                     rows=[dict(values=[1], witness="a")], closed=True, completion_ref="b", witnesses_complete=True)
        self.assertNotEqual(_tables(table), _tables(dict(table, rows=[dict(values=[1], witness="c")])))
        self.assertNotEqual(_tables(table), _tables(dict(table, completion_ref="other")))
        self.assertIsNone(_tables(dict(table, witnesses_complete=False)))

    def test_ternary_closure_duplicate_seed_and_reread(self):
        view = dict(objects=[1, 2, 3], attributes=[0], rows=["1", "?", "0"], seeds=[[1], [1], [2]],
                    residual=[[1, 0]], negative=[[3, 0]], factors=[],
                    concepts=[dict(extent=[1], possible=[1, 2], intent=[0])])
        self.assertEqual(check_concepts(view)["seeds"], [1, 1, None])
        view["rows"][1] = "0"
        with self.assertRaisesRegex(ValueError, "Closure"):
            check_concepts(view)
        view["rows"][1] = "1"
        view["residual"].append([2, 0])
        view["concepts"][0]["extent"].append(2)
        self.assertEqual(check_concepts(view)["seeds"], [1, 1, 1])

    def test_repair_requires_independent_later_use(self):
        steps = [step(n) for n in range(1, 6)]
        events = [revision(n) for n in (3, 4, 5)]
        report = _task("45", events, steps, 5, None)
        self.assertEqual(report["first_error"]["event"], "event-3")
        self.assertEqual(report["counts"]["reuse_hits"], 1)
        self.assertFalse(report["unresolved"])
        steps[4]["group"] = steps[3]["group"]
        report = _task("45", events, steps, 5, None)
        self.assertEqual(report["counts"]["reuses"], 0)
        self.assertEqual(report["unresolved"][0]["age"], 2)
        events[-1]["parent"][0] = "event-1"
        with self.assertRaisesRegex(ValueError, "unknown parent"):
            _task("45", events, steps, 5, None)

    def test_a_historical_refutation_is_not_a_current_reuse(self):
        steps = [step(n) for n in range(1, 6)]
        for row in steps[3:]:
            row["segment"] = 3
        events = [dict(revision(n), trial="public-domain") for n in (3, 4, 5)]
        events[0]["wrong"]["query"] = "port"
        events[0]["rejected"] = ["port"]
        for row in events[1:]:
            row.update(parent_expression="p", parent_queries=["port"])
        report = _task("45", events, steps, 5, None)
        self.assertEqual(report["counts"]["comparable"], 3)
        self.assertEqual(report["counts"]["reuses"], 0)
        self.assertFalse(report["revisions"])
        self.assertEqual(report["pending"]["historical_parent"], 2)
        self.assertEqual([r["event"] for r in report["unresolved"]], ["event-3"])
        for change in (dict(trial="another"), dict(parent_expression="forged"),
                       dict(parent_queries=[]), dict(parent_queries=["other"]), dict(sources=["event-1"]),
                       dict(parent=["event-2", "k", 1])):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "parent"):
                _task("45", events[:2] + [dict(events[2], **change)], steps, 5, None)
        with self.assertRaisesRegex(ValueError, "parent"):
            _task("45", [dict(events[0], verdict=True, wrong=None)] + events[1:], steps, 5, None)

    def test_joint_three_way_obstruction_and_all_minima(self):
        columns = [[1, 1, 2], [1, 2, 2]]
        choices = [[1, 2], [2, 3], [1, 3]]
        witness = dict(core=[1, 2, 3], restored=[dict(row=i, answers=[v]) for i, v in enumerate((3, 1, 2), 1)])
        keys = [[1], [2]]
        proof = dict(conflict=witness, deletions=[dict(key=k, remove=[dict(column=k[0], **witness)]) for k in keys])
        self.assertEqual(validate_search(columns, choices, keys, proof)["checked"], 2)
        proof["deletions"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete antichain"):
            validate_search(columns, choices, keys[:1], proof)
        for opt, why in [(dict(mode="any"), "not_requested"), (dict(complete=False), "queue")]:
            self.assertEqual(validate_search(columns, choices, keys[:1], proof, **opt)["remaining"], why)
        self.assertEqual(validate_search([[None, 1, 2], columns[1]], choices, keys[:1], proof)["remaining"],
                         "missing_read")
        witness["restored"][0]["answers"] = []
        with self.assertRaisesRegex(ValueError, "deletion answers"):
            validate_search(columns, choices, keys[:1], proof)

    def test_reader_binding_exclusions_and_unsupported_consumer(self):
        history = ContactSearch({})
        history.length = 3
        rows = [(1, 0, 0, 0, 0), (1, 0, 0, 0, 0), (2, 0, 0, 0, 0)]
        flags = [True, True, False]
        history.inputs = [(i, f"r{i}", (6, i, 0), row, {}, int(i == 3), int(i == 3))
                          for i, row in enumerate(rows, 1)]
        domain = dict(reason="consistent", minimal=[[1]], matches=[[1, 2]], events=["r1", "r2", "r3"],
                      separation=separation_proof(rows, flags, [(0,)]), quiet=flags)
        operator = dict(parts=[dict(kind="clock", box=[0, 0, 3, 3, 1], edge=1, loss=[])],
                        domain=domain, status="forecast", scope=["r1", "r2"])
        screen = SimpleNamespace(pixels=[[1]])
        self.assertTrue(history._search(operator, (6, 0, 0), screen)["selected"])
        operator["scope"] = []
        with self.assertRaisesRegex(ValueError, "downstream"):
            history._search(operator, (6, 0, 0), screen)
        domain["events"][2] = "withdrawn"
        with self.assertRaisesRegex(ValueError, "withdrawn row"):
            history._search(operator, (6, 0, 0), screen)
        history.clear()
        self.assertFalse(history.inputs)

    def test_unobserved_empty_and_zero_are_distinct(self):
        row = fixture()
        tasks = row["health"]["construct_effects"]["tasks"]
        self.assertEqual(tasks["43"]["state"], "no_requests_observed")
        self.assertEqual(tasks["44"]["state"], "unobserved")
        self.assertEqual(tasks["46"]["state"], "no_mixed_domain_observed")
        totals = batch([row])["tasks"]
        self.assertIsNone(totals["46"]["rates"]["construct_solution"]["rate"])
        self.assertEqual(totals["45"]["rates"]["construct_concept_hit"]["rate"], 0)

    def test_batch_denominator_first_error_and_receipt_substitution(self):
        for name in ("denominator", "first", "receipt", "duplicate", "foreign"):
            with self.subTest(name=name):
                row = fixture()
                report = row["health"]["construct_effects"]
                task = report["tasks"]["45"]
                if name == "denominator":
                    task["counts"]["comparable"] += 1
                elif name == "first":
                    task["first_error"]["step"] += 1
                elif name == "receipt":
                    report["steps"][0]["decision"] = "alien"
                elif name == "duplicate":
                    task["events"].extend(task["events"][:])
                else:
                    task["events"][0]["event"] = "foreign"
                report.pop("seal")
                report["seal"] = identity(report)
                with self.assertRaises(ValueError):
                    batch([row])
        with self.assertRaisesRegex(ValueError, "duplicate game"):
            batch([fixture(), fixture()])
