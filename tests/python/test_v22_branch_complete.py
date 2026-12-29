import unittest
from itertools import product

from tests.bench.v22_branch_search import Binding, evaluate
from tests.bench.v22_branch_complete import learn, compile_table, predict, adjust, plan, summarize, MODES, filter_count


class ConditionalClosure(unittest.TestCase):
    def test_unusual_first_missing_other_pure_and_disagreement(self):
        b=Binding(((9,2,5),(9,2,9),(9,3,5)),(1,0,0),(b"",)*3,(1,2))
        table=compile_table(b)
        self.assertEqual(predict(table,(9,3,9),b"",1),(0,(1,)))
        self.assertEqual(predict(table,(9,3,-1),b"",2),(0,(2,1)))
        self.assertEqual(predict(table,(9,7,5),b"",1),(None,(1,2)))
        self.assertEqual(predict(table,(7,2,5),b"",2),(None,()))
        split=Binding(b.rows,(1,0,2),b.raw,b.fields)
        self.assertEqual(predict(compile_table(split),(9,3,9),b"",2),(None,(2,1)))

    def test_per_order_minimality_on_every_partial_binary_grid(self):
        values=tuple(product((0,1),repeat=2))
        for labels in product((None,0,1,2),repeat=4):
            if all(v is None for v in labels):
                continue
            row=tuple((3,x,z) for (x,z),y in zip(values,labels) if y is not None)
            b=Binding(row,tuple(y for y in labels if y is not None),(b"",)*len(row),(1,2))
            table=compile_table(b)
            expected={}
            for a,c in product((-1,0,1,2),repeat=2):
                closure={evaluate(b,(3,a,c),p,b"") for p in ((1,2),(-1,2),(2,1),(-2,1))}-{None}
                expected[a,c]=next(iter(closure)) if len(closure)==1 else None
            for q in expected:
                for initial in (1,2):
                    result,read=predict(table,(3,*q),b"",initial)
                    others={v for r,v in expected.items() if q[initial-1]==r[initial-1]}
                    self.assertEqual(result,expected[q],(q,b,initial))
                    self.assertEqual(len(read),1 if len(others)==1 else 2,(q,b,initial))

    def test_neither_unseen_address_nor_current_label_enters_order(self):
        b=Binding(((0,8),(0,8),(0,4)),(3,2,3),(b"\x03",b"\x04",b"\x04"),(1,-1))
        table=compile_table(b)
        self.assertEqual(predict(table,(0,0),b"\x03",2),(3,(-1,)))
        self.assertEqual(predict(table,(0,0),b"",2),(None,(-1,1)))
        self.assertRaises(ValueError,predict,table,(0,0),b"",3)
        self.assertEqual(adjust(table,2,(-1,),(0,0),b""),2)
        self.assertEqual(adjust(table,2,(-1,1),(0,4),b"\x04"),1)
        self.assertEqual(plan(table,"learned",2),2)

    def test_source_recovers_order_without_seeing_third_task(self):
        self.assertEqual(learn(),2)

    def test_largest_speed_and_coverage_contributors_may_differ(self):
        def one(price,answers):
            work={m:dict(reads=price if m=="local" else 1) for m in MODES}
            return dict(counts=dict(extra_correct=answers),work=work,tasks=1)
        summary=summarize(dict(prefix=one(99,99),first=one(8,2),second=one(3,5)))
        self.assertEqual(summary["omitted"],"first")
        self.assertEqual(summary["extra_omitted"],"second")
        self.assertEqual(summary["without_extra_game"]["counts"]["extra_correct"],2)

    def test_unsplit_third_row_prevents_premature_binding(self):
        data=([(1,0)]*3,[0,1,1],[1],[b"\0\0\0", b"\0\1\1", b"\0\0\1"])
        work=filter_count([data])
        self.assertEqual(work["pruned"],dict(tried=3,screen=3,skipped=1,tables=2,accepted=1,visits=6))
        self.assertEqual(work["original"]["tables"],3)
        self.assertEqual(work["candidate_reads"],8)
