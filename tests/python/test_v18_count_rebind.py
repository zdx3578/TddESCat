"""Finite row partitions only. No SDK records or runtime cost samples."""
from itertools import product
from unittest import TestCase

from tests.bench.v14_program_process import count_method_program, derived_count_keys, key, reconstructed_count_state
from tests.bench.v18_query_costs import (
    count_frame_proofs, count_rebind_eligibility, count_topology, count_topology_digest, rebound_count_state,
)


class CountRebindMath(TestCase):
    layout = dict(groups=[0],distinct=[1])

    def test_partition_commitments_match_typed_initializers(self):
        # Same finite integer domains as tests/julia/v18_count_rebind.jl.
        indexed = [(g,x,z,g+7) for g,x,z in product(range(2),range(4),range(2))]
        constant = [(g,x,1) for g,x in product(range(2),range(4))]
        for rows,digest in (
                (indexed,"683942da2b60eb1b2307c93189e53316346e55a4f96c2b5b468086588bbf283b"),
                (constant,"ea87308ebe7c1291cdc8468d371ba14adf2b0401b9dd426248229e71fcb407a1")):
            columns = [["Integer","before"]]*len(rows[0])
            encoding = derived_count_keys(rows,len(columns),[0],[1])["layout"]
            method = count_method_program(columns,columns[:1],self.layout,"keyed_witnesses",None,encoding)
            topology = count_topology(sorted(rows,key=key),self.layout,encoding)
            self.assertEqual(count_topology_digest(method["ref"],topology),digest)

    def test_all_alternatives_and_zero_groups_use_current_values(self):
        for copies in (1,2):
            old = [(g,x,z,g+10) for g,x,z in product(range(2),range(8),range(copies))]
            encoding = derived_count_keys(old,4,[0],[1])["layout"]
            topology = count_topology(sorted(reversed(old),key=key),self.layout,encoding)
            self.assertEqual(len(topology[0]),16)
            self.assertEqual(len(topology[1]),2)
            rows = {(g+3,x,z+4,h+1):str(x%2) for g,x,z,h in old}
            expected = [[[g],[[[x],[str(x%2)]*copies] for x in range(8)]] for g in (3,4)]
            domain = {(3,),(4,),(9,)}
            state, values = rebound_count_state(rows,domain,self.layout,encoding,topology)
            self.assertEqual(state,reconstructed_count_state(rows,expected,encoding))
            self.assertEqual(values,{(3,8),(4,8),(9,0)})
            replaced = dict(rows)
            replaced[max(rows)] = "different"
            changed, values = rebound_count_state(replaced,{(3,),(4,)},self.layout,encoding,topology)
            self.assertNotEqual(state,changed)
            self.assertEqual(values,{(3,8),(4,8)})
            with self.assertRaisesRegex(ValueError,"domain"):
                rebound_count_state(rows,{(3,)},self.layout,encoding,topology)

    def test_position_order_constant_decoder_and_partition_changes(self):
        rows = {(g,x,4):str(x) for g,x in product((2,10),range(3))}
        encoding = derived_count_keys(rows,3,[0],[1])["layout"]
        self.assertEqual(encoding["determinant"],[])
        topology = count_topology(sorted(rows,key=key),self.layout,encoding)
        self.assertEqual(topology,([[1],[2],[3],[4],[5],[6]],[[1,2,3,4,5,6]]))
        domain = {(2,),(10,)}
        cases = [([[1],[3],[2],[4],[5],[6]],topology[1]), (topology[0],[[1,2,3],[4,5,6]]),
                 (topology[0],[[1,2,2,4,5,6]]), (topology[0][:-1],topology[1])]
        for broken in cases:
            with self.assertRaisesRegex(ValueError,"topology"):
                rebound_count_state(rows,domain,self.layout,encoding,broken)
        changed = dict(rows)
        changed[(2,0,5)] = changed.pop((2,0,4))
        with self.assertRaisesRegex(ValueError,"functional"):
            rebound_count_state(changed,domain,self.layout,encoding,topology)
        with self.assertRaisesRegex(ValueError,"multiplicity"):
            reconstructed_count_state(rows,[],encoding,bound_decoder={():((4,),5)})

    def test_interleaved_roles_use_canonical_positions(self):
        rows = [(x,g,x+3,g) for x,g in product((2,10),range(2))]
        self.assertEqual(sorted(rows,key=key)[0],(10,0,13,0))
        layout = dict(groups=[1],distinct=[3])
        supports, entries = count_topology(sorted(rows,key=key),layout,dict(determinant=[0]))
        self.assertEqual(supports,[[1,3],[2,4]])
        self.assertEqual(entries,[[1,2],[3,4]])

    def test_missing_or_revoked_origin_cannot_ride_another_proof(self):
        count_frame_proofs([(True,[1]),(True,[1])],1)
        for proof in ((False,[1]),(True,[]),(True,[0]),(True,[0,1]),(1,[1])):
            with self.assertRaisesRegex(ValueError,"live proof"):
                count_frame_proofs([(True,[1]),proof],1)

    def test_same_frame_updates_and_oversize_trials_stay_separate(self):
        for status,reusable,change,n in product(("cold","changed","reused"),(False,True),(None,0),(4094,4095)):
            check, attempt = count_rebind_eligibility(status,reusable,change,n,2)
            self.assertEqual(check,(status,n) == ("reused",4094))
            self.assertEqual(attempt,(status,reusable,change,n) == ("reused",False,None,4094))
