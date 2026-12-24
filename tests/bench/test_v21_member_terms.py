from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_paid_conditions import PaidConditions, condition

from tests.bench.v21_member_terms import member_dictionary, parse_guard, tasks, verify_physical

ISSUED = os.environ.get("TDDE_V21_ISSUED_TERMS")


class MemberTerms(unittest.TestCase):
    def test_reject_noncanonical_source(self):
        call = "(op_" + "1"*64 + " $0)"
        self.assertEqual(parse_guard(call)["args"], [dict(kind="Param", index=0)])
        for text in (call + " $0", call[:-1], call.replace("$0", "$1"), call.replace("op_", "fake_"),
                     call.replace(" $", "  $"), ""):
            with self.assertRaises(ValueError):
                parse_guard(text)


class Conditions(unittest.TestCase):
    def test_whole_answer_only(self):
        ops = {}

        def call(kind, layout, *args):
            name = str(len(ops))
            ops[name] = dict(descriptor=dict(kind=kind, layout=layout))
            return dict(kind="Call", operator=name, args=list(args))

        def atom(name):
            return call("Atom", dict(name=name, phase="before"), dict(kind="Param", index=0))

        def project(x):
            return call("Project", dict(columns=[0]), x)

        def select(x, n):
            return call("SelectEqual", dict(left=1, value=n), x)

        a = atom("adjacent-4")
        c = atom("color-4")
        link = dict(shared=[[1, 0]], output=[0, 1, 3], distinct=[])
        edges = call("Join", link, a, select(c, 1))
        distinct = dict(groups=[0], distinct=[1])
        count = call("CountDistinct", distinct, edges, project(c))
        one = project(select(count, 1))
        self.assertEqual(condition(one, ops), (4, 1, "one"))
        self.assertEqual(condition(project(edges), ops), (4, 1, "exists"))
        for tree in (project(select(count, True)), project(select(count, 0)), edges, project(count),
                     project(select(call("CountDistinct", distinct, edges, project(atom("color-8"))), 1)),
                     project(select(call("CountDistinct", dict(groups=[0], distinct=[2]), edges, project(c)), 1)),
                     project(call("Join", link, a, select(c, False))),
                     call("Join", link, one, one)):
            self.assertIsNone(condition(tree, ops))
        link["shared"] = [[0, 0]]
        self.assertIsNone(condition(one, ops))

    def test_same_operands_and_distinct_callers(self):
        obs = PaidConditions()
        obs.terms = {"x": (4, 2, "exists"), "u": (4, 2, "one"), "conj": None}
        t = {"adjacent-4": {("a", "b"), ("a", "c")}, "color-4": {("b", 2), ("c", 2)}}
        src = dict(target="a", term="u", scope=["first"], caller="effect_condition")
        obs.observe(src, "a", t, "disproven", 7)
        obs.observe(src, "a", t, "disproven", 8)
        obs.observe(dict(src, term="x", scope=["second"]), "a", t, "proven", 8)
        obs.observe(dict(src, term="conj"), "a", t, "disproven", 8)
        self.assertEqual(obs.summary()["paired"], [])
        self.assertEqual(obs.summary()["one_rejected_multiple"], 1)
        obs.observe(dict(src, term="x"), "a", t, "proven", 9)
        self.assertEqual(obs.summary()["paired"][0]["readers"]["one"]["ordinal"], 1)
        self.assertEqual(obs.summary()["disagreement"], 1)
        self.assertEqual(obs.summary()["covered"], 4)
        with self.assertRaisesRegex(ValueError, "Different truth"):
            obs.observe(src, "a", t, "proven", 10)
        with self.assertRaisesRegex(ValueError, "changed target"):
            obs.observe(dict(src, target="b"), "a", t, "disproven", 10)


@unittest.skipUnless(ISSUED, "No issued membership pairs mounted")
class PaidTerms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public, receipt = map(Path, ISSUED.split(os.pathsep))
        cls.reference = json.loads(receipt.read_bytes())
        with (cls.public / "learning/execution.jsonl").open() as stream:
            cls.rows = [r for line in stream if '"member_activity"' in line
                        for r in json.loads(line)["member_activity"] if r["kind"] == "comparison"]
        cls.seen = tasks(cls.public, cls.reference, cls.rows)

    def test_receipts_include_duplicate_uses(self):
        result = verify_physical(self.reference, self.seen)
        self.assertEqual(len(self.rows), len(self.reference["bindings"]))
        self.assertGreater(len(self.rows), len(self.seen))
        self.assertGreater(result["terms_count_guards"], 0)
        self.assertLess(result["terms_count_guards"], len(self.seen))

    def test_count_operands_are_paid_and_rebound(self):
        audit = PaidConditions()
        tasks(self.public, self.reference, self.rows, conditions=audit)
        stat = audit.summary()
        self.assertGreater(stat["covered"], 0)
        self.assertEqual(stat["covered"] + stat["other"], len(self.rows))
        self.assertLessEqual(len(stat["paired"]), stat["bindings"])
        for q in stat["paired"]:
            for mode, r in q["readers"].items():
                row = self.rows[r["ordinal"]-1]
                self.assertEqual(row["input"]["scope"], list(q["scope"]))
                self.assertEqual(row["order"], r["command"])
                self.assertEqual(audit.terms[row["input"]["term"]], (q["d"], q["pigment"], mode))

    def test_lost_or_rebound_task(self):
        changed = dict(self.reference, bindings=self.reference["bindings"][1:])
        with self.assertRaises(ValueError):
            tasks(self.public, changed, self.rows)
        for field in ("job", "signature_hash", "library_hash"):
            with self.assertRaises(ValueError):
                member_dictionary(self.public, dict(self.reference, **{field: "bad"}), [])

    def test_corrupt_original_truth(self):
        item = deepcopy(self.rows[0])
        item["direct"]["result"]["verdict"] = "unknown"
        with self.assertRaises(ValueError):
            tasks(self.public, self.reference, [item, *self.rows[1:]])

    def test_repeated_route_proof_and_charge(self):
        label = next(iter(self.seen))
        for path, value in ((["first"], self.reference["terms"][label]["first"]),
                            (["pull", "work", "handler", "examined"], -1),
                            (["direct", "compile_ns"], False),
                            (["direct", "result", "witness"], "witness-"+"0"*64),
                            (["pull", "result", "verdict"], "unknown"),
                            (["pull", "work", "handler", "deliveries"], True)):
            sample = deepcopy(self.reference["repeated"][label])
            changed = dict(self.reference, repeated={**self.reference["repeated"], label: sample})
            node = sample
            for key in path[:-1]:
                node = node[key]
            node[path[-1]] = value
            with self.assertRaises(ValueError):
                verify_physical(changed, self.seen)
