import unittest

from scripts.v21_phase_occupation import occupation


class TestPhaseOccupation(unittest.TestCase):
    def example(self, path, *, moved=False):
        def binding(point):
            return None if point is None else dict(point=point, orientation=1)

        def frame(point, offset=0):
            result = [[0]*12 for _ in range(8)]
            for y in range(3, 6):
                result[y][5+offset] = 3
            if point:
                x, y = point
                result[y][x:x+2] = [2, 2]
            return result

        start = (1, 4)
        query = dict(role=[[0, 0, 2], [1, 0, 2]], orientations=[], binding=binding(start))
        answer = occupation(query, frame(start), [frame(p, int(moved)) for p in path],
                            [dict(binding=binding(p)) for p in path], "continuous")
        self.assertEqual(len(answer["references"]), 1)
        return answer["references"][0]

    def test_finite_observation(self):
        row = self.example([(4, 1), (8, 4)])
        self.assertEqual(row["sides"], [0, 1])
        self.assertEqual(row["across"], [0])
        self.assertEqual(row["clearance"], [1, None])
        self.assertEqual(row["window"], "sampled")

    def test_two_endpoints_do_not_close_a_path(self):
        self.assertEqual(self.example([(8, 4)])["window"], "unsampled")
        self.assertEqual(self.example([None, (8, 4)])["window"], "missing_binding")
        self.assertEqual(self.example([(8, 4)], moved=True)["side_change"], "unknown")
