"""Compare all paths to direct omission and reject incorrect certificates."""

from copy import deepcopy
from itertools import combinations
import unittest

from scripts.v22_recursive_wholes import interface, readings
from tests.bench.v22_whole_exchange import check, mandatory
from tests.python.test_v22_whole_trials import sample


class AllPaths(unittest.TestCase):
    def test_mandatory_letters(self):
        for masks in combinations(range(1, 16), 4):
            source = sample(1, masks)
            a = interface(source, 1)
            data = readings(source, 1)
            found = mandatory(a, data)
            if not found:
                continue
            required = {}
            for size in range(len(a.members) + 1):
                for cols in combinations(range(len(a.members)), size):
                    state = a.states[0].intersection(
                        *(data.get(a.members[j][0], frozenset()) for j in cols)
                    )
                    label = a.partition[a.states.index(state)]
                    required.setdefault(label, set(cols)).intersection_update(cols)
            for i, removable in found.items():
                self.assertEqual(
                    set(a.paths[i]) - required[a.partition[i]], set(removable)
                )

    def test_no_backfilled_witness_or_alias(self):
        source = sample(1, [3, 5, 6, 9, 10, 12])
        a = interface(source, 1)
        data = readings(source, 1)
        i = a.strict[0]
        omissions = mandatory(a, data)[i]
        same = sum(1 in s for s in a.states)
        record = dict(
            sites=[1, 2],
            output=[1],
            parents=len(a.states),
            positives=same,
            proof=dict(
                sites=[2, 4],
                output=[1],
                raw_equal=True,
                witnesses=[4, 3],
                contexts=[[4, 5], [2, 3]],
            ),
        )
        self.assertEqual(check(a, data, i, omissions, record)["private_witnesses"], 2)
        for field, value in (
            ("sites", [2, 1]),
            ("raw_equal", False),
            ("witnesses", [1, 2]),
            ("contexts", [[1], [2, 3]]),
        ):
            bad = deepcopy(record)
            bad["proof"][field] = value
            with self.assertRaises(ValueError):
                check(a, data, i, omissions, bad)
