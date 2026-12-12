import unittest

from tests.bench.v14_construction_process import policy_training_columns
from tests.bench.v14_policy_evidence import checked_view_conflict


class PolicyDeterminationTests(unittest.TestCase):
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
