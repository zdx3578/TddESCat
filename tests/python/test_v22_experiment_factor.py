"""穷举小域并破坏投影证书，严禁用多数地址、未配对坐标或未知答案补票。"""
from copy import deepcopy
from itertools import combinations, product
from io import StringIO
import json
from unittest import TestCase

from tests.bench import v22_experiment_factor as factor


def brute(target, columns):
    allowed, fits = set(), False
    for size in range(len(columns)+1):
        for subset in combinations(columns, size):
            table = {}
            for i, value in enumerate(target):
                key = tuple(col[i] for col in subset)
                if table.setdefault(key, value) != value:
                    break
            else:
                fits = True
                key = tuple(col[-1] for col in subset)
                if key in table:
                    allowed.add(table[key])
    return fits, allowed


class ProjectedValue(TestCase):
    def test_support_criterion_matches_every_subset_including_unseen_joint_keys(self):
        words = list(product((1,2), repeat=4))
        count = 0
        for target in product((1,2), repeat=3):
            if len(set(target)) == 1:
                continue
            for columns in combinations(words, 3):
                expected = brute(target, columns)
                self.assertEqual(factor.oracle(target, columns), expected)
                count += 1
        self.assertEqual(count,3360)

    def test_collapse_includes_query_and_never_uses_feature_names(self):
        values = [[2,2,5], [1,1,7], [5,2,2], [9,9,9]]
        columns, bindings = factor.quotient(values, [5,7,2,1], [20,11,7,9])
        self.assertEqual(columns,[(1,1,2,2),(1,2,2,2)])
        self.assertEqual(bindings,[[20,11],[7]])
        split, _ = factor.quotient(values,[5,1,2,9],[20,11,7,9])
        self.assertEqual(len(split),3)
        with self.assertRaises(ValueError):
            factor.quotient(values,[5,7,2,9],[20,20,7,9])

    def test_equation_uses_prior_columns_once_and_rejects_forward_references(self):
        known = {}
        c,d = (1,2,1),(1,2,2)
        entries = []
        for i, columns in enumerate(((c,), (c,d)),1):
            refs,new = factor.encode(columns,known)
            self.assertEqual(len(new),1)
            entries.append(dict(id=i,target=[1,2],columns=refs,append=new))
        def load():
            return list(factor.decode(StringIO("".join(json.dumps(e)+"\n" for e in entries))))
        self.assertEqual(load()[1]["columns"],[c,d])
        entries[0]["columns"]=[2]
        with self.assertRaises(ValueError):
            load()

    def test_every_value_has_its_own_irredundant_program_and_counterexamples(self):
        inputs = dict(id=1,target=[1,2],columns=[[1,2,1],[1,2,2]])
        programs = [dict(anchor=i, value=i, ports=[i], deletion=[[1,2]]) for i in (1,2)]
        record = dict(id=1, status="ambiguous", programs=programs, blocked=[], conflict=[])
        self.assertEqual(factor.verify(inputs, record),{1,2})
        for key, value in (("anchor",2),("ports",[1,2]),("deletion",[[1,1]]),("value",2)):
            changed = deepcopy(record)
            changed["programs"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                factor.verify(inputs,changed)
        for change in (dict(programs=programs[:1],status="unique"),dict(id=2),
                       dict(status="inconsistent",conflict=[1,2],programs=[])):
            with self.assertRaises(ValueError):
                factor.verify(inputs,dict(record,**change))

    def test_undefined_and_nonfunctional_are_distinct(self):
        case = dict(id=1,target=[1,2],columns=[[1,2,3]])
        record = dict(id=1,status="unseen",programs=[],blocked=[[1,1,2],[2,1,2]],conflict=[])
        self.assertEqual(factor.verify(case,record),set())
        with self.assertRaises(ValueError):
            factor.verify(case,dict(record,blocked=[[1,1,2]]))
        broken = dict(case,columns=[])
        self.assertEqual(factor.verify(broken,dict(record,status="inconsistent",blocked=[],conflict=[1,2])),set())
        with self.assertRaises(ValueError):
            factor.verify(broken,record)

    def test_prices_compare_whole_members_and_keep_an_absent_peer_missing(self):
        counts = factor.Counter()
        first = dict(original=[4,4],unchanged=[2,2],latest=None)
        self.assertEqual(factor.price(3,[3,4],first,counts),1)
        self.assertEqual(counts["original_both_wrong"],1)
        self.assertEqual(counts["latest_missing"],1)
        self.assertEqual(counts["correct"],0)
        factor.price(3,[3,3],first,counts)
        factor.price(3,[4,4],first,counts)
        self.assertEqual(counts["original_improved"],1)
        self.assertEqual(counts["original_regressed"],1)
        self.assertEqual(counts["original_net_members"],0)
        with self.assertRaises(ValueError):
            factor.price(3,[3,4],dict(original=[4]),counts)

    def test_replay_position_comes_from_the_complete_parameterized_command(self):
        image = [1,3,4,2]
        program = dict(ports=[0,2],table={(4,3):9,(3,3):8})
        self.assertEqual(factor.apply(program,image,[6,0,1],2),9)
        self.assertEqual(factor.apply(program,image,[6,1,0],2),8)
        self.assertIsNone(factor.apply(program,image,[6,1,1],2))
        for command in ([1,-1,-1],[6,-1,1],[6,2,0],[6,0,2]):
            with self.subTest(command=command), self.assertRaises(ValueError):
                factor.apply(program,image,command,2)

    def test_only_score_common_defined_observations_and_report_largest_game_removal(self):
        a = dict(separate_unique=2,separate=4,separate_ambiguous=2,comparable_unique=2,correct=2,
                 original_improved=2,net_groups=2)
        b = dict(separate_unique=1,separate=1,comparable_unique=1,original_regressed=1,net_groups=-1)
        counts = factor.Counter(a)
        counts.update(b)
        facts = dict(counts=counts,games={"a":a,"b":b,"c":{}})
        rolled = factor.stats(facts)
        self.assertEqual(rolled["games_with_comparison"],2)
        self.assertEqual(rolled["total"]["fulfilled"],.4)
        self.assertEqual(rolled["total"]["paired_net"],1)
        self.assertEqual(rolled["total"]["coverage"],.6)
        self.assertEqual(rolled["net_without_largest"],-1)
        self.assertIsNone(rolled["by_game"]["c"]["accuracy"])
        with self.assertRaises(ValueError):
            factor.stats(dict(facts,counts=dict(counts,separate=6)))
