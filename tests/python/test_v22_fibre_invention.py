import unittest

from tests.bench.v22_fibre_invention import Graph, induce, interpret, solve, target


def images(*words):
    return tuple(bytes(v) for v in zip(*(tuple(map(int,w)) for w in words),strict=True))


class InventedDiagram(unittest.TestCase):
    def setUp(self):
        self.a=Graph(images("0110","1001"))
        self.b=Graph(images("0110","2332"))
        self.c=Graph(images("0011","1100"))
        self.d=Graph(images("0011","2233"))

    def test_binary_relation_forced_by_unary_ambiguity(self):
        active=[(self.a,True),(self.c,False)]
        base=solve(active)
        self.assertEqual(base,[1,"0011",True,False])
        active += [(self.b,False),(self.d,True)]
        one=solve(active,base,limit=1)
        self.assertIsNone(interpret(one,self.a)[0])
        self.assertIsNone(interpret(one,self.b)[0])
        revised=solve(active,base)
        self.assertEqual([interpret(revised,g)[0] for g,_ in active],[True,False,False,True])
        self.assertEqual(self.a.shapes(1),self.b.shapes(1))
        self.assertNotEqual(self.a.shapes(2),self.b.shapes(2))
        self.assertEqual(revised[2][0],2)
        self.assertEqual(revised[3][0],2)
        self.assertEqual(solve(active,revised),revised)
        self.assertEqual(base,[1,"0011",True,False])

    def test_permute_palette_and_positions_without_changing_binding(self):
        a=Graph(images("4334","3443"))
        for k in (1,2):
            self.assertEqual(self.a.shapes(k),a.shapes(k))
        self.assertEqual(self.a.scope(),a.scope())
        self.assertRaises(ValueError,Graph,(b"",b"\0",b"\0",b"\0"))
        self.assertRaises(ValueError,Graph,(b"\0",)*3)
        self.assertRaises(ValueError,self.a.shapes,3)
        self.assertRaises(ValueError,interpret,[1,"011",True,False],self.c)

    def test_a_single_repeated_observation_cannot_break_a_tie(self):
        rows=[(self.a,True),(self.c,False),(self.a,False)]
        self.assertIsNone(interpret(solve(rows),self.a)[0])
        self.assertEqual(solve(rows),solve(rows+rows))
        self.assertRaises(ValueError,solve,[(self.a,None)])

    def test_task_requires_real_old_conflict_and_independent_sources(self):
        b=dict(rows=[[8,4],[8,2],[8,4]],old=[1],labels=[0,1,1],events=["a","b","c"])
        problem=target(b,self.a.frames[:3],self.a.frames[-1])
        self.assertEqual([v for g,v in problem],[0,1])
        self.assertRaises(ValueError,target,dict(b,labels=[0,1,0]),self.a.frames[:3],self.a.frames[-1])
        self.assertRaises(ValueError,target,dict(b,events=["a","b","b"]),self.a.frames[:3],self.a.frames[-1])
        source=dict(probe=problem,roots=["a","b","c"],role="p",actual=0)
        other=dict(source,roots=["d","e","f"],role="q")
        self.assertEqual(induce([source,other]),[1,"0011",True,False])
        self.assertRaises(ValueError,induce,[source,dict(other,role="p")])
        self.assertRaises(ValueError,induce,[source,dict(other,roots=["c","f"])])
        self.assertRaises(ValueError,induce,[source,dict(other,actual=2)])

    def test_compile_before_current_frame(self):
        from tests.bench.v22_fibre_invention import lower
        tree=[1,"0001",[2,"01101001",False,True],True]
        self.assertEqual(lower(tree,("011",)),tree[2])
        self.assertEqual(lower(tree,("001",)),False)
        self.assertEqual(lower(tree,("000","011")),tree)

    def test_real_teachers_and_reserved_replacement_are_distinct(self):
        import json
        from tests.bench.v22_branch_audit import RECORD,root_identity
        from tests.bench.v22_fibre_invention import invoke
        root_identity()
        records=[]
        for example in json.loads(RECORD.read_bytes())["proofs"]:
            raw=example["source"]
            graphs=target(raw["origins"],list(map(bytes.fromhex,raw["raw"])),bytes.fromhex(raw["visible"]))
            records.append(dict(probe=graphs,roots=raw["roots"],actual=raw["actual"],role=raw["role"]))
        root=induce(records[:2])
        self.assertEqual(root,[1,"0011",True,False])
        self.assertIsNone(invoke(root,records[2]["probe"])[0])
        alternate=induce([records[0],records[2]])
        self.assertNotEqual(alternate,root)
        self.assertEqual(invoke(alternate,records[2]["probe"])[0],records[2]["actual"])
