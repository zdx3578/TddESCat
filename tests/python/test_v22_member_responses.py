import itertools
import unittest

from tests.bench import v22_member_responses as m
from tests.bench.v22_inverse_reads import Picture, Occurrence


def records(*rows):
    return [Occurrence(str(i), Picture([x]), Picture([y])) for i, (x, y) in enumerate(rows)]


class MemberResponses(unittest.TestCase):
    def test_every_three_color_table(self):
        # Exhaustively build all non-redundant complete graphs on three
        # labels, then propagate their scores down to all partial diagrams.
        full = list(itertools.product(range(3), repeat=2))
        half = [(-1, i) for i in range(3)] + [(i, -1) for i in range(3)]
        pairs = full + half
        size = 1 << len(pairs)
        costs = [100]*size
        for mask in range(1 << len(full)):
            key = mask
            for i in range(len(full)):
                if mask >> i & 1:
                    x, y = full[i]
                    key |= (1 << (9+y)) | (1 << (12+x))
            costs[key] = mask.bit_count()
        for i in range(len(pairs)):
            for j in range(size):
                if j >> i & 1:
                    costs[j ^ (1 << i)] = min(costs[j ^ (1 << i)], costs[j])
        for mask, count in enumerate(costs):
            graph = m.Classes([p for i, p in enumerate(pairs) if mask >> i & 1])
            self.assertEqual(graph.count, count)
            for i, p in enumerate(full):
                self.assertEqual(graph.permits(p), costs[mask | (1 << i)] == count)
            for k, h in enumerate(half, 9):
                if mask >> k & 1:
                    side = h.index(-1)
                    answers = {p[side] for i, p in enumerate(full)
                               if p[1-side] == h[1-side] and costs[mask | (1 << i)] == count}
                    self.assertEqual(graph.fill(side, h[1-side]), answers.pop() if len(answers) == 1 else -1)

    def test_do_not_choose_a_single_pairing(self):
        cover = m.Classes([(5, -1), (-1, 3), (-1, 4)])
        self.assertEqual(cover.count, 2)
        self.assertEqual(cover.fill(1, 5), -1)
        self.assertEqual(cover.fill(0, 3), -1)
        self.assertEqual(m.Classes([(8, -1)]).fill(1, 8), -1)
        self.assertEqual(m.Classes([(5, -1), (-1, 3)]).fill(1, 5), 3)
        self.assertRaises(ValueError, m.Classes, [(0, 300)])

    def test_two_contradictory_results_with_identical_input(self):
        data = records(([1, 2, 1], [2, 2, 1]), ([1, 2, 1], [1, 2, 1]))
        fit = m.revise(data, 1, 2, data[-1].before)
        self.assertEqual(fit["mode"], "unresolved")
        self.assertEqual(fit["predictions"], [[1, 2, 2, -1, -1, -1], [3, 1, -1, -1, -1, -1]])

    def test_input_coverage_and_retraction(self):
        data = records(([1, 2, 1], [2, 2, 1]), ([1, 1, 1], [1, 1, 1]))
        fit = m.revise(data, 1, 2, data[1].before)
        self.assertEqual(fit["mode"], "relative")
        self.assertEqual(fit["predictions"], [[1, 2, 1, 1, 1, 1], [2, -1, 1, 1, 1, 1],
                                              [3, 1, -1, -1, -1, -1]])
        self.assertRaises(ValueError, m.revise, data[:1], 1, 2, data[1].before)
        self.assertRaises(ValueError, m.revise, [data[1], data[1]], 1, 2, data[1].before)

    def test_unseen_site_and_third_value(self):
        data = records(([1, 2, 1, 3], [2, 2, 1, 3]), ([1, 2, 1, 1], [2, 2, 1, 7]))
        fit = m.revise(data, 1, 2, Picture([[1, 1, 1, 1]]))
        self.assertEqual(fit["mode"], "response")
        self.assertEqual(fit["classes"], 2)
        self.assertEqual(fit["predictions"][1], [2, -1, 1, -1, -1, -1])
        self.assertEqual(fit["predictions"][-1][-1], -1)


