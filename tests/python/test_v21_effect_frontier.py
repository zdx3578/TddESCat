"""Compare the factored minimum-difference search to independent joins."""
from itertools import permutations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from scripts.v21_dimension_program import Catalog, encode
from scripts.v21_dimension_store import Library
from scripts.v21_effect_frontier import Frontier, describe, readers


def exhaust(table, query, choices):
    ties = {}
    used = {k: v for k, v in query.items() if v is not None}
    for label in choices:
        row = table[label]
        if any(row.get(k) is None for k in used):
            continue
        difference = frozenset(k for k, v in used.items() if encode(v) != encode(row[k]))
        ties.setdefault(difference, set()).add(label)
    return {k: labels for k, labels in ties.items() if not any(other < k for other in ties)}


def expanded(index, groups):
    return {frozenset(g.different): set(index.witnesses(g.records)) for g in groups}


class OrderTests(unittest.TestCase):
    def test_ties_rebind_and_retire(self):
        index = Frontier()
        rows = {1: dict(x=0, y=1, z=2), 2: dict(x=1, y=1, z=3),
                3: dict(x=1, y=2, z=2), 4: dict(x=1, y=2, z=2)}
        for label, row in rows.items():
            index.put(label, row)
        for order in permutations("xyz"):
            query = {k: rows[1][k] for k in order}
            actual = expanded(index, index.query(query, eligible=~1))
            self.assertEqual(actual, exhaust(rows, query, [2, 3, 4]))
            self.assertEqual(len(actual), 2)
        index.put(2, dict(x=1, y=1, z=2))
        self.assertEqual(expanded(index, index.at(1)), {frozenset("x"): {2}})
        index.discard(2)
        self.assertEqual(expanded(index, index.at(1)), {frozenset("xy"): {3, 4}})
        self.assertEqual(index.matching("z", 3), 0)
        with self.assertRaises(ValueError):
            index.query(dict(z=None))

    def test_against_all_pairs(self):
        rand = Random(31)
        table, index = {}, Frontier()
        for i in range(112):
            table[i] = {k: rand.choice([False, 0, 1, True, None, [1, 2], "0"]) for k in "abcdef"}
            index.put(i, table[i])
        for n in range(1, 7):
            for i in range(18):
                query = {k: table[i][k] for k in "abcdef"[:n]}
                if not any(v is not None for v in query.values()):
                    continue
                mask = rand.getrandbits(len(table))
                groups = index.query(query, eligible=mask)
                self.assertEqual(expanded(index, groups), exhaust(table, query, index.witnesses(mask)))
        self.assertLess(index.work["classes"], index.work["complete"])


class MaterializationTests(unittest.TestCase):
    def test_visibility_and_unseen_binding(self):
        c = Catalog()
        past, computed = readers(c, settled=True)
        proposed, predicted = readers(c, settled=False)
        trial = dict(offset=[-6, 3], members=[[0, 0], [0, 1], [2, 1]])
        values = describe(c, predicted, trial, settled=False)
        self.assertEqual(values, dict(direction=[-2, 1], stride=3, size=3, along=5, across=5))
        self.assertEqual(values, describe(c, computed, trial, settled=True))
        self.assertEqual(Catalog.restore(c.export()).export(), c.export())
        with self.assertRaises(ValueError):
            describe(c, computed, trial, settled=False)
        with self.assertRaises(ValueError):
            c.combine("color_math", "relative_offset", past["content"], proposed["content"])
        relative = c.combine("member_offset", "relative_offset", past["offset"], proposed["offset"])
        binding = c.bind(dict(settled_offset=[2, 3], proposed_offset=[-1, 1]))
        self.assertEqual(binding.get(relative).value, [3, 2])
        with self.assertRaises(ValueError):
            binding.get(relative, "predict", "before")
        pos = c.combine("trajectory", "position_delta", past["origin"], proposed["origin"])
        self.assertEqual(c.bind(dict(settled_origin=[3, 4], proposed_origin=[2, 6])).get(pos).value, [1, -2])
        with self.assertRaises(ValueError):
            describe(c, predicted, dict(offset=[0, 1], members=[[0, 0], [0, 0]]), settled=False)

    def test_add_projection_withdraw_restore_and_reopen(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name)/"readers.db"
        index = Frontier()
        with Library(path) as library:
            c = library.catalog
            inputs, derived = readers(c, settled=True)
            library.publish()
            run = library.run("prefix", {"adapter": 1})
            refs = []
            for i, delta in enumerate(([1, 0], [2, 0], [0, 2], [0, 0], None)):
                src = library.source(run, str(i), i, {"prefix": i})
                refs.append(src)
                ev = c.bind(dict(settled_offset=delta, settled_members=[[0, 0], [1, 0]],
                                 settled_content=int(i == 1)))
                for k in ("offset", "members", "content"):
                    ev.get(inputs[k])
                library.record(src, "window", i, ev)
            self.assertEqual(library.verify(), 15)
            coarse = (inputs["content"],)
            index.refresh(library, coarse)
            self.assertEqual(index.witnesses(index.at(1)[0].records), (3, 4, 5))
            library.revise(refs[1], True, "partial retraction")
            self.assertEqual(library.backfill([derived["along"]], [2]), {derived["direction"]: 1,
                                                                       derived["along"]: 1})
            self.assertEqual(library.verify(), 17)
            news = library.backfill(derived.values())
            self.assertEqual(sum(news.values()), 23)
            self.assertEqual(library.backfill(derived.values()), {})
            fine = coarse + (derived["direction"],)
            self.assertEqual(index.refresh(library, fine)["live"], 2)
            self.assertEqual(index.witnesses(index.at(1)[0].records), (3,))
            library.revise(refs[1], False, "restored")
            self.assertEqual(index.refresh(library, fine)["added"], 1)
            self.assertEqual(len(index.at(1)), 2)
            self.assertEqual(library.verify(), 40)
            with self.assertRaises(ValueError):
                list(library.vectors(fine, purpose="predict", phase="before"))
        with Library(path, readonly=True) as library:
            self.assertEqual(library.verify(), 40)
            snapshot = dict(library.vectors(fine))
            self.assertEqual(set(snapshot), {1, 2, 3})
            for b in snapshot:
                self.assertEqual(expanded(index, index.at(b)), exhaust(snapshot, snapshot[b], set(snapshot)-{b}))
            index.refresh(library, coarse)
            self.assertEqual(index.witnesses(index.at(1)[0].records), (3, 4, 5))


if __name__ == "__main__":
    unittest.main()
