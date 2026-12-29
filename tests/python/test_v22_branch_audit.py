import unittest
from itertools import combinations
from random import Random

from tests.bench.v22_branch_audit import certificate, compare_witness, fingerprints, root_identity
from tests.bench.v22_branch_search import attach, closure


class IndependentClosures(unittest.TestCase):
    def test_recover_each_record_before_scoring_held_out_game(self):
        cases = root_identity()
        self.assertEqual([c["global_values"] for c in cases],[[4,9],[2],[]])
        self.assertEqual([c["actual"] for c in cases],[9,2,1])
        self.assertEqual([c["dynamic"] for c in cases],[9,2,1])
        self.assertEqual([c["matched"] for c in cases[-1]["support"]],[False,False,False])

    def test_static_and_variable_prefix_match_all_ordered_subsets(self):
        rng = Random(44)
        for _ in range(100):
            rows = [(1,0,1),(1,1,1),(1,0,0)]
            y = [2,1,1]
            frames = [bytes(rng.choices(range(3),k=3)) for _ in range(4)]
            q = (1,rng.randrange(3),rng.randrange(3))
            b = attach(rows,y,[1],frames[:3])
            direct = closure(b,q,frames[3])
            fact = certificate(rows,y,frames[:3],q,frames[3])
            compare_witness(direct,fact)
            raw = [(*r,*f) for r,f in zip(rows,frames[:3])]
            test = (*q,*frames[3])
            ans = set()
            known = set()
            for length in range(6):
                for columns in combinations(range(1,6),length):
                    def key(t):
                        return tuple(t[i] for i in columns)
                    outputs = {v for r,v in zip(raw,y) if key(r)==key(test)}
                    variants = {key(r):v for r,v in zip(raw,y)}
                    if len(outputs)==1:
                        ans |= outputs
                        if all(variants[key(r)]==v for r,v in zip(raw,y)):
                            known |= outputs
            self.assertEqual(fact["global_values"],sorted(known))
            self.assertEqual(fact["prefix_values"],sorted(ans))

    def test_reject_reversed_proof_missing_witness_and_label_injection(self):
        rows,y = [(1,0,1),(1,1,1),(1,0,0)],[2,1,1]
        q = (1,9,0)
        b = attach(rows,y,[1])
        correct = closure(b,q)
        fact = certificate(rows,y,[b""]*3,q,b"")
        compare_witness(correct,fact)
        for edited in (dict(correct,answers=[1]),dict(correct,witnesses=correct["witnesses"][:1])):
            with self.assertRaises(ValueError):
                compare_witness(edited,fact)
        correct["witnesses"][0]["collision"] = [1,2]
        with self.assertRaises(ValueError):
            compare_witness(correct,fact)

    def test_rename_equivalence_uses_no_query_answer(self):
        a = fingerprints([(1,0,3),(1,1,3),(1,0,0)],[2,1,1],(1,2,0))
        b = fingerprints([(4,4,1),(4,5,1),(4,4,6)],[3,5,5],(4,6,6))
        self.assertEqual(a,b)
        self.assertNotEqual(a,fingerprints([(1,0,3),(1,1,3),(1,0,0)],[2,1,1],(1,0,0)))
