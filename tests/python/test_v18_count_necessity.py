"""Finite proof algebra only. No environment or operation receipts are used."""
from itertools import combinations, product
import unittest

from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_program_process import (
    count_delivery, count_method_program, count_necessity, count_operand_patterns, count_projection_program,
    count_support_model, derived_count_keys, reconstructed_count_state, required_count_terms,
)


class CountNecessity(unittest.TestCase):
    def test_independent_count_ranges_follow_both_consumers(self):
        def call(name,*args):
            return dict(kind="Call",operator=name,args=list(args))
        def op(kind,widths,out,**layout):
            return dict(descriptor=dict(kind=kind,layout=layout),inputs=widths,output=out)
        arg = dict(kind="Param",index=0)
        counted = call("count",call("source",arg),call("domain",arg))
        entry = dict(definition=dict(body=call("either",call("one",counted),call("two",counted))))
        ops = {"source":op("Atom",["SceneBefore"],2),"domain":op("Atom",["SceneBefore"],1),
               "count":op("CountDistinct",[2,1],2,groups=[0],distinct=[1]),
               "one":op("SelectEqual",[2],2,left=1,value=1),"two":op("SelectEqual",[2],2,left=1,value=2),
               "either":op("Union",[2,2],2)}
        signature = dict(sorts=[dict(id=w,descriptor=dict(kind="relation",columns=["Integer"]*w)) for w in (1,2)])
        terms = required_count_terms(entry,ops,{},signature)
        term, = terms.values()
        self.assertEqual(term["whole"],"[null,null]")
        self.assertEqual(term["ranges"],{"[null,1]","[null,2]"})
        join = dict(kind="Join",layout=dict(output=[2,1],shared=[[0,0]]))
        self.assertEqual(count_operand_patterns(join,[2,1],[9,1]),[[9,1],[9]])
        # A selected count never prunes its own source or its domain.
        self.assertEqual(count_operand_patterns(ops["count"]["descriptor"],[2,1],[9,1]),[[None,None],[None]])

    def test_group_proof_dependency_partition(self):
        def state(row, domain, source_complete, domain_complete):
            # Two permanent groups and one optional empty group. A domain
            # completion never occurs among the parents of a row proof.
            rows = {(5,1):"fixed"}
            if row:
                rows[(5,0)] = row
            proofs = {(0,):"first", (1,):"second"}
            if domain:
                proofs[(2,)] = domain
            outputs = {g:(proof,source_complete,rows.get((5,*g))) for g,proof in proofs.items()}
            return dict(rows=rows,groups=[1],domain=proofs,outputs=outputs,available=True,
                        completion=dict(input=source_complete,domain=domain_complete))

        choices = [state(*values) for values in product(range(3),range(3),range(2),range(2))]
        for current in choices:
            self.assertEqual(count_delivery(current)["rebuilt"],len(current["domain"]))
            for previous in choices:
                result = count_delivery(current,previous)
                old, new = previous["outputs"], current["outputs"]
                common = old.keys() & new.keys()
                self.assertEqual(result["carried"], sum(old[g] == new[g] for g in common))
                self.assertEqual(result["rebuilt"] + result["carried"],len(new))
                self.assertEqual(result["domain_inserted"],len(new.keys()-old.keys()))
                self.assertEqual(result["domain_removed"],len(old.keys()-new.keys()))
                self.assertEqual(result["domain_replaced"],sum(old[g][0] != new[g][0] for g in common))
                for name in ("input","domain"):
                    self.assertIs(result[name+"_completion_changed"],
                                  previous["completion"][name] != current["completion"][name])
        changed = dict(choices[0],outputs={**choices[0]["outputs"],(0,):"lost"})
        self.assertFalse(count_delivery(dict(changed,available=False))["available"])
        with self.assertRaisesRegex(ValueError,"original proof"):
            count_delivery(changed,choices[0])

    def test_recoverable_generated_state(self):
        headers = [["Integer","before"]]*4
        program_ids = ["2248c0b9964323a2e479251c727c7b29cf61750b8b79ae2c6f2d07c167fe7458",
                       "414ff1b25377d544d119814201b642197563ea9b6dc02f462b61fdcf9c628669"]
        states = ["22c7a0405bfb149c9d789523a207c2c222a72a3c57bfcef5713c34b845fb854b",
                  "42d6a2e3b7e9c2e2f4940420a9727fd4b96b1b610a7b118730bba0fa285ee0e4"]
        for indexed in (False,True):
            rows = {(g,x,z,g+10):str(x%2) for g,x,z in product(range(2),range(8),range(1+indexed))}
            classes = [[[g],[[[x],[str(x%2)]*(1+indexed)] for x in range(8)]] for g in range(2)]
            derived = derived_count_keys(rows,4,[0],[1])
            encoding = derived["layout"]
            self.assertEqual(encoding["indexed"], indexed)
            self.assertEqual(encoding["determinant"], [0])
            self.assertLess(derived["encoded"], derived["original"])
            self.assertEqual(derived,derived_count_keys(list(reversed(rows)),4,[0],[1]))
            program = count_method_program(headers,headers[:1],dict(groups=[0],distinct=[1]),"keyed_witnesses",None,encoding)
            self.assertEqual(program_ids[indexed],program["ref"])
            self.assertEqual(states[indexed],reconstructed_count_state(rows,classes,encoding))
            with self.assertRaisesRegex(ValueError,"functional"):
                reconstructed_count_state(rows,classes,dict(encoding,determinant=[]))
            if indexed:
                with self.assertRaisesRegex(ValueError,"merged"):
                    reconstructed_count_state(rows,classes,dict(encoding,retained=[0,1]))
        self.assertEqual(derived_count_keys([(0,0,x,y) for x,y in product(range(2),repeat=2)],
                                            4,[0],[1])["status"],"all_columns")

    def test_projection_requires_alternatives(self):
        rows = [(0,0,3),(0,1,3),(1,0,3)]
        synthesis = derived_count_keys(rows,2,[0],[],identity_only=True)
        self.assertEqual(synthesis["selected"],[1])
        self.assertEqual(synthesis["proof"]["deletion"],[dict(column=1,source=[1,2])])
        program = count_projection_program("p","count","project",3,[0],synthesis["selected"])
        self.assertEqual(program["project"]["body"]["args"][2]["operator"],"aggregate_project_edits")
        self.assertEqual(derived_count_keys(rows[1:],2,[0],[],identity_only=True)["selected"],[])

    def test_future_distinctions(self):
        def views(row):
            present = [item for item in row if item]
            return bool(present), len(present), set(present), row

        for width in range(1, 4):
            proof = count_necessity(width)
            _, _, _, _, stable = count_support_model(width)
            obligations = []
            selected = set(proof["selected"])
            for left, right in combinations(product(range(3), repeat=width), 2):
                self.assertNotEqual(stable[left], stable[right])
                columns = [i for i, (a, b) in enumerate(zip(views(left), views(right), strict=True), 1) if a != b]
                obligations.append(dict(source=[list(left), list(right)], columns=columns))
                self.assertFalse(selected.isdisjoint(columns))
            self.assertEqual(proof["requirements"], len(obligations))
            self.assertEqual(proof["digest"], semantic_digest(obligations))
            self.assertEqual(selected, {3 if width == 1 else 4})
            self.assertEqual({w["column"] for w in proof["deletion"]}, selected)
            for witness in proof["deletion"]:
                obligation = next(r for r in obligations if r["source"] == witness["source"])
                self.assertEqual(selected.intersection(obligation["columns"]), {witness["column"]})
