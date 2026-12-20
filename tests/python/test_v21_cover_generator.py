import copy
import json
import os
import unittest
from pathlib import Path

from scripts.v19_method_order import checked_generator, generator_body


class CoverGeneratorTest(unittest.TestCase):
    @unittest.skipUnless(os.getenv("TDDE_GENERATOR_CASES"), "Julia generator receipts")
    def test_replay_and_forgery(self):
        fixture = json.loads(Path(os.environ["TDDE_GENERATOR_CASES"]).read_bytes())
        problem = fixture["problem"]
        expected = generator_body("shared_minima")
        checked_generator(problem, fixture["standard"]["audit"], generator_body())
        checked_generator(problem, fixture["short"]["audit"], dict(
            expected, comparisons=["different"], quantifiers=["all"], recoveries=["requirement"]))
        audit = fixture["compact"]["audit"]
        checked_generator(problem, audit, expected)
        with self.assertRaises(ValueError):
            checked_generator(problem, audit, generator_body())
        for label in ("source", "recovery", "hit"):
            altered = copy.deepcopy(audit)
            call = altered["execution"]["calls"][-1]
            if label == "source":
                call["answer"]["deletion"][0]["source"] = "second"
            elif label == "recovery":
                call["recovery"][0] = 2
            else:
                call["hit"] = not call["hit"]
            with self.assertRaises(ValueError):
                checked_generator(problem, altered, expected)
        stop = fixture["stopped"]["audit"]
        checked_generator(problem, stop, expected, 4)
        stop["execution"]["interrupted"]["row"] = 1
        with self.assertRaises(ValueError):
            checked_generator(problem, stop, expected, 4)
