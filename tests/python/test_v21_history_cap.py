"""Safety of finite-history witnesses, pre-receipt projections and native quotient stitching."""

from collections import Counter, defaultdict
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
import gzip
import json
import os

from tests.bench import v21_history_inputs as readings
from tests.bench.v21_history_cap import Native, assess, direct, generic, relabel
from tests.bench.v21_history_inputs import Earlier, Example, summaries, time_counts, trajectory
from tests.bench.v21_history_review import compare, equivalent_collision, partitions
from tests.bench.v21_history_separation import expand, separation
from tests.bench.v21_unseen_protocol import RESET, Issue, Reply


class Direct:
    """Exercise the verifier independently of any GAP installation."""

    @staticmethod
    def query(atoms):
        counts, groups = direct([(s, c) for s, c, y in atoms], [y for s, c, y in atoms])
        base = list(range(len(atoms)))
        refined = base.copy()
        for group in groups.values():
            first = next(iter(group.values()))[0]
            for members in group.values():
                for i in members:
                    base[i] = first
                    refined[i] = members[0]
        return counts, base, refined, Counter()


IMAGE = bytes([1, 2, 3, 4])
OTHER = bytes([1, 2, 8, 4])
CONTEXT = ("NOT_FINISHED", 0, 2, 2)
CURRENT = (CONTEXT, (1, 6), IMAGE)
COMMAND = (6, 0, 1)
SECOND = (6, 1, 0)


def case(number, track, history=(), command=COMMAND, menu=None):
    now = CONTEXT, CURRENT[1] if menu is None else menu, track[-len(IMAGE):]
    return Example(("batch", "capture", number), tuple(h[1] for h in history), summaries(CURRENT, history),
                   command, track, summaries(now, (*history, (CURRENT, command, track))))


