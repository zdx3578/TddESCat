"""Bounded exhaustive oracle over partial maps and observed intersections."""
import ast
import os
import json
from contextlib import ExitStack
from tempfile import TemporaryDirectory
from itertools import combinations, product
from pathlib import Path
import unittest

from scripts import v22_path_obligations as L
from tests.bench import v22_path_controls as controls, v22_relational_process as process


def factor(xs,ys):
    if len(set(zip(xs,ys))) != len(set(xs)):
        return None
    return ys


def apply(f,g,word,x):
    for k in word:
        x = (f,g)[k].get(x)
    return x


def valid(f,g,p,q):
    result=set()
    for i in set(f)|set(g):
        a,b=apply(f,g,p,i),apply(f,g,q,i)
        if None not in (a,b):
            if a!=b:
                return None
            result.add(i)
    return result


def book(f):
    b=L.Book()
    for k,v in f.items():
        b.add(k,v,k+1)
    return b


def toy(shift):
    return dict(runs=[(a,[(a,0,0,0,a,a+shift),(a,0,1,1,a+shift,a)]) for a in (0,1)],
                feasible=(0,))


class PathTests(unittest.TestCase):
    def test_cut_rejects_hidden_uses(self):
        from tests.bench.v22_path_report import compare
        s=L.Hypotheses(factor,False)
        s.site(1)
        law=toy(0)
        q=dict(choices=(1,2),laws=[law])
        plan=dict(before="b",cmd=[1],event=1,plans={0:(q,s.freeze(q))})
        compare(plan,plan)
        with self.assertRaises(ValueError):
            compare(plan,dict(plan,event=2))
        damaged=dict(plan,plans={0:(q,s.freeze(q))})
        damaged["plans"][0][1]["ballots"][0]["votes"].append(dict(paths=["unknown"]))
        with self.assertRaises(ValueError):
            compare(plan,damaged)

    def test_process_isolation(self):
        mod=ast.parse(Path(L.__file__).read_text())
        self.assertEqual({n.module for n in ast.walk(mod) if isinstance(n,ast.ImportFrom)},
                         {"collections","hashlib","itertools"})
        self.assertEqual({a.name for n in ast.walk(mod) if isinstance(n,ast.Import) for a in n.names},
                         {"sys","json"})
        forbidden={"open","exec","eval","__import__","compile","exercised","informative"}
        self.assertFalse(forbidden.intersection(n.id for n in ast.walk(mod) if isinstance(n,ast.Name)))

    def test_all_diagrams_on_three_points(self):
        # Include every possible singleton, fixed point and wholly static table.
        nproof=0
        words=[w for i in range(3) for w in product((0,1),repeat=i)]
        for values in product(range(3),repeat=2):
            f=dict(enumerate(values))
            for targets in product(range(3),repeat=3):
                g=dict(enumerate(targets))
                d=L.diagram(book(f),[(1,book(g))],2)
                expected={}
                for a,b in combinations(words,2):
                    if set(a+b)!={0,1} or a and b and (a[:1]==b[:1] or a[-1:]==b[-1:]):
                        continue
                    loc=valid(f,g,a,b)
                    if loc and len(loc)>=2:
                        expected[a,b]=loc
                actual={law["paths"]:{x for x,_ in law["runs"]} for law in d["laws"]}
                self.assertEqual(expected,actual)
                for law in d["laws"]:
                    p,q=law["paths"]
                    allowed=[]
                    for j,choice in enumerate(d["choices"]):
                        h={**f,2:choice}
                        if valid(h,g,p,q) is not None:
                            allowed.append(j)
                        else:
                            x,y,z=law["rejected"][j]
                            self.assertEqual((y,z),(apply(h,g,p,x),apply(h,g,q,x)))
                    self.assertEqual(tuple(allowed),law["feasible"])
                    nproof+=1
                controls.compare(d,dict(unguarded=L.extend(d,range(len(d["laws"])))))
                for x in range(3):
                    r=L.diagnose(d,x)
                    for k in r["blockers"]:
                        self.assertNotIn(r["index"],L.extend(d,[k])["remaining"])
                    self.assertIn(r["index"],r["reopened"]["remaining"])
                self.assertEqual(L.diagnose(d,7)["status"],"unrepresented")
                self.assertEqual(L.diagnose(d,None)["status"],"different_support")
        self.assertGreater(nproof,50)

    def test_stationary_history_is_eligible(self):
        f={0:0,1:1}
        p=L.diagram(book(f),[(0,book(f))],2)
        self.assertTrue(p["laws"])
        self.assertTrue(all(law["runs"] for law in p["laws"]))
        self.assertIsNone(L.diagram(book(f),[],1))
        t=L.Trial(factor,True)
        t.start((1,3),[1,0,0],True)
        for i,cmd in enumerate([1,2,1,2,1],1):
            t.issue([cmd])
            with self.assertRaises(ValueError):
                t.pay(i,[9],[],False)
            t.pay(i,[cmd],[1,0,0],True)
        self.assertEqual(t.memory[1,((0,0),)][(1,)].examples,{((0,0),(0,0)):1})

    def test_paired_retraction_and_different_parents(self):
        s=L.Hypotheses(factor,True)
        good,bad=toy(1),toy(0)
        q=dict(choices=(1,2),laws=[good,bad])
        self.assertFalse(L.infer([(good,True,0)],factor))
        with self.assertRaises(ValueError):
            L.infer([(good,True,0),(bad,False,1)],lambda x,y:None)
        for j in (1,2):
            s.site(j)
            d=s.freeze(q)
            self.assertFalse(d["dropped"])
            s.settle(j*10,str(j),[(1,q,d,dict(status="eliminated",blockers=[1]))])
            self.assertTrue(s.rules)
            self.assertFalse(s.confirmed)
            d=s.freeze(q)
            self.assertEqual(d["dropped"],[1])
            s.settle(j*10+1,str(j)+"next",[(1,q,d,dict(status="eliminated",blockers=[1]))])
            self.assertTrue(s.confirmed)
        self.assertTrue(s.methods)
        s.site(3)
        d=s.freeze(q)
        self.assertEqual(d["dropped"],[1])
        s.settle(30,"z",[(1,q,d,dict(status="determined",blockers=[]))])
        self.assertFalse(s.freeze(q)["dropped"])
        self.assertTrue(any(side=="sufficient" for p,side in s.options()))
        self.assertEqual(L.direction(False,True,"necessary"),"refuted")
        self.assertEqual(L.direction(False,True,"sufficient"),"not_triggered")
        self.assertEqual(L.direction(False,None,"necessary"),"unmeasured")

    def test_native_positive_and_negative(self):
        if "TDDE_PATH_GAP" not in os.environ:
            self.skipTest("native path test requires GAP")
        with TemporaryDirectory() as d, ExitStack() as stack:
            p=process.Panel(stack,Path(os.environ["TDDE_PATH_GAP"]),Path(d),("learn",),generator=Path(L.__file__))
            tape=[(2,3),(3,0),(1,0),(1,0),(1,5),(1,2),(1,5),(3,3),(2,5),(2,2),(2,0),(3,0)]
            def v(k):
                return [int(i==k) for i in range(6)]
            p.ask("learn",op="start",shape=[1,6],data=v(0),new=True)
            local=L.Trial(factor,True)
            local.start((1,6),v(0),True)
            for i,(cmd,k) in enumerate(tape,1):
                frozen=p.ask("learn",op="issue",command=[cmd])
                self.assertEqual(frozen,json.loads(json.dumps(local.issue([cmd]))))
                for plan,decision in frozen["plans"].values():
                    controls.compare(plan,decision)
                paid=p.ask("learn",op="pay",event=i,command=[cmd],data=v(k),continuous=True)
                self.assertEqual(paid,json.loads(json.dumps(local.pay(i,[cmd],v(k),True))))
            p.close(len(tape))
            self.assertEqual({r[-1] is None for r in paid["native"]},{True,False})

    def test_single_side_can_transfer(self):
        s=L.Hypotheses(factor,True)
        law=toy(0)
        q=dict(choices=(1,2),laws=[law])
        p=next(z for z in L.predicates() if L.test(z,law))
        for j in (1,2):
            s.site(j)
            s.rules[p,"necessary"]={}
            d=s.freeze(q)
            s.settle(j,str(j),[(0,q,d,dict(status="determined",blockers=[]))])
        s.site(3)
        self.assertEqual(set(s.options()),{(p,"necessary")})
        s.site(4)
        self.assertNotIn((p,"sufficient"),s.options())

    def test_shared_ancestor_ineligible(self):
        z=dict(site=1,program=0,side="necessary",groups=["x"],id="a")
        with self.assertRaises(ValueError):
            L.method(z,dict(z,site=2,id="b"))
