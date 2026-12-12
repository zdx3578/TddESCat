import unittest

from tests.bench.v14_construction_process import checked_command_cover, policy_training_columns
from tests.bench.v14_policy_evidence import checked_view_conflict, policy_history_in_scope


class PolicyDeterminationTests(unittest.TestCase):
    def test_command_cover_keeps_every_conflict_and_each_deletion_witness(self):
        rows=[[v] for v in (True,True,True,False,False,True)]
        answers=[True,False,False,True,False,True]
        domain=[[1,i,0] for i in range(1,5)]
        commands=[domain[i-1] for i in (1,2,3,3,4,1)]
        pairs=[([1,2],[1,2]),([1,3],[1,3]),([4,5],[3,4]),([2,6],[1,2]),([3,6],[1,3])]
        requirements=[dict(source=s,columns=c) for s,c in pairs]
        deletion=[dict(column=1,source=[1,2]),dict(column=3,source=[4,5])]
        cover=dict(status="covered",requirements=requirements,selected=[1,3],deletion=deletion,unresolved=[])
        history=dict(domain=domain,cover=cover)
        proof=dict(version=2,history=history)
        self.assertTrue(policy_history_in_scope(proof,domain[1]))
        self.assertFalse(policy_history_in_scope(proof,[1,99,0]))
        self.assertFalse(policy_history_in_scope(proof,None))
        self.assertTrue(policy_history_in_scope(dict(version=1),[1,99,0]))
        self.assertEqual(checked_command_cover(rows,answers,commands,history),[(1,1,0),(1,3,0)])
        for changes in (dict(selected=[1,2,3,4]),dict(deletion=deletion[:1]),dict(requirements=requirements[:-1])):
            with self.assertRaisesRegex(ValueError, "command cover"):
                checked_command_cover(rows,answers,commands,dict(history,cover=dict(cover,**changes)))
        commands[4]=commands[3]
        requirements[2]["columns"]=[]
        blocked=dict(cover,status="unseparated",selected=[],deletion=[],unresolved=[[4,5]])
        self.assertIsNone(checked_command_cover(rows,answers,commands,dict(domain=domain[:-1],cover=blocked)))

    def test_pair_uses_original_indices_and_opposite_labels(self):
        rows=[[True],[False],[True]]
        answers=[True,False,False]
        pair=dict(status="insufficient",left=1,right=3)
        self.assertEqual(checked_view_conflict(rows,answers,pair),(0,2))
        for invalid in [dict(pair,left=0),dict(pair,left=True),dict(pair,right=2),
                        dict(pair,right=1),dict(status="determined")]:
            with self.assertRaises(ValueError):
                checked_view_conflict(rows,answers,invalid)
        self.assertIsNone(checked_view_conflict(rows[:2],answers[:2],dict(status="determined")))

    def test_partial_atoms_are_not_false_and_constant_atoms_do_not_separate(self):
        view=dict(objects=[1,2],seeds=[[1],[2]],attributes=["a","b"],rows=["?1","01"],concepts=[])
        rec=dict(view=view,atoms={"a":dict(kind="a"),"b":dict(kind="b")})
        rows,answers,vocabulary=policy_training_columns(rec)
        self.assertEqual((rows,vocabulary),([[],[]],[]))
        pair=dict(status="insufficient",left=2,right=1)
        self.assertEqual(checked_view_conflict(rows,answers,pair),(1,0))
        with self.assertRaises(ValueError):
            checked_view_conflict([[None],[False]],answers,pair)


if __name__=="__main__":
    unittest.main()
