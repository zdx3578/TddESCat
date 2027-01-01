import ast
from collections import Counter
from itertools import combinations, product
from pathlib import Path
import unittest

from scripts import v22_relational_learner as L


def oracle(xs, ys):
    return tuple(ys) if L.collision(xs, ys) is None else None


def fibre(i):
    return [int(i <= k < i+2) for k in range(20)]


CMD = (1, -1, -1)


def play(trial, raw, continuous=True):
    issue = trial.ask([CMD])
    ticket = trial.select(CMD)
    return issue, ticket, trial.pay(issue["event"], [raw], continuous)


class RelationalTests(unittest.TestCase):
    def test_import_boundary(self):
        tree = ast.parse(Path(L.__file__).read_text())
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(a.name for a in node.names)
            if isinstance(node, ast.ImportFrom):
                modules.add(node.module)
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, {"open", "__import__", "eval", "exec", "compile"})
        self.assertEqual(modules, {"hashlib", "sys", "json", "collections"})

    def test_every_small_fibre_diagram_and_bad_native_result(self):
        native = L.Descent(oracle)
        for bits in product(range(2), repeat=8):
            xs, ys = bits[:4], bits[4:]
            pair = native.check(xs, ys, Counter())
            self.assertEqual(pair is None, len(set(zip(xs, ys))) == len(set(xs)))
            if pair:
                i, j = pair
                self.assertEqual(xs[i], xs[j])
                self.assertNotEqual(ys[i], ys[j])
        self.assertLess(len(native.proofs), 256)
        for x, y, ans in [([1], [1], None), ([0, 0], [1, 2], (1, 2)), ([1], [1], (2,))]:
            with self.assertRaises(ValueError):
                L.Descent(lambda a, b: ans).check(x, y, Counter())

    def test_native_blocks_expand_the_whole_table(self):
        # Check repeated, singleton and mixed fibres and a late conflict
        # whose two witnesses are far apart in the original order.
        for size in range(1, 18):
            for n in range(size+1):
                xs = list(range(size)) + list(reversed(range(n)))
                for f in (lambda v: v, lambda v: 0, lambda v: v // 3):
                    ys = list(map(f, xs))
                    native = L.Descent(oracle)
                    meter = Counter()
                    self.assertIsNone(native.check(xs, ys, meter))
                    self.assertTrue(all(1 <= len(a) <= 4 for a, _ in native.proofs))
                    self.assertEqual(meter["checked_rows"], len(xs))
                    self.assertLessEqual(meter["factor_shapes"], 10)
                    if n:
                        ys[-1] += 1
                        self.assertEqual(native.check(xs, ys, meter), (0, len(ys)-1))

    def test_incomparable_minima_against_exhaustive_sets(self):
        domain = tuple(product(range(2), repeat=2))
        rows = tuple((x, y, int(x != y)) for x, y in domain)
        columns = [i for k in range(4) for i in combinations(range(3), k)]
        for labels in product(range(2), repeat=4):
            ok = [p for p in columns if L.collision(L.project(rows, p), labels) is None]
            expected = {p for p in ok if not any(set(q) < set(p) for q in ok)}
            self.assertEqual(set(L.minimum_projections(rows, labels, Counter())[0]), expected)
        result = L.separate(rows, (0, 1, 1, 0), L.Descent(oracle), Counter())
        self.assertEqual(set(result["choices"]), {(2,), (0, 1)})

    def test_consent_with_unknown_or_disagreeing_extension(self):
        programs = L.synthesize(((0, 1), (0, 1)), (0, 1), Counter())
        self.assertEqual(len(programs), 2)
        out, unknown = L.interpret((programs,), ((2, 3),), (4,), False, Counter())
        self.assertFalse(unknown)
        self.assertEqual(len(out), 2)
        out, unknown = L.interpret((programs,), ((2, 3),), (3,), False, Counter())
        self.assertEqual(len(out), 1)
        self.assertTrue(unknown)

    def test_shared_variable_and_branch_instantiation(self):
        x = ("get", 0)
        def body(t):
            return (("add", x, ("case", ("le", x, ("lit", t)), ("lit", t), ("lit", -1))),)
        template = L.generalize(body(1), body(2))
        col = (1, 2, 3, 4, 5)
        goal = (4, 5, 6, 3, 4)
        self.assertEqual(list(L.bind(template, (col,), (goal,), Counter())), [body(3)])
        self.assertFalse(list(L.bind(template, (col,), ((5, 6, 7, 3, 4),), Counter())))
        for term in L.synthesize((col,), goal, Counter()):
            self.assertEqual(L.eval_term(term, tuple(zip(col))), goal)

    def test_reconstructible_changes_late_payment_and_reset(self):
        t = L.Trial(oracle, True)
        t.start((20,), fibre(2), True)
        with self.assertRaises(ValueError):
            t.pay(1, [fibre(3)], True)
        t.ask([CMD])
        with self.assertRaises(ValueError):
            t.select((2, -1, -1))
        t.select(CMD)
        with self.assertRaises(ValueError):
            t.pay(2, [fibre(3)], True)
        paid = t.pay(1, [fibre(4), fibre(2)], True)
        values = fibre(2)
        for row, expected in zip(paid["changes"], [fibre(4), fibre(2)], strict=True):
            for i, old, new in row:
                self.assertEqual(values[i], old)
                values[i] = new
            self.assertEqual(values, expected)
        with self.assertRaises(ValueError):
            t.pay(1, [fibre(2)], True)
        play(t, fibre(5), False)
        self.assertFalse(t.ports)

    def test_stationary_input_can_generate_and_teach(self):
        t = L.Trial(oracle, True)
        t.start((20,), fibre(3), True)
        _, _, paid = play(t, fibre(3))
        self.assertEqual(paid["settlements"]["1"]["opportunity"], "observed_output")
        self.assertNotIn("demand",paid["settlements"]["1"])
        other = (2,-1,-1)
        m = t.ask([other])
        t.select(other)
        t.pay(m["event"], [fibre(7)], True)
        issue, ticket, paid = play(t, fibre(7))
        self.assertEqual(ticket["answers"]["1"], ((7,),(8,)))
        self.assertTrue(issue["plans"])
        self.assertEqual(paid["settlements"]["1"]["state"],"synthesized")
        self.assertIn(paid["settlements"]["1"]["plan"], t.library.roots)

    def test_real_failure_and_rejected_claims(self):
        t = L.Trial(oracle, True)
        t.start((20,), fibre(1), True)
        _, _, paid = play(t, fibre(3))
        self.assertIn("demand", paid["settlements"]["1"])
        issue, ticket, paid = play(t, fibre(5))
        self.assertEqual(ticket["answers"]["1"], ((5,), (6,)))
        self.assertGreater(issue["work"]["checked_rows"], 0)
        self.assertTrue(t.library.roots)
        _, _, paid = play(t, [0]*20)
        self.assertTrue(paid["settlements"]["1"]["refuted"])
        self.assertFalse(t.library.roots)
        play(t, fibre(2))
        issue = t.ask([CMD])
        self.assertEqual(issue["offers"][0]["fibres"]["1"]["state"], "row_correspondence")

    def test_learning_only_from_disjoint_sites_and_withdrawal(self):
        for enabled in (True, False):
            t = L.Trial(oracle, enabled)
            for j in (1, 2, 3):
                t.start((20,), fibre(2), True)
                play(t, fibre(2+j))
                issue, ticket, paid = play(t, fibre(2+2*j))
                self.assertEqual(ticket["answers"]["1"], ((2+2*j,), (3+2*j,)))
                self.assertEqual(paid["settlements"]["1"]["verdict"], "right")
                self.assertEqual(issue["offers"][0]["fibres"]["1"]["state"] == "generated",
                                 enabled and j == 3)
                play(t, fibre(2+3*j), False)
            self.assertEqual(bool(t.library.active), enabled)
            if enabled:
                method = next(iter(t.library.active.values()))
                self.assertEqual(method["sources"], (1, 2))
                t.library.withdraw(method["parents"][0], t.event)
                self.assertFalse(t.library.active)
                self.assertFalse(any(r["via"] for r in t.library.roots.values()))
            else:
                self.assertFalse(t.library.methods)

    def test_all_learned_predictions_stay_separate(self):
        library = L.Library(True)
        for j in range(2):
            library.active[str(j)] = dict(sources=(1, 2), detailed=False, template=(("get", j),))
        paths, programs = library.apply(3, False, ((1,), (1,)), ((1,),), Counter(), set())
        self.assertEqual(paths, (("0",), ("1",)))
        outputs, unknown = L.interpret(programs, ((2, 3),), (4,), True, Counter())
        self.assertEqual((len(outputs), unknown), (2, False))
