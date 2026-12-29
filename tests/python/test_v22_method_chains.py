"""Destructive checks for the offline generation evidence. No solver or SDK calls."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]

from scripts.v22_generated_methods import syntax
from tests.bench.v22_method_ancestry import shape
from tests.bench.v22_method_chains import History, aggregate
from tests.bench.v22_method_public_chain import focused
from tests.python.test_v22_generated_methods import episode


def study():
    run = History(2)
    for args, (plan, paid) in episode():
        run.observe(args, plan, paid)
    return run


class MethodChains(unittest.TestCase):
    def test_rebinding_does_not_change_the_graph(self):
        self.assertEqual(shape(syntax([1, 3])), shape(syntax([5, 1])))
        self.assertNotEqual(shape(syntax([1])), shape(syntax([5, 1])))
        for bad in [syntax([1, 1]), syntax([0]), ["slot", 2], ["call", "unknown", []]]:
            self.assertRaises(ValueError, shape, bad)

    def test_member_link_and_negative_control(self):
        run = study()
        row = run.report()
        c = row["counts"]
        self.assertGreater(c["generated"], 0)
        self.assertGreater(c["rebound"], 0)
        self.assertGreater(c["direct_same"], 0)
        self.assertEqual(c.get("third", 0), 0)
        self.assertEqual(c.get("strict", 0), 0)
        self.assertEqual(c["used"], c["supported"] + c["refuted"])
        self.assertEqual(c["generated"], c["never_paid"] + c["paid_readers"])
        self.assertEqual(c["used"], sum(c.get("direct_"+k, 0) for k in ("same", "different", "absent")))
        self.assertEqual(row["witnesses"]["counterexample"]["payment"]["status"], "refuted")
        self.assertEqual(aggregate({"one": row, "two": row}, "one")["excluding"]["counts"], dict(c))
        self.assertRaises(ValueError, aggregate, {"one": row}, "foreign")

    def test_specific_failure_can_repair_a_reader_without_teaching_a_new_method(self):
        run = study()
        key = next(iter(run.proofs.failures.values()))["id"]
        match = focused(run, key)
        self.assertTrue(match["failures"])
        self.assertEqual(match["claims"], {})
        self.assertFalse(match["revised_method"])
        self.assertEqual(match["descendants"], [])
        self.assertRaises(ValueError, focused, run, "altered")

    def test_same_event_different_member_cannot_teach(self):
        state = study().proofs
        witness = next(r for r in state.readers.values() if r.get("failure"))
        damaged = deepcopy(witness)
        damaged["members"] = [-1]
        self.assertRaises(ValueError, state.resolve_failure, damaged, -1)
        for field, value in (("ports", [7]), ("events", ["lost"]), ("purpose", "other")):
            damaged = deepcopy(witness)
            damaged[field] = value
            self.assertRaises(ValueError, state.resolve_failure, damaged, damaged["members"][0])

    def test_modified_source_or_publication_fails(self):
        for mode in ("realization", "claim", "call"):
            run = History(2)
            for args, (plan, paid) in episode():
                if mode == "realization" and paid["repairs"]:
                    paid["repairs"][0]["program"] = syntax([99])
                elif mode == "claim" and paid["publications"]:
                    paid["publications"][0]["demonstrations"].reverse()
                elif mode == "call" and paid["uses"]:
                    paid["uses"][0]["actual"] = -17
                else:
                    run.observe(args, plan, paid)
                    continue
                self.assertRaises(ValueError, run.observe, args, plan, paid)
                break
            else:
                self.fail("no test case for "+mode)

    def test_missing_teacher_is_rejected(self):
        run = study()
        row = next(r for r in run.proofs.readers.values() if r["method"])
        run.proofs.claims.clear()
        self.assertRaises(ValueError, run.proofs.explain, row["id"])


if __name__ == "__main__":
    unittest.main()
