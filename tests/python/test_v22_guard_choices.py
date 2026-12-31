import unittest
from copy import deepcopy
from itertools import product

from scripts.v22_guard_choices import choices, conflicts, refine_trial
from scripts.v22_operational import digest
from scripts.v22_revision_trials import compare_alternatives
from tests.bench.v22_guard_forks import inspect_arm, schedule


def probe(x, values, aliases=None):
    alternatives = [dict(key=[j], answer=y) for j, y in enumerate(values, 1)]
    groups = aliases or [[j] for j in range(1, len(values)+1)]
    status = "disagreement" if {1, 2} <= set(values) else "outside_image" if None in values else "defined"
    guard = dict(aliases=groups, alternatives=alternatives, status=status, depth=1, slots=[1, 2],
                 basis=(1, 2), ops=list("abcd"), omitted=[])
    return dict(command=(6, x, 2), purpose="moves", outside=[], guard=guard, guaranteed=int(status == "disagreement"))


def pair():
    return [probe(1, [2, 1, None, 1]), probe(2, [2, 1, 1, 2])]


def trial(calls):
    model = dict(id="m", slots=[1, 2], predictions=calls, evidence=dict(ref="support"))
    c = calls[0]
    problem = digest(["anchor", "m", c["command"]])
    sources = ["a", "b"]
    binding = digest(["b", problem, model["slots"], sources, model["evidence"], c])
    x = dict(id="m", problem=problem, binding=binding, command=c["command"], kind="moves",
             guaranteed=1, sources=sources)
    return x, [model], "anchor", "b"


class GuardChoices(unittest.TestCase):
    def test_unknown_permitted_in_both_outcomes(self):
        calls = pair()
        report = choices(calls)
        first, second = report["ranking"]
        self.assertEqual(report["preferred"], [(6, 2, 2)])
        self.assertLess(second["worst"], first["worst"])
        self.assertTrue(all(3 in o["survivors"] for o in first["outcomes"]))
        self.assertEqual(conflicts([(1, 1), (2, 2), (None, None)]), (1, 2))

    def test_masks_match_the_actual_column_numbers(self):
        a = probe(1, [2, 1, None], [[1, 2], [3], [4]])
        b = probe(2, [2, 1, 1, None])
        s = choices([a, b])
        self.assertEqual([g["masks"] for g in s["classes"]], [[1], [2], [4], [8]])
        self.assertEqual(s["before"], (3, 2))
        self.assertEqual(s["preferred"], s["menu"])
        b["guard"]["aliases"] = [[2], [1], [3], [4]]
        self.assertEqual(choices([a, b])["classes"][0]["answers"], (2, 1))
        b["guard"]["aliases"] = [[2], [2], [3], [4]]
        with self.assertRaisesRegex(ValueError, "alias"):
            choices([a, b])

    def test_scope_and_incomplete_work(self):
        a, b = pair()
        for k, v in (("slots", [1, 3]), ("ops", list("bacd")), ("omitted", [2]),
                     ("status", "limited"), ("depth", 3)):
            self.assertIsNone(choices([a, dict(b, guard=dict(b["guard"], **{k: v}))]))
        self.assertIsNone(choices([a, dict(b, purpose="displacement")]))
        self.assertIsNone(choices([a, dict(b, outside=[1])]))
        self.assertIsNone(choices([a, probe(2, [1, 2])]))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            choices([a, a])
        with self.assertRaisesRegex(ValueError, "binary key"):
            choices([a, probe(2, [1, 2, True, None])])

    def test_full_command_bound_and_withdrawn(self):
        calls = pair()
        args = trial(calls)
        x = args[0]
        improved = refine_trial(*args, set())
        self.assertEqual(improved["command"], (6, 2, 2))
        self.assertEqual(improved["problem"], digest(["anchor", "m", (6, 2, 2)]))
        self.assertNotEqual(improved["binding"], x["binding"])
        self.assertEqual(improved["sources"], x["sources"])
        self.assertNotIn("choice", x)
        for ref in (improved["binding"], improved["problem"], x["binding"], x["problem"], x["id"]):
            self.assertIs(refine_trial(*args, {ref}), x)
        self.assertIsNone(refine_trial(None, [], "anchor", "b", ()))
        calls[1]["composition"] = dict(unrelated=True)
        self.assertEqual(improved, refine_trial(*args, set()))
        for step, cost in zip(((0, 0), (3, 0)), improved["choice"]["branches"], strict=True):
            self.assertEqual(compare_alternatives(improved, calls[1], dict(actual=step))["residual"], cost)
        self.assertNotIn("residual", compare_alternatives(improved, calls[1], dict(actual=None)))

    def test_exact_completions_of_all_two_column_menus(self):
        for rows in product(list(product((1, 2, None), repeat=2)), repeat=3):
            possible = any(all(all(a is None or a == b for a, b in zip(row, candidate, strict=True))
                               for row in rows) for candidate in product((1, 2), repeat=2))
            self.assertEqual(conflicts(rows) == (0, 0), possible)

    def test_alias_copies_and_shared_probe(self):
        e = dict(game="example", prefix="same", model="m", seed={}, origin=(1, 2), guards=[], score=choices(pair()))
        data = schedule([e, deepcopy(e), dict(e, model="other")])
        self.assertEqual((data["unique"], len(data["tests"]), len(data["cases"])), (2, 2, 2))
        self.assertEqual(data["cases"][0]["copies"], [1])
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            schedule([e, dict(e, origin=(2, 2))])

    def test_prefix_divergence_skips_probe_and_rejects_trailing_exchange(self):
        arm = dict(command=[6, 1, 2])
        reply = dict(action_input=dict(id=0, data={}), full_reset=True)
        lines = [dict(seal="s", arm=arm, game="g"), dict(sent=[0, -1, -1], time_ns=2),
                 dict(response=reply, time_ns=3)]
        prefix = [dict(action=[0, -1, -1], response=dict(reply, full_reset=False))]
        def read(entries):
            return inspect_arm(iter(entries), arm, "g", prefix, "s", 1, 5)
        self.assertEqual(read(lines)[0]["status"], "divergent")
        with self.assertRaisesRegex(ValueError, "trailing"):
            read(lines+[{}])
        lines[1]["time_ns"] = 4
        with self.assertRaisesRegex(ValueError, "crossed"):
            read(lines)
