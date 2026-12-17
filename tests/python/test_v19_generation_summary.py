import unittest
from collections import Counter
from tests.bench.v19_generation_summary import counts_for_sources, ledger


class IndependentLedgerTests(unittest.TestCase):
    def test_unknown_including_no_opportunity(self):
        ledger(dict(due=0, verified=0, inconclusive=0, violated=0))
        row = dict(due=4, verified=3, inconclusive=1, violated=0)
        ledger(row)
        for delta in (dict(due=3), dict(inconclusive=0, violated=1), dict(inconclusive=True),
                      dict(verified=5, inconclusive=-1)):
            with self.assertRaises(ValueError):
                ledger(dict(row, **delta))

    def test_equal_counts_require_an_ordered_join(self):
        rows = [dict(event=e, confirmation_group=g, queries=2) for e,g in (("a",None),("b","g"))]
        origins = [dict(event="a",step=1,group=None,actual=dict(unknown=2)),
                   dict(event="b",step=2,group="g",actual=dict(separate=1,overlap=1))]
        self.assertEqual(counts_for_sources(rows, origins), Counter(unknown=2, separate=1, overlap=1))
        for delta in (dict(group="a"),dict(step=2),dict(event="b"),dict(actual=dict(separate=-1,overlap=3)),
                      dict(actual=dict(unreported=2)),dict(actual=dict(unknown=1))):
            with self.assertRaises(ValueError):
                counts_for_sources(rows,[dict(origins[0], **delta),origins[1]])
        with self.assertRaises(ValueError):
            counts_for_sources(rows,origins[:1])
        with self.assertRaises(ValueError):
            counts_for_sources([rows[0]]*2, [origins[0],dict(origins[0], step=2)])