class ResponseBundleTests(unittest.TestCase):
    def test_earliest_activation_is_a_bound(self):
        from tests.bench import v22_response_trials as trials
        from tests.bench import v22_response_bundles as bundle

        def complete(xs):
            n = len(xs)
            times = set()
            for k in range(1, n//2+1):
                if xs[k:] == xs[:-k]:
                    times.add(xs[-k:].index(1)+1)
            for d in range(1, 2*n+1):
                for r in range(1, 2*d+1):
                    for p in range(d):
                        if all(((i+1)*r+p)//d - (i*r+p)//d == val for i, val in enumerate(xs)):
                            times.add(next(i for i in range(1, d+1) if ((n+i)*r+p)//d > sum(xs)))
            return times

        for n in range(1, 7):
            for xs in itertools.product((0, 1), repeat=n):
                if sum(xs) == 0 or bundle.tick(xs) not in (0, 1):
                    continue
                times = complete(xs)
                self.assertEqual(trials.arrival(xs), [min(times), max(times)])

    def test_exact_reconstruction(self):
        from tests.bench.v22_response_bundles import paths
        rows = [{(t, 1), (6-t, 4)} for t in range(1, 5)]
        self.assertEqual(paths(rows), [(1, 1, 1, 0), (5, 4, -1, 0)])
        self.assertIsNone(paths(rows[:2]))
        self.assertIsNone(paths([rows[0], rows[2], rows[3]]))
        self.assertIsNone(paths([rows[0], rows[1], {(3, 1)}]))

    def test_measure_lost_answers_and_failures(self):
        from tests.bench.v22_response_trials import settle
        x, y = Picture([[3, 3]]), Picture([[0, 2]])
        r = dict(prior=3, mode="response", continuation=None,
                 predictions=[[1, -1, 0, 0, 0, 0, -1], [2, 1, 2, -1, -1, 2, 1]])
        res = settle(r, x, y)
        self.assertEqual(res["counts"]["relative_vs_composed_lost_right"], 1)
        self.assertEqual(res["counts"]["relative_vs_composed_loss"], 1)
        self.assertEqual(res["failures"], [[2, 1, 2, -1, -1, 2, 1, 2]])
        r["predictions"].pop()
        self.assertRaises(ValueError, settle, r, x, y)

    def test_filter_seen_without_using_outcome(self):
        from tests.bench.v22_response_trials import shortlist
        e = dict(game="g", prefix="p", command=[3, -1, -1])
        rows = {i: dict(frame=[[[7]]], available_actions=[3]) for i in (0, 1)}
        e["roles"] = ["lesson"]
        defs = {0: ["a"], 1: ["b"]}
        blocked = {(Picture([[7]]).seal, 3, -1, -1)}
        self.assertEqual(shortlist([e]*2, rows, defs, blocked)[1]["seen"], 2)
        sel, cuts = shortlist([e]*3, rows, defs, set())
        self.assertEqual((len(sel), cuts["repeated"], cuts["unverified"]), (1, 1, 1))
        rows[0]["available_actions"].clear()
        self.assertEqual(shortlist([e]*2, rows, defs, set())[0][0]["parent"], 1)

    def test_only_the_first_additional_output_counts(self):
        from tests.bench.v22_response_arrivals import payment

        def receipt(seq):
            return {"frame": [[seq]]}

        q = dict(sites=[1, 2], prior=1, extra=0, interval=[2, 3])
        x, y = receipt([1, 1, 0]), receipt([0, 0, 1])
        self.assertEqual(payment(x, x, q, 2)["status"], "pending")
        self.assertEqual(payment(x, x, q, 3)["status"], "missed")
        p = payment(x, y, q, 3)
        self.assertTrue(p["locations"] and p["on_time"] and not p["exact"])
        self.assertFalse(payment(x, y, q, 1)["on_time"])
        self.assertFalse(payment(x, receipt([0, 1, 1]), q, 2)["locations"])
        self.assertRaises(ValueError, payment, x, receipt([0]), q, 3)

    def test_clock_source_cannot_be_dropped_or_mixed(self):
        from tests.bench.v22_response_bundles import process
        cmd = [1, -1, -1]
        a = dict(command=cmd, before=[[1, 2]], after=[[1, 2]], event="a")
        b = dict(a, after=[[0, 2]], event="b")
        c = dict(a, before=[[2, 2]], event="c", command=[3, -1, -1])
        self.assertRaises(ValueError, process, [a, b], [a, c, b], cmd, 1, 2, Picture([[1, 2]]))
        self.assertRaises(ValueError, process, [a, b], [b], cmd, 1, 2, Picture([[1, 2]]))
