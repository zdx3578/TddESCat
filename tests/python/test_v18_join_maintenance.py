"""Finite binary relation algebra with explicit left and right proof labels."""
from itertools import product
from unittest import TestCase

from tests.bench.v14_program_process import join_projection_delta, join_projection_support


class JoinMaintenanceMath(TestCase):
    def test_atomic_changes_on_both_sides(self):
        layout = dict(shared=[(0,0)], distinct=[(1,3)], output=[0])
        old = ({(0,1):"a",(0,2):"b",(1,1):"c",(1,2):"d",(2,1):"e"},
               {(0,2):"m",(0,3):"n",(1,3):"o",(2,2):"p"},("L","R"))
        new = ({(0,2):"b2",(0,4):"f",(1,1):"c",(1,2):"d",(3,1):"g"},
               {(0,3):"n2",(0,4):"q",(1,3):"o",(3,2):"r"},("L","R2"))
        changes, work, retained = join_projection_delta(new,old,layout)
        self.assertEqual(changes,dict(inserted=3,removed=3,replaced=1,carried=2,
                                      retained_outputs=1,rebuilt_outputs=2,completion_changed=True))
        self.assertEqual(retained,{(1,)})
        self.assertEqual(work["both_inputs_changed"],1)
        self.assertEqual(work["removed_outputs"],1)
        self.assertEqual(work["changed_outputs"],1)
        self.assertEqual(work["many_to_one_outputs"],2)

    def test_projection_retains_only_the_same_direct_witnesses(self):
        layout = dict(shared=[],distinct=[],output=[])
        old = ({(1,):"a"},{(2,):"b"},("L","R"))
        swapped = ({(1,):"b"},{(2,):"a"},("L","R"))
        changes, work, retained = join_projection_delta(swapped,old,layout)
        self.assertEqual(changes["replaced"],1)
        self.assertEqual(retained,set())
        self.assertEqual(work["changed_outputs"],1)
        complete = (old[0],old[1],("R","L"))
        changes, _, retained = join_projection_delta(complete,old,layout)
        self.assertTrue(changes["completion_changed"])
        self.assertEqual(retained,{()})
        empty = ({},old[1],(None,None))
        changes, work, _ = join_projection_delta(empty,complete,layout)
        self.assertEqual(changes["rebuilt_outputs"],0)
        self.assertEqual(work["removed_outputs"],1)
        self.assertEqual(changes["removed"],1)

    def test_all_small_pair_transitions(self):
        layout = dict(shared=[(1,0)],distinct=[],output=[1])
        states = []
        for a,b,c,d in product((None,"x","y"), repeat=4):
            left = {(i,0):p for i,p in enumerate((a,b)) if p}
            right = {(0,i):p for i,p in enumerate((c,d)) if p}
            paths = {(l,r):(x,y) for l,x in left.items() for r,y in right.items()}
            state = left,right,(None,None)
            self.assertEqual(join_projection_support(left,right,layout)[0],paths)
            initial, _, _ = join_projection_delta(state,None,layout)
            self.assertEqual(initial["inserted"],len(paths))
            self.assertEqual(initial["rebuilt_outputs"],int(bool(paths)))
            self.assertFalse(initial["completion_changed"])
            states.append((state,paths))
        for (old,before),(new,after) in product(states,repeat=2):
            edits, work, retained = join_projection_delta(new,old,layout)
            self.assertEqual(edits["carried"],len(before.items() & after.items()))
            self.assertEqual(edits["removed"]+edits["replaced"],len(before.items()-after.items()))
            self.assertEqual(edits["inserted"]+edits["replaced"],len(after.items()-before.items()))
            self.assertEqual(edits["retained_outputs"],int(bool(after) and before == after))
            self.assertEqual(edits["rebuilt_outputs"],int(bool(after) and before != after))
            self.assertEqual(len(retained),edits["retained_outputs"])
            self.assertEqual(work["removed_outputs"],int(bool(before) and not after))
