"""A held-out session can supply all readings but no training labels."""
import copy
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.v21_dimension_program import encode, identify
from scripts.v21_rebound_actions import (Measures, Rebound, Transport, bind, candidates, evidence,
                                         learned_roles, ports, rotate)
from tests.bench.v21_rebound_check import expand, score
from tests.bench.v21_rebound_compile import NATIVE, executable, independent
from tests.bench.v21_rebound_conditions import conditions
from tests.bench.v21_rebound_control import tables
from tests.bench.v21_rebound_gaps import original
from tests.bench.v21_rebound_history import sign
from tests.bench.v21_rebound_protect import protective_rules
from tests.bench.v21_rebound_sources import read_training
from tests.bench.v21_state_cuts import StateCuts

A, B = (1, -1, -1), (4, -1, -1)
MENU = (1, 4)
GUARD = dict(when={"experienced": False}, proof="proof", witnesses=[(4, "test-b", 11)])


def table():
    pairs = [(0, 1, 1), (1, 0, 3)]
    answer = dict(image=[0, 1], classes=[1, 2], inverse=[(0, 1), (1, 0)])
    witnesses = {pairs[0]: {"one": [(2, "one-a", 2)]}, pairs[1]: {"two": [(3, "two-b", 5)]}}
    return executable("new", pairs, answer, witnesses)


def screen(*cells):
    result = bytearray([11]*25)
    for k in cells:
        result[k] = 2
    return bytes(result)


