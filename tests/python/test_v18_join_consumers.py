"""Typed relation dependency and uptake arithmetic without constructing public game records."""

import unittest

from tests.bench.v14_program_process import required_count_terms, semantic_digest
from tests.bench.v18_join_consumers import binary_join_work, checked_guard_joins, join_consumption, join_coverage


def atom(name):
    return dict(kind="Call", operator=name, args=[dict(kind="Param",index=0)])


def join(a,b):
    return dict(kind="Call", operator="j", args=[a,b])


class GuardJoinCoverage(unittest.TestCase):
    def setUp(self):
        operators = self.operators = {k:dict(descriptor=dict(kind="Atom",layout=dict(phase="before",name=k)),
                                              output="r") for k in "abc"}
        operators["j"] = dict(inputs=["r","r"],output="r",descriptor=dict(kind="Join",
                               layout=dict(output=[0],shared=[[0,0]],distinct=[])))
        signature = dict(sorts=[dict(id="r",descriptor=dict(kind="relation",columns=["x"]))])
        entry = dict(definition=dict(body=join(join(atom("a"),atom("b")),atom("c"))))
        self.terms = required_count_terms(entry,operators,{},signature,kind="Join")
        self.assertFalse(required_count_terms(entry,operators,{},signature))
        self.inner = "(j (a $0) (b $0))"
        self.outer = "(j "+self.inner+" (c $0))"
        self.assertEqual(set(self.terms),{self.inner,self.outer})
        self.request = semantic_digest([["visible-frame","x","components-exact","y","before"],1,0,
                                        ["SceneBefore"],"observation",self.outer,[None]])
        self.left = dict(kind="binary_join",term=self.inner,operation="a"*64,request=self.request)
        self.right = dict(self.left,term=self.outer,operation="b"*64)

    def test_coverage(self):
        def check(*links):
            join_coverage(self.terms, links, self.request, {})
        check(self.left,self.right)
        check(dict(self.right,kind="three_join"))
        for links in ((),(self.right,), (self.left,self.left,self.right),
                      (self.left,dict(self.right,operation=None)),
                      (self.left,dict(self.right,request="other")),
                      (self.left,dict(self.right,term="(c $0)")),
                      (dict(self.left,kind="three_join"),self.right)):
            with self.assertRaises(ValueError):
                check(*links)

    def test_unpriced_scope(self):
        reads = [dict(link, kind="unpriced",operation=None) for link in (self.left,self.right)]
        tables = {k:{(i,) for i in range(1025)} for k in "abc"}
        def validate(view="y",before="x",program=self.outer):
            checked_guard_joins(reads,self.terms,self.operators,{},tables,view,before,program,None)
        validate()
        self.assertEqual(binary_join_work(tables["a"],tables["b"],[]),2*1025*(1025+1))
        for rows in tables.values():
            rows.remove((1024,))
        self.assertEqual(binary_join_work(tables["a"],tables["b"],[(0,0)]),4096)
        with self.assertRaisesRegex(ValueError,"mandatory operation"):
            validate()
        for rows in tables.values():
            rows.add((1024,))
        for mutation in [dict(view="z"),dict(before="b"),dict(program=self.inner)]:
            with self.assertRaises(ValueError):
                validate(**mutation)

    def test_two_ports_one_delivery_and_separate_adoptions(self):
        common = ("t","three_join","op")
        reads = {("q","d","c",1,*common), ("q","d","c",2,*common),
                 ("p","d","c",1,*common), ("r","d","c",1,*common),
                 ("s","d","c",1,"u","unpriced",None)}
        totals, outputs = join_consumption(reads, {"q","p"}, {"q":"refuted","r":"supported"})
        self.assertEqual(outputs,{("three_join","op")})
        self.assertEqual(totals,dict(three_join_read=4,three_join_deliveries=1,three_join_adopted=3,
                                     three_join_refuted=2,three_join_unresolved=1,unpriced_terms=1))

    def test_folded_typed_program(self):
        from tests.bench.v14_numeric_process import digest, term_text
        from tests.bench.v18_join_consumers import guard_program

        material = ["operator-v1",["SceneBefore"],"r",[0],"relation-operators-v1",
                    dict(kind="Atom",layout=dict(name="a",phase="before"))]
        name = "op_"+digest(material)
        op = dict(symbol=name,inputs=material[1],output="r",read_rule=[0],
                  semantic_version=material[4],descriptor=material[5])
        body = atom(name)
        meanings = digest([digest(material)])
        ref = "lib_"+digest([["SceneBefore"],"r",term_text(body),meanings])
        entry = dict(stable_id=ref,definition=dict(temporary_name="fn_0",body=body,parameter_sorts=["SceneBefore"],
                     result_sort="r",dependencies=[],semantic_digest=meanings))
        packet = dict(signature=dict(operators=[op]))
        original = dict(program=term_text(body,["$0"]),entry=entry)
        def check(text, entries):
            row = dict(join_reads=[self.left],guard_program=dict(program=text,entries=entries))
            return guard_program(row,packet,original)[0]
        folded = f"({ref} $0)"
        self.assertEqual(check(folded,[entry]),folded)
        frozen = dict(program=folded,entries=[entry])
        with self.assertRaisesRegex(ValueError,"carrier"):
            guard_program(dict(guard_program=frozen,join_reads=[self.left]),packet,original,version=2)
        revised = dict(entry["definition"],temporary_name="fn_13")
        self.assertEqual(check(folded,[dict(entry,definition=revised)]),folded)
        for change in (dict(temporary_name="lib_13"),dict(body=atom("other")),dict(result_sort="other"),
                       dict(dependencies=["parent"]),dict(semantic_digest="other")):
            with self.assertRaises(ValueError):
                check(folded,[dict(entry,definition=dict(revised,**change))])
        for text, entries in ((folded,[]),(folded,[entry,entry]),(folded,[dict(entry,definition={})]),
                              (f"({ref} $1)",[entry]),(f"({ref} $0 $0)",[entry])):
            with self.assertRaises(ValueError):
                check(text, entries)

    def test_work_identity_binds_ordered_roots_and_initial_definitions(self):
        from tests.bench.check_relation_input import relation_work_identity

        expressions = ["(a $0)", "(a $1)", "(b $0)", "(b $1)"]
        entries = [dict(stable_id="y"),dict(stable_id="x")]
        def work(programs, width=2, definitions=entries):
            return relation_work_identity("c",programs,width,definitions)
        expected = "relation-work-"+semantic_digest(["c",expressions[::2],["x","y"]])
        self.assertEqual(work(expressions),expected)
        self.assertEqual(work(expressions,definitions=entries[::-1]),expected)
        self.assertNotEqual(work(expressions[2:]+expressions[:2]),expected)
        self.assertNotEqual(work(expressions,definitions=entries[:1]),expected)
        for width in (0,True,3):
            with self.assertRaises(ValueError):
                work(expressions,width)
