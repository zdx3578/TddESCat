from copy import deepcopy
from itertools import combinations
import unittest

from scripts.v14_public_validation import minimal_distinction_cover
from scripts.v21_cover_modifiers import experiments, fit, inputs, program, specialize, verify_arms
from tests.bench.v14_computation_process import digest


def sample(name, columns):
    return dict(id=name, source=name, columns=columns, groups=[name, "before-" + name],
                answer=digest(minimal_distinction_cover([columns], [name])))


class CoverModifiers(unittest.TestCase):
    def test_same_inputs_and_two_successive_edits(self):
        rows = [sample("a", [1, 3]), sample("b", [3, 5, 8])]
        self.assertEqual(fit(program(), rows, ["a"])["status"], "insufficient_roots")
        self.assertEqual(fit(program(), rows[:1]*4, [])["status"], "insufficient_roots")
        first = fit(program(), rows, [])
        self.assertEqual(first["next"], program(["first"]))
        self.assertEqual(first["work"], 6)
        self.assertEqual([t["accepted"] for t in experiments(program(), rows[0])], [False, True, False])
        second = fit(first["next"], rows, [])
        self.assertEqual(second["next"], program(["first", "only"]))
        self.assertEqual(fit(second["next"], rows, [])["status"], "no_extension")
        self.assertEqual(fit(program(), [sample("a", [5]), sample("b", [2])], [])["next"], program(["only"]))
        for size in range(2, 8):
            for x in combinations(range(1, 8), size):
                for code in (first["next"], second["next"]):
                    edit = specialize(code, [x])
                    self.assertEqual(edit["retained"], minimal_distinction_cover([x], ["q"])["selected"][0])
                    self.assertEqual(edit["emit"], code == second["next"])
        for domain in ([], [[]], [[1]], [[1, 1]], [[2, 1]], [[1, 2], [2, 3]]):
            self.assertIsNone(specialize(second["next"], domain))
        for forged in (program(["last"]), dict(first["next"], definition="changed")):
            with self.assertRaises(ValueError):
                specialize(forged, [[1, 3]])

    def test_reconstruction_keeps_the_original_source_and_rejects_a_missing_cost(self):
        strategy = dict(before="z", event="q", group="g", prior_group="h")
        task = dict(cohort="c", strategies=[strategy])
        answer = minimal_distinction_cover([[3, 4]], ["q"])
        execution = dict(generator=dict(definition="parent"), calls=[dict(answer=answer)])
        menu = dict(problems=[task], methods=[dict(cohort="c", audit=dict(execution=execution))])
        target, = inputs(menu, "parent")
        a, b = program(), program(["first"])
        old = dict(modifier=a["definition"], answer=digest(answer), edit=None, solves=1, supplied=2,
                   allocated=10, elapsed_ns=11)
        new = dict(old, modifier=b["definition"], supplied=1, edit=specialize(b, [target["columns"]]))
        report = dict(status="reduced", target=target, arms=[old, new, deepcopy(old)])
        verify_arms(a, b, target, report)
        for change in (lambda x: x[0].pop("allocated"), lambda x: x[0].update(elapsed_ns=True),
                       lambda x: x[1].update(supplied=0), lambda x: x[1]["edit"].update(retained=4),
                       lambda x: x[2].update(answer="other")):
            altered = deepcopy(report)
            change(altered["arms"])
            with self.assertRaises((ValueError, KeyError)):
                verify_arms(a, b, target, altered)
        with self.assertRaises(ValueError):
            inputs(menu, "replaced")
        strategy["prior_group"] = None
        self.assertEqual(inputs(menu, "parent"), [])
        strategy["prior_group"] = "h"
        answer["requirements"][0]["source"] = "forged"
        with self.assertRaises(ValueError):
            inputs(menu, "parent")

    def test_keeping_an_unresolved_input_differs_from_erasing_the_requirement(self):
        rows = [sample("a", []), sample("b", [])]
        self.assertEqual(fit(program(version=1), rows, [])["status"], "no_extension")
        model = fit(program(), rows, [])
        self.assertEqual(model["next"], program(["unresolved"]))
        self.assertEqual([x["accepted"] for x in model["roots"][0]["trials"]], [False, True])
        self.assertIsNone(specialize(model["next"], [[1]]))
        self.assertIsNone(specialize(model["next"], []))
        self.assertIsNone(specialize(model["next"], [[], []]))
        self.assertEqual(specialize(model["next"], [[]]),
                         dict(emit=True, retained=None, original=0, modifier=model["next"]["definition"]))
        for bad in (program(["unresolved"]*2), program(["unresolved"], version=1)):
            with self.assertRaises(ValueError):
                specialize(bad, [[]])