class Rebinding(unittest.TestCase):
    def setUp(self):
        self.start = screen(0, 2)
        self.image = screen(1, 3)
        self.role, = learned_roles(self.start, self.image, 5, 3, A)
        self.rules = table()
        self.model = Rebound("new", self.rules, [GUARD])
        self.model.settle(3, A, MENU, self.start, 5, True, self.image)

    def test_axis_and_disconnected_members(self):
        self.assertEqual(self.role, Transport((1, 3), (1, 0), 2, 11, 3, A, 4))
        self.assertEqual(rotate((1, 2), -1), (2, -1))
        p = bind(self.role, MENU, B, self.image, 5, 1)
        self.assertTrue(p.agrees(screen(6, 8)))
        self.assertFalse(p.agrees(screen(6)))
        self.assertEqual(list(evidence([self.role], MENU, B, self.image, 5, screen(6, 8), Measures()))[1][2],
                         True)

    def test_bounds_holes_and_wrong_menu(self):
        for role, menu, cmd, inp, turn in (
                (replace(self.role, members=(4,)), MENU, B, screen(4), 0),
                (self.role, MENU, B, self.image, 3),
                (self.role, MENU, B, screen(1), 1),
                (self.role, MENU, B, screen(1, 3, 6), 1),
                (self.role, (4,), B, self.image, 1),
                (self.role, (1, 6), (6, -1, -1), self.image, 1),
                (self.role, (1, 6), (6, 0, 0), self.image, 1),
                (self.role, MENU, (4, 1, 2), self.image, 1)):
            self.assertIsNone(bind(role, menu, cmd, inp, 5, turn))
        with self.assertRaises(ValueError):
            ports([1, 1])
        with self.assertRaises(ValueError):
            learned_roles(self.start, self.image[:-1], 5, 3, A)
        self.assertFalse(learned_roles(self.start, screen(1, 4), 5, 3, A))

    def test_symmetrical_conflict_and_hold(self):
        self.assertEqual(ports((7, 4, 6, 1)), MENU)
        self.assertFalse(self.model.decisions(MENU, B, self.image, 5, {1: 4}))
        self.assertFalse(self.model.decisions(MENU, B, self.image, 5, {}, protected=True))
        chosen, = self.model.decisions(MENU, B, self.image, 5, {1: 11})
        self.assertEqual(chosen["guard"], GUARD)
        left = Transport((0,), (1, 0), 2, 11, 1, A, 2)
        right = Transport((2,), (-1, 0), 3, 11, 1, A, 2)
        for seq in ([left, right], [right, left]):
            self.assertFalse(candidates(seq, MENU, B, bytes([2, 11, 3]), 3, {}, {(0, 1): 0}))

    def test_time_isolation_and_partial_veto(self):
        broad = dict(GUARD, when={"continues": False})
        model = Rebound("new", self.rules, [broad])
        model.settle(3, A, MENU, self.start, 5, True, self.image)
        chosen = model.decisions(MENU, B, self.image, 5, {})
        model.settle(4, B, MENU, self.image, 5, True, self.start, chosen)
        model.settle(5, A, MENU, self.start, 5, True, self.image)
        veto, = model.decisions(MENU, B, self.image, 5, {})
        self.assertIsNone(veto["guard"])
        self.assertEqual(veto["conflicts"], [4])
        model.settle(6, (7, -1, -1), MENU, self.image, 5, False, self.image)
        self.assertFalse(model.decisions(MENU, B, self.image, 5, {}))
        model.settle(7, A, MENU, self.start, 5, True, self.image)
        next_choice, = model.decisions(MENU, B, self.image, 5, {})
        self.assertTrue(next_choice["features"]["experienced"])
        self.assertFalse(next_choice["features"]["observed_here"])
        self.assertFalse(next_choice["conflicts"])

    def test_sources_and_parameters_are_bound(self):
        for error in ("self", "corrupt", "out_of_domain", "duplicate", "guard"):
            rules, guard = copy.deepcopy(self.rules), copy.deepcopy(GUARD)
            if error == "self":
                rules[0]["sources"][0] = (2, "new-other", 8)
            if error in ("out_of_domain", "corrupt"):
                rules[0]["bindings"]["quarter_turns"] = 12
            if error in ("self", "out_of_domain"):
                rules[0]["id"] = identify({k: v for k, v in rules[0].items() if k != "id"})
            if error == "duplicate":
                rules.append(rules[0])
            if error == "guard":
                guard["witnesses"].append((2, "new-foo", 3))
            with self.assertRaises(ValueError):
                Rebound("new", rules, [guard])

    def test_independent_reconstruction_and_tamper(self):
        before = SimpleNamespace(image=self.image, width=5, menu=MENU)
        row, _ = sign(4, B, self.model, before, {}, False)
        item, = json.loads(encode(row))["extensions"]
        params = (self.rules[0], (3, A, self.start), self.image, 5, MENU, B)
        self.assertEqual(expand(item, *params), {(1, 11), (3, 11), (6, 2), (8, 2)})
        item["proposal"][0][1] += 1
        with self.assertRaises(ValueError):
            expand(item, *params)
        counter = score(set(), set(), {(1, 3)})
        self.assertEqual((counter["new_false_empty"], counter["lost"], counter["new_wrong"]), (1, 0, 1))

    def test_input_layout_and_phase(self):
        prior = SimpleNamespace(height=2, width=3, image=b"abcdef")
        ticket = dict(game="new-a", number=3, command=B, screen=b"adbecf".hex(),
                      ticket={"forecast": dict(edits=[[0, 1, 1, 101, 4], [1, 1, 1, 101, 44]], expects_empty=False)})
        self.assertEqual(original(iter([ticket]), "new-a", 3, B, prior), ({4: 4}, False))
        for key, x in (("number", 2), ("command", A), ("screen", prior.image.hex())):
            with self.assertRaises(ValueError):
                original(iter([ticket | {key: x}]), "new-a", 3, B, prior)

    def test_no_open_of_any_held_out_build(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            manifest = dict(definitions=Measures().catalog.export(),
                            sources=[dict(game="new-"+build, stream=k) for k, build in enumerate(("a", "b"))])
            (d/"manifest.json").write_text(encode(manifest))
            self.assertFalse(list(read_training(d, "new")))
            with self.assertRaises(ValueError):
                list(read_training(d, "new-a"))

    def test_different_binding_rejects_even_same_fold(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            actions = dict(folds={"new": dict(programs=self.rules)})
            conditions = dict(parameters=identify(actions), folds={"new": dict(guards=[])})
            (d/"guards").write_text(encode(conditions))
            self.rules[0]["sources"].clear()
            (d/"actions").write_text(encode(actions))
            with self.assertRaises(ValueError):
                tables(d/"actions", d/"guards")

    def test_native_relation_rejects_bad_equalizer_and_wrong_quotient(self):
        atoms = [(0, 1, 1), (1, 0, 3)]
        self.assertEqual(independent(atoms, "arrows 2 2 2 1 2 1 2 2 1 1 2 1 2")["inverse"], [(0, 1), (1, 0)])
        for response in ("arrows 2 2 2 1 2 1 2 1 2 1 2 1 2", "arrows 2 2 2 1 2 1 2 2 1 1 2 1 1",
                         "arrows 2 2 2 1 2 1 2 2 1 1 2 1 2 3"):
            with self.assertRaises(ValueError):
                independent(atoms, response)


GAP, ROOTS = os.getenv("V21_HISTORY_GAP"), os.getenv("V21_HISTORY_ROOTS")


@unittest.skipUnless(GAP and ROOTS, "native GAP required")
class IndependentCertificates(unittest.TestCase):
    def test_real_quotient_rejects_two_simultaneous_explanations(self):
        atoms = [(0, 1, 1), (0, 1, 3), (1, 0, 1), (1, 0, 3), (2, 2, 0), (3, 2, 1)]
        request = " ".join(str(int(k)+1) for a in atoms for k in a)+"\n0\n"
        proc = subprocess.run([GAP, "-l", ROOTS, "-b", "-q", "-r", "-A", "--quitonbreak", NATIVE],
                              input=request, check=True, text=True, capture_output=True)
        lines = proc.stdout.splitlines()
        self.assertEqual(lines[-1], "done")
        proof = independent(atoms, lines[1])
        self.assertEqual(len(proof["image"]), 5)
        support = {a: {"s": [(2, "s-a", 4)], "t": [(5, "t-b", 5)]} for a in atoms}
        one, = executable("new", atoms, proof, support)
        self.assertEqual(one["bindings"], {"old_port": 2, "new_port": 2, "quarter_turns": 0})
        support[atoms[4]].pop("t")
        self.assertFalse(executable("new", atoms, proof, support))

    def test_native_split_excludes_formerly_correct_examples(self):
        def sample(i, a, b, ok, protected):
            return dict(source=(i, "source-"+str(i), 3), reads={"a": a, "b": b}, success=ok, protected=protected)
        rows = [sample(1, False, True, True, False), sample(2, True, True, False, True),
                sample(3, False, False, False, False), sample(4, False, True, True, False)]
        with TemporaryDirectory() as tmp, StateCuts(Path(GAP), ROOTS, Path(tmp)/"solver.log") as solver:
            cache, diagrams = {}, {}
            initial, _ = conditions(rows, solver, cache, diagrams)
            self.assertEqual(initial[0]["when"], {"a": False, "b": True})
            result, _ = protective_rules(rows, solver, cache, diagrams)
            self.assertEqual(result[0]["when"], {"a": False})
            self.assertEqual(solver.measure["verified"], 2)
            self.assertFalse(conditions(rows+[sample(5, False, True, False, False)], solver, cache, diagrams)[0])


if __name__ == "__main__":
    unittest.main()
