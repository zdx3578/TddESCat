"""A transferred program must be induced by real contradictions, not a named client."""
from itertools import combinations
import unittest

from tests.bench.v22_branch_search import (
    Work, attach, closure, evaluate, forecast, generalize, instantiate, recover, teach, transport,
)


def sample(reverse=False):
    # Prior key 1 used to say 6 on value 0. Row 3 refutes it.
    rows = ((4, 0, 3), (4, 1, 3), (4, 0, 7))
    labels = (6, 5, 5)
    q = (4, 1, 9) if reverse else (4, 8, 7)
    return attach(rows, labels, (1,)), q


class BranchSearch(unittest.TestCase):
    def test_order_and_early_return_are_forced_by_evidence(self):
        b, x = sample()
        c, y = sample(True)
        self.assertEqual(teach(b, x, 5), {(2, 1)})
        self.assertEqual(teach(c, y, 5), {(1, 2)})
        for p in ((-1, 2), (-2, 1), (1, 2)):
            self.assertIsNone(evaluate(b, x, p))
        self.assertEqual(evaluate(b, x, (2, 1)), 5)
        self.assertEqual(evaluate(b, (9, 8, 7), (2, 1)), None)
        for r, z in zip(b.rows, b.labels):
            self.assertEqual(evaluate(b, r, (2, 1)), z)
        self.assertFalse(teach(c, y, 6))
        self.assertFalse(teach(c, c.rows[0], 6))

    def test_no_source_overlap_invention_or_imputation(self):
        b, x = sample()
        a = dict(allowed=teach(b, x, 5), roots=["s","s2"], role="A")
        self.assertIsNone(generalize([a]))
        self.assertIsNone(generalize([a, dict(a, role="B")]))
        self.assertIsNone(generalize([a, dict(a, roots=["r"])]))
        self.assertIsNone(generalize([a, dict(a, role="B", roots=["r"], allowed={(1,2)})]))
        g = generalize([a, dict(a, role="B", roots=["r"])])
        self.assertEqual(g, (2, 1))
        self.assertIsNone(attach(((4, 0, 0), (4, 1, 0), (4, 0, -1)), (6, 5, 5), (1,)))

    def test_target_binding_regenerated_without_chosen_port(self):
        m = Work()
        b = attach(((0, 9, 1, 2), (0, 9, 2, 2), (0, 9, 2, 6)), (8, 3, 8), (2,), meter=m)
        self.assertEqual(b.fields, (2, 3))
        self.assertEqual(evaluate(b, (0, 0, 6, 6), (2, 1), meter=m), 8)
        self.assertEqual(m.reads, 1)
        self.assertEqual(m.tried, 2)
        self.assertIsNone(attach(b.rows, b.labels, (2,3)))
        self.assertIsNone(attach(b.rows, b.labels, (2,2)))
        d = attach(((0, 1), (0, 2), (0, 2)), (8, 3, 8), (1,),
                   [b"ab", b"ab", b"ac"])
        self.assertEqual(d.fields, (1, -2))
        self.assertEqual(evaluate(d, (0, 6), (2, 1), b"xc"), 8)
        self.assertIsNone(evaluate(d, (0, 6), (2, 1)))

    def test_whole_global_projection_closure(self):
        b, x = sample()
        result = closure(b, x)
        self.assertEqual(result["answers"], [])
        self.assertTrue(all(r["collision"] for r in result["witnesses"]))
        u = attach(b.rows, b.labels, (1,), [b"ad", b"ac", b"bc"])
        self.assertEqual(closure(u, x, b"bc")["answers"], [5])
        self.assertEqual(closure(u, x, b"bc", retain=True)["answers"], [])
        self.assertFalse(closure(u, (7, *x[1:]), b"bc")["witnesses"])

    def test_witnesses_match_exhaustive_projection_including_unknowns(self):
        from random import Random
        rnd = Random(47)
        checked = 0
        for _ in range(150):
            rows = [(3, j % 2, *(rnd.choice((-1,0,1)) for _ in range(4))) for j in range(3)]
            b = attach(rows, (3,9,9), (1,))
            if b is None:
                continue
            q = (3, *(rnd.choice((-1,0,1)) for _ in range(5)))
            y = set()
            for k in range(6):
                for ports in combinations(range(1, 6), k):
                    def key(r):
                        return tuple(r[i] for i in ports)
                    pairs = {key(r):v for r,v in zip(rows, b.labels)}
                    if all(-1 not in key(r) and pairs[key(r)] == v for r,v in zip(rows, b.labels)) and key(q) in pairs:
                        y.add(pairs[key(q)])
            self.assertEqual(closure(b, q)["answers"], sorted(y))
            checked += 1
        self.assertGreater(checked, 25)

    def test_failed_order_can_change_structure_and_bind_on_fresh_evidence(self):
        rows = ((1,0,3,8), (1,1,3,7), (1,0,4,7))
        b = attach(rows, (6,5,5), (1,))
        x = (1,1,4,8)
        self.assertEqual(evaluate(b, x, (2,1)), 5)
        r = recover(b, [(x,b"",6)])
        self.assertIsNotNone(r)
        self.assertEqual(len(r["program"]), 3)
        amended = instantiate(b,r["shape"])
        self.assertEqual(evaluate(amended,x,r["program"]), 6)
        # Another domain, another extra slot, new alphabet.
        c = attach(((2,4,3,9,1), (2,6,3,9,4), (2,4,8,9,4)), (42,25,25), (1,))
        changed = instantiate(c,r["shape"])
        self.assertEqual(changed.fields[-1],4)
        self.assertEqual(evaluate(changed,(2,6,8,9,1),r["program"]),42)
        self.assertIsNone(recover(b, [(x,b"",6), (x,b"",5)]))
        self.assertIsNone(instantiate(sample()[0],r["shape"]))

    def test_counterexample_can_induce_transport_across_a_rectangle(self):
        b, _ = sample()
        q = (4,1,7)
        self.assertEqual(evaluate(b,q,(2,1)),5)
        self.assertEqual(transport(b,q,b"",1),6)
        self.assertEqual(transport(b,q,b"",2),6)
        r = recover(b,[(q,b"",6)],parent=(2,1))
        self.assertEqual(r["transport"],1)
        self.assertEqual(forecast(b,q,b"",r)[0],6)
        # No aligned action pair in this fibre.
        self.assertIsNone(transport(b,(4,8,7),b"",1))
        self.assertEqual(forecast(b,(4,8,7),b"",r)[0],5)
        c=attach(((9,3,7),(9,1,7),(9,3,4)),(25,10,10),(1,))
        self.assertEqual(forecast(c,(9,1,4),b"",r)[0],25)
        for row,y in zip(c.rows,c.labels):
            self.assertEqual(forecast(c,row,b"",r)[0],y)

    def test_no_completion_when_multiple_images_or_colliding_maps(self):
        b = attach(((0,1,1),(0,2,1),(0,1,2)),(1,2,3),(1,))
        self.assertIsNone(transport(b,(0,2,2),b"",1))
        c = attach(((0,1,1),(0,2,1),(0,1,2),(0,2,2),(0,1,3)),(1,2,4,2,1),(1,))
        self.assertIsNone(transport(c,(0,2,3),b"",1))
        self.assertIsNone(transport(c,(0,2,-1),b"",1))
        self.assertIsNone(transport(c,(0,2,3),b"",0))
