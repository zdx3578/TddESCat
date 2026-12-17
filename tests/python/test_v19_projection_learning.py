import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tddesc_tools.projection_learning import (
    Problem, ReaderProgram, current_reader, generate, publish, refine_generator, validate,
)
from tddesc_tools.execution_pressure import PhaseReader, investigations


def problem(family):
    inputs = (("a", 0, "a0"), ("a", 1, "a1"), ("b", 2, "a2"), ("a", 3, "a0"))
    return Problem(family, frozenset([family]), inputs, tuple((k.upper(), i, p) for k, i, p in inputs), (0,))


class Learning(unittest.TestCase):
    def test_counterexample_changes_the_language(self):
        first, other = problem("matrix"), problem("frame")
        rule = refine_generator([first, other])
        self.assertFalse(generate(first)["reduced"])
        self.assertEqual(rule["projections"], [[1, 1], [2, 2]])
        fail = rule["failures"]
        self.assertEqual({x["output"] for x in fail}, {1, 2})
        validation = validate(rule, problem("unused"))
        self.assertTrue(validation["passed"])
        pub = publish(rule, validation)
        engine = ReaderProgram(pub)
        self.assertEqual(tuple(engine.apply(other.inputs, str.upper, generation=1)), other.answers)
        self.assertEqual(engine.stats["executions"], 2)
        engine.invalidate(["a"])
        self.assertEqual(tuple(engine.apply(other.inputs, str.upper, generation=1)), other.answers)
        self.assertEqual(engine.stats["executions"], 3)
        self.assertEqual(tuple(engine.apply(other.inputs, str.upper, generation=2)), other.answers)
        self.assertEqual(engine.stats["executions"], 5)
        broken = copy.deepcopy(pub)
        broken["rule"]["projections"][0][1] = 0
        with self.assertRaises(ValueError):
            ReaderProgram(broken)
        with self.assertRaises(ValueError):
            validate(rule, first)
        with self.assertRaises(ValueError):
            publish(rule, dict(validation, passed=False))
        with self.assertRaises(ValueError):
            refine_generator([first, Problem("other", first.ancestors, first.inputs, first.answers, first.reads)])
        with self.assertRaises(ValueError):
            engine.resolve(first.inputs[0], str.upper, generation=2, effect="grant")
        engine.revoke("counterexample")
        with self.assertRaises(ValueError):
            engine.resolve(first.inputs[0], str.upper, generation=2)

    def test_unknown_value_and_reader_are_separate(self):
        reader = current_reader()
        rows = ((None, 0, "x"), (0, 1, "x"), (None, 2, "y"))
        self.assertEqual(tuple(reader.apply(rows, lambda x:x, generation="sealed")), rows)
        self.assertEqual(reader.stats["executions"], 2)
        for val in (False, 0, (False,), (0,)):
            self.assertIs(reader.resolve((val, 1, "z"), lambda x:x, generation=1)[0], val)
        self.assertEqual(reader.stats["executions"], 6)
        reader.invalidate([(False,)])
        self.assertEqual(reader.stats["invalidations"], 1)

    def test_count_intervals_once_per_generation(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root/"learning").mkdir()
            reader = PhaseReader(root)
            path = reader.path
            start = dict(generation="a", command="c1", sequence=1, stage="startup",
                         monotonic_ns=3, previous_ns=None, calls=[], counters={})
            end = dict(start, sequence=2, stage="closed", monotonic_ns=12, previous_ns=9)
            path.write_text(json.dumps(start)+"\n"+json.dumps(end))
            self.assertEqual(reader.window(["c1"])["missing_commands"], ["c1"])
            with path.open("a") as f:
                f.write("\n")
            profile = reader.window(["c1"])
            self.assertEqual(profile["exclusive_ns"], {"startup":9})
            self.assertEqual(reader.window(["c1"]), profile)
            q = investigations(profile, [dict(aliases=10)], 5)
            self.assertEqual({c["kind"] for c in q}, {"stage", "review", "representation"})
            self.assertTrue(all(c["saved_ns"] is None for c in q))
            with path.open("a") as f:
                f.write(json.dumps(end)+"\n")
            with self.assertRaises(ValueError):
                reader.refresh()