class TestHistory(TestCase):
    def test_masked_missing_and_quotient(self):
        data = [(0, 1, 5), (None, 1, 7), (0, 1, 4), (0, 1, 5), (0, 2, 2), (0, 1, None), (1, None, 2)]
        result = assess(Direct(), data)
        self.assertEqual(result.input_classes, [0, None, 0, 0, 4, None, None])
        self.assertEqual(result.refined_classes, [0, None, 2, 0, 4, None, None])
        self.assertEqual(result.groups, [[[0, 3], [2]], [[4]]])
        self.assertEqual(result.counts, dict(actions=4, keys=2, repeated=1, repeated_actions=3, conflicts=1,
                                             minimum_errors=1, ordered_pairs=10, equal_pairs=6, refined_classes=3,
                                             unknown=3))
        self.assertEqual(assess(None, [(1, 2, None)]).counts["unknown"], 1)
        self.assertEqual(assess(None, []).counts["actions"], 0)

    def test_fail_if_native_class_split_merge_or_invalid(self):
        for keys, labels in (([1, 1], [0, 1]), ([1, 2], [0, 0]), ([1, 2], [1, 0]),
                             ([1, 2], [1]), ([1, 2], [0, -1])):
            with self.assertRaises(ValueError):
                relabel(labels, keys, [0, 1])
        self.assertEqual(relabel([1, 1, 2], ["a", "a", "b"], [2, 5, 7]), [5, 5, 7])

    def test_generic_json_keeps_locations_out_of_keys(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            path = folder / "examples.jsonl.gz"
            with gzip.open(path, "wt") as stream:
                for i, outcome in enumerate([0, 2, None, 0]):
                    value = dict(summary=dict(a=5, b=7) if i else dict(b=7, a=5),
                                 command=[6, 11, 9], answer=outcome, location=f"source {i}")
                    stream.write(json.dumps(value) + "\n")
            generic(path, folder, Direct())
            data = json.loads((folder / "partition.json").read_bytes())
            self.assertEqual(data["witnesses"], [dict(first="source 0", other="source 1", multiplicities=[2, 1])])
            self.assertEqual(data["input"], [0, 0, None, 0])
            self.assertEqual(data["refined"], [0, 1, None, 0])
            with self.assertRaises(FileExistsError):
                generic(path, folder, Direct())

    def test_family_is_not_coordinate_bound(self):
        rows = [case(1, IMAGE), case(2, OTHER, command=SECOND)]
        for level, conflicts in (("family", 1), ("bound", 0)):
            result = assess(Direct(), [row.query(level, "endpoint") for row in rows])
            self.assertEqual(result.counts["conflicts"], conflicts)

    def test_previous_input_and_process_are_distinct(self):
        left = ((CURRENT, COMMAND, OTHER + IMAGE), (CURRENT, COMMAND, IMAGE))
        right = ((CURRENT, COMMAND, IMAGE + IMAGE), (CURRENT, COMMAND, IMAGE))
        a = case(1, IMAGE, left)
        b = case(2, OTHER, right)
        difference = compare(a, b)
        self.assertEqual(difference["distinguish"], ["previous_2", "previous_4", "previous_8"])
        self.assertEqual(difference["first"], dict(window=0, row=1, column=0, values=[3, 8]))
        self.assertEqual(compare(a, case(3, IMAGE + IMAGE, right))["first"], dict(window=1, missing="left"))

    def test_path_and_successor_separated(self):
        rows = [case(1, IMAGE), case(2, OTHER + IMAGE), case(3, IMAGE, menu=(1,)), case(4, OTHER)]
        checks = {purpose: assess(Direct(), [r.query("bound", purpose) for r in rows]) for purpose in readings.PURPOSES}
        emitted, aliases, examples = [], defaultdict(Counter), {}
        entries = partitions(rows, "bound", checks, examples, emitted.append, aliases)
        self.assertEqual(aliases["bound"], dict(same_end_different_path=1, same_path_distinct_successor=1))
        self.assertEqual(entries[0][1]["endpoint"], [0, 0, 0, 1])
        self.assertEqual(entries[0][1]["path"], [0, 1, 0, 2])
        self.assertEqual(entries[0][1]["joint"], [0, 1, 2, 3])
        self.assertEqual(examples["bound_path_conflict"]["endpoint_difference"], 0)
        self.assertEqual(emitted[0]["frequencies"]["endpoint"], [3, 1])
        self.assertIsNone(equivalent_collision([0, 1], [1, 2], [2, 2]))

    def test_cost_of_an_extra_distinction(self):
        parent = expand(7, [([0, 1, 2, 3], {"path": [0, 0, 1, 1]}), ([4, 5], {})], "path")
        resolved = expand(7, [([0, 1], {}), ([2, 3], {})], "path")
        partial = expand(7, [([0, 1, 2], {"path": [0, 0, 1]}), ([4, 5], {})], "path")
        self.assertEqual(separation(parent, resolved), dict(disagreements_separated=4, agreements_separated=1,
                                                             previously_mixed=1, fully_resolved=1, still_mixed=0))
        self.assertEqual(separation(parent, partial)["disagreements_separated"], 2)
        self.assertEqual(separation(parent, partial)["still_mixed"], 1)
        with self.assertRaises(ValueError):
            separation(resolved, parent)
        with self.assertRaises(ValueError):
            expand(5, [([2, 3], {}), ([3, 4], {})], "path")
        with self.assertRaises(ValueError):
            separation(parent, expand(7, [([0, 1, 2], {})], "path"))

    def test_ordered_reconstruction(self):
        totals = Counter()
        time_counts(IMAGE, OTHER + OTHER + IMAGE, totals)
        self.assertEqual(totals, dict(continuous=1, windows=3, nonempty=0, multi_frame=1,
                                      unequal_windows=2, adjacent_edits=2, unequal_actions=1,
                                      changed_cells=0, unchanged=0, fully_restored=1))

    def test_prior_bank_never_upgrades_unknown_or_conflicts(self):
        previous, scores = Earlier(), defaultdict(Counter)
        inputs = summaries(CURRENT, ())
        first = previous.prepare(inputs, COMMAND)
        self.assertIsNone(first[1]["bound"])
        previous.settle(first, OTHER, IMAGE, scores)
        second = previous.prepare(inputs, COMMAND)
        self.assertEqual(second[1]["refine_after_conflict"], OTHER)
        previous.settle(second, IMAGE, IMAGE, scores)
        third = previous.prepare(inputs, COMMAND)
        self.assertIsNone(third[1]["refine_after_conflict"])
        previous.settle(third, OTHER, IMAGE, scores)
        self.assertEqual(scores["bound"]["answered"], 1)
        self.assertEqual(scores["bound"]["exact_path"], 0)

    def test_isolation_breaks_previous_chain(self):
        stream = []
        for i, command, aligned in [(0, RESET, False), (1, COMMAND, True),
                                    (2, (7, -1, -1), False), (300, COMMAND, True)]:
            stream.extend([Issue(i, command, {}), Reply(i, CONTEXT, (6, 7), aligned, IMAGE)])
        counts, coverage, earlier = Counter(), Counter(), defaultdict(Counter)
        with patch.object(readings, "events", return_value=iter(stream)):
            rows = trajectory(Path("example"), "x", counts, coverage, earlier)
        self.assertEqual([r.prior for r in rows], [(), ()])
        self.assertEqual(coverage["isolated"], 1)
        self.assertEqual(coverage["boundaries"], 1)
        self.assertEqual(earlier["previous_2"]["answered"], 1)


@skipUnless(os.getenv("V21_HISTORY_GAP") and os.getenv("V21_HISTORY_ROOTS"), "set native GAP and package roots")
class TestNativeHistory(TestCase):
    def test_bridge_shapes_and_uncached_quotient(self):
        with TemporaryDirectory() as directory:
            for cache in (128, 0):
                path = Path(directory) / f"gap-{cache}.log"
                with Native(Path(os.environ["V21_HISTORY_GAP"]), os.environ["V21_HISTORY_ROOTS"], 16, cache, path) as gap:
                    rng = Random(915)
                    for width in (2, 3, 7, 16, 32):
                        gap.width = width
                        for _ in range(5):
                            raw = [(rng.randrange(7), rng.randrange(2), rng.randrange(3)) for _ in range(112)]
                            result = assess(gap, raw)
                            self.assertLessEqual(result.work["widest"], width)
                            if not cache:
                                self.assertEqual(result.work["blocks"], result.work["native_calls"])
                    raw = [(1, 2, i % 128) for i in range(1500)]
                    result = assess(gap, raw)
                    self.assertEqual(result.counts["ordered_pairs"], 2250000)
                    self.assertEqual(result.counts["minimum_errors"], 1488)
                    self.assertEqual(result.counts["equal_pairs"], 92 * 144 + 36 * 121)
                    self.assertGreater(result.work["bridges"], 0)
                    self.assertLess(result.work["block_squares"], 52000)
                    self.assertEqual(assess(gap, [(i, 1, i) for i in range(100)]).work["blocks"], 0)
                    with self.assertRaises(ValueError):
                        gap.query([(1, -1, 3)])
                self.assertLessEqual(gap.metadata["templates"], cache)
                self.assertEqual(path.read_bytes(), b"")
