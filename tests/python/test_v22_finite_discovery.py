from itertools import product
from unittest import TestCase

from scripts.v22_finite_discovery import rebuild
from tests.bench.v22_finite_discovery import verify


def blocks(sizes, *, axis=0, stride=1, source=1, target=3):
    result = []
    position = 0
    for count in sizes:
        result.append([[(p*stride if j == axis else 0) for j in range(2)]+[source, target]
                       for p in range(position, position+count)])
        position += count
    return result


class FiniteDiscovery(TestCase):
    def test_unknown_distinct_from_solved_empty_and_mixed_answers(self):
        self.assertEqual(rebuild(blocks([0, 1, 0]))["state"], "unknown")
        self.assertEqual(rebuild(blocks([0, 3]))["state"], "conflict")
        exact = rebuild(blocks([0, 1, 0, 1, 0, 1]))
        self.assertEqual(exact["state"], "solved")
        self.assertEqual(exact["edits"], [])
        self.assertFalse(exact["authority"])

    def test_full_small_layers(self):
        checked = 0
        for sizes in product(range(3), repeat=3):
            data = blocks(sizes)
            result = rebuild(data)
            checked += verify(dict(blocks=data, result=result, extent=None, frame=None, budget=65536), direct=True)
        self.assertGreaterEqual(checked, 10)

    def test_transpose_and_rename(self):
        counts = [1, 2, 1, 2, 1, 2]
        left = rebuild(blocks(counts))
        right = rebuild(blocks(counts, axis=1, stride=2, source=5, target=6))
        self.assertEqual(left["edits"], [(9, 0, 1, 3)])
        self.assertEqual(right["edits"], [(0, 18, 5, 6)])
        self.assertEqual(left["certificate"]["terms"], right["certificate"]["terms"])
        self.assertNotEqual(left["certificate"]["input"], right["certificate"]["input"])

    def test_no_admission_for_missing_preconditions(self):
        source = blocks([1, 1, 1])
        for extent, frame, reason in [((1, 3), None, "domain"), (None, [[3]*6], "guard")]:
            result = rebuild(source, extent=extent, frame=frame)
            self.assertEqual(result["state"], "unknown")
            self.assertEqual(result["edits"], [])
            self.assertEqual(result["certificate"]["reason"], reason)
        self.assertEqual(rebuild(source, budget=1)["state"], "pending")
        for invalid in ([[[1, 1, 0, 0]]], [[[0, 0, 0, 1], [0, 0, 1, 2]]], [[[False, 1, 0, 3]]]):
            with self.assertRaises(ValueError):
                rebuild(invalid)
