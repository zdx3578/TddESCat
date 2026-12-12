"""Column equality and executable key selection on finite integer relations."""
from itertools import product
from unittest import TestCase

from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_program_process import count_method_program, derived_count_keys
from tests.bench.v18_query_costs import CountKeyHistory, count_key_pattern, count_key_transition


def algebra(rows, label):
    width = len(rows[0])
    derived = derived_count_keys(rows,width,[0],[1])
    columns = [["Integer","before"]]*width
    encoding = derived["layout"] if derived["status"] == "lossless" else None
    program = count_method_program(columns,columns[:1],dict(groups=[0],distinct=[1]),
                                   "keyed_witnesses" if encoding else "row_witnesses",None,encoding)
    return dict(family="integers",pattern=count_key_pattern(rows,width),derivation=derived,
                method=program["ref"],proofs={label})


class CountKeyHistoryMath(TestCase):
    def test_latest_source_is_relative_to_lookup_not_completion(self):
        history = CountKeyHistory()
        history.publish(1,10,9)
        history.check("g",None,None,0,5,1,7)
        history.remember("g","first")
        history.publish(2,20,19)
        history.remember("g","second")
        history.publish(3,40,35)
        # The third call could have read before or after the second publication.
        history.check("g","first",1,1,15,12,30)
        history.check("g","second",2,2,25,12,30)
        for source, ordinal, prefix, at in [
            ("first",1,2,25), (None,None,2,25), ("second",1,2,25),
            ("first",1,1,25), ("second",2,2,15), ("first",1,1,11),
            ("second",2,2,31), ("second",2,3,25), ("first",True,1,15),
        ]:
            with self.assertRaises(ValueError):
                history.check("g",source,ordinal,prefix,at,12,30)
        with self.assertRaises(ValueError):
            history.publish(4,39,38)
        with self.assertRaises(ValueError):
            history.publish(4,41,42)

    def test_eviction_and_repeat_publications(self):
        history = CountKeyHistory()
        for i in range(1,33):
            history.publish(i,10*i,10*i-1)
            history.remember(str(i),str(i))
        history.publish(33,330,329)
        history.remember("1","1")
        history.publish(34,340,339)
        history.remember("new","new")
        history.publish(35,350,349)
        history.check("2","2",2,33,335,331,348)
        history.check("2",None,None,34,345,331,348)
        history.check("1","1",33,34,345,331,348)
        with self.assertRaises(ValueError):
            history.check("2","2",2,34,345,331,348)
        with self.assertRaises(ValueError):
            history.check("1","1",1,34,345,331,348)


class CountTransferMath(TestCase):
    def test_column_labels_follow_canonical_order(self):
        rows = [(2,3,0),(10,2,0),(10,3,1)]
        expected = semantic_digest([[1,1,1],[1,2,2],[2,2,1]])
        self.assertEqual(count_key_pattern(rows,3),expected)
        self.assertEqual(count_key_pattern(list(reversed(rows)),3),expected)
        with self.assertRaises(ValueError):
            count_key_pattern(rows,2)

    def test_constant_columns_are_not_collision_proofs(self):
        a = algebra([(g,x,4) for g,x in product(range(2),range(3))],"a")
        b = algebra([(g+3,x+4,7) for g,x in product(range(2),range(3))],"b")
        self.assertEqual(count_key_transition(a,None),("cold",None))
        self.assertEqual(count_key_transition(b,a),("reused",False))
        changed = algebra([(g,x,g) for g,x in product(range(2),range(3))],"c")
        self.assertEqual(count_key_transition(changed,a),("changed",False))

    def test_collision_cover_survives_column_bijections(self):
        for extra in (1,2):
            rows = [(g,x,z,g+1) for g,x,z in product(range(2),range(8),range(extra))]
            source = algebra(rows,"a")
            target = algebra([(g+3,x,z+5,h+3) for g,x,z,h in rows],"b")
            self.assertEqual(count_key_transition(target,source),("reused",True))
            self.assertEqual(source["derivation"]["identity"]["status"],"covered" if extra == 2 else "no_conflict")
            self.assertEqual(source["derivation"]["decoder"]["status"],"covered")
            self.assertEqual(count_key_transition(algebra(rows[:-1],"c"),source),("changed",True))
            for changes in (dict(family="other"),dict(proofs={"a"}),dict(method="other"),
                            dict(derivation=dict(target["derivation"],entries=0))):
                with self.assertRaises(ValueError):
                    count_key_transition(dict(target,**changes),source)

    def test_full_row_key_cannot_seed_transfer(self):
        rows = [(0,1,2),(0,1,3)]
        source = algebra(rows,"a")
        self.assertEqual(source["derivation"]["status"],"all_columns")
        with self.assertRaises(ValueError):
            count_key_transition(algebra(rows,"b"),source)
