"""Finite component, patch and history algebra. No recorded game events."""
from itertools import product
from unittest import TestCase

from scripts.v18_rebound_index import (
    ReboundIndex, Step, compatible_groups, complete_ports, footprint, group_key, removed_roles, scope_of, spans,
)
from tests.bench.v14_numeric_process import components


class ReboundIndexMath(TestCase):
    def test_exact_spans_never_bridge_a_protected_cell(self):
        rows = list(product(range(2),repeat=3))
        for before, after, covered in product(rows,repeat=3):
            protected = {(x,0) for x,v in enumerate(covered) if v}
            runs = spans([before],[after],protected)
            cells = [(x,y,a,b) for y,left,right,a,b in runs for x in range(left,right+1)]
            self.assertEqual(cells,[(i,0,a,b) for i,(a,b) in enumerate(zip(before,after))
                                    if not covered[i] and a != b])
            self.assertTrue(all(p[2]+1 != q[1] or p[3:] != q[3:] for p,q in zip(runs,runs[1:])))
        self.assertEqual(footprint([[(1,1,4)]]),{(1,1),(1,0),(1,2),(0,1),(2,1)})

    def test_click_needs_a_unique_complete_support(self):
        groups = set(components([[4,4,0,4,4]]))
        left = group_key([(0,0,4),(1,0,4)])
        self.assertTrue(compatible_groups(groups,[left],None))
        self.assertFalse(compatible_groups(groups,[left],left))
        self.assertTrue(compatible_groups(set(components([[4,4,0,3,3]])),[left],left))
        self.assertFalse(compatible_groups(groups,[group_key([(0,0,4)])],None))
        self.assertIsNone(group_key([(0,0,4),(1,0,0)]))
        self.assertIsNone(group_key([]))

    def test_final_writer_and_first_missing_phase(self):
        target = [[2,0,3]]
        roles = set(components(target))
        parts = [dict(family=family,before=[(0,0,1)],after=[(0,0,2)],changed=[(0,0)])
                 for family in ("count","pigment","translation")]
        parts.append(dict(family="translation",before=[(2,0,3)],after=[(2,0,3)],changed=[]))
        ports = list(complete_ports(parts,roles,[]))
        self.assertEqual(ports,[2,3,4])
        latest = {group_key(parts[i-1]["after"]):i for i in ports}
        self.assertEqual(sorted(latest.values()),[3,4])
        self.assertEqual(list(complete_ports(parts,roles,[(0,0)])),[4])
        self.assertEqual(list(complete_ports(parts,set(components([[2,2,3]])),[])),[4])
        mask = [[0,0,3]]
        self.assertEqual([(i,s) for _,i,s in removed_roles(latest,[mask,target],(1,3),False)],[(1,"unknown")])
        self.assertEqual([(i,s) for _,i,s in removed_roles(latest,[target,mask],(1,3),False)],[(2,"destroyed")])
        self.assertEqual([s for _,_,s in removed_roles(latest,[target],(1,3),True)],["scope_ended"]*2)

    def test_only_matching_history_consumes_the_pending_trial(self):
        # Abstract one-based indices and precomputed equivalence labels.
        # No response lookup is needed for the finite history comparison.
        index = ReboundIndex()
        def step(previous, action, rebound=False):
            return Step("", "", previous, (action,), "s", (1,2),False,rebound)
        index.rows.extend([step(0,1),step(1,2),step(0,1)])
        index.receipts.update({1:"left",3:"right"})
        scopes = {"s":dict(width=1,receipts=True)}
        self.assertEqual(scope_of(dict(scopes,t=dict(width=2)),"s","t"),(2,True))
        bucket, address = ((1,2),(1,)), ("s",(2,))
        index.pending[address] = 2
        index.active[bucket][address] = ()
        index._close(step(3,2),scopes,None)
        index._close(step(1,2,True),scopes,None)
        self.assertIn(address,index.pending)
        self.assertIn(bucket,index.active)
        index._close(step(1,2),scopes,None)
        self.assertFalse(index.pending)
        self.assertFalse(index.active)
        index.pending[address] = 2
        index._close(step(3,2),{},None)
        self.assertFalse(index.pending)
