from itertools import product
import unittest

from tests.bench.v18_checkpoint_costs import (
    ORDINARY_PHASES, account, checked_pages, checkpoint_windows, measured_time,
)


def cost(step, phase, ns):
    timer = None if ns is None else dict(total_before_publication_ns=ns, stages_ns={"walk_and_evidence_refs_ns": ns//2})
    return dict(step=step, phase=phase, timing=timer, gap=None if timer else "superseded_journal",
                pages=dict(changed_pages=2, reused_pages=1, changed_descriptors=1))


class CheckpointArithmetic(unittest.TestCase):
    def test_window_partition(self):
        for n in range(18):
            rows = [cost(i, phase, i) for i in range(1, n+1) for phase in ORDINARY_PHASES]
            windows = checkpoint_windows([*rows, cost(None, "settled", 31)], n)
            self.assertEqual(len(windows), (n+4)//5)
            self.assertEqual(sum(w["complete"] for w in windows), n//5)
            self.assertEqual(sum(w["checkpoints"] for w in windows), len(rows))
            self.assertEqual(sum(w["total_before_publication_ns"] for w in windows),
                             sum(range(n+1))*len(ORDINARY_PHASES))
            self.assertEqual(sum(w["changed_pages"] for w in windows), 2*len(rows))
            for window in windows:
                self.assertEqual(set(window["by_phase"]), set(ORDINARY_PHASES))
                self.assertEqual(sum(p["observed_before_publication_ns"] for p in window["by_phase"].values()),
                                 window["observed_before_publication_ns"])

    def test_missing_phases_and_replaced_measurements(self):
        rows = [cost(i, phase, 7) for i in range(1, 6) for phase in ORDINARY_PHASES]
        rows.extend((cost(2, "event_fit", None), cost(6, "cognitive_timeout", 9)))
        w, tail = checkpoint_windows(rows, 6)
        self.assertEqual(w["missing_timing"], {"superseded_journal": 1})
        self.assertEqual(w["observed_before_publication_ns"], 5*7*len(ORDINARY_PHASES))
        self.assertIsNone(w["total_before_publication_ns"])
        self.assertIsNone(tail["total_before_publication_ns"])
        self.assertEqual({r["phase"] for r in tail["missing_checkpoints"]}, set(ORDINARY_PHASES))
        self.assertEqual(tail["observed_before_publication_ns"], 9)
        self.assertEqual(account(rows)["observed_before_publication_ns"], 9+w["observed_before_publication_ns"])

    def test_directory_reuse(self):
        old = dict(nodes=256, page_size=128, pages=[0, 1])
        for pages in product(range(2), repeat=2):
            graph = dict(old, pages=list(pages))
            for mask in range(4):
                dirty = [i+1 for i in range(2) if mask & (1 << i)]
                change = dict(changed_pages=dirty, reused_pages=2-len(dirty))
                if any(i+1 not in dirty and x != i for i, x in enumerate(pages)):
                    with self.assertRaises(ValueError):
                        checked_pages(graph, change, old)
                else:
                    result = checked_pages(graph, change, old)
                    self.assertEqual(result["changed_descriptors"], sum(i != x for i, x in enumerate(pages)))
                    self.assertEqual(result["changed_pages"]+result["reused_pages"], 2)
        for dirty in ([0], [3], [1, 1], [2, 1], [True]):
            with self.assertRaises(ValueError):
                checked_pages(old, dict(changed_pages=dirty, reused_pages=2-len(dirty)), old)
        with self.assertRaises(ValueError):
            checked_pages(dict(old, nodes=255), dict(changed_pages=[], reused_pages=2), old)

    def test_disjoint_timing(self):
        sample = cost(1, "dispatch", 10)["timing"]
        self.assertEqual(measured_time(None, 0), (None, "missing_journal"))
        self.assertEqual(measured_time(dict(manifest=1), 0), (None, "journal_points_elsewhere"))
        self.assertEqual(measured_time(dict(manifest=0), 0), (None, "missing_timing"))
        self.assertEqual(measured_time(dict(manifest=0, timing=sample), 0), (sample, None))
        for value in (True, -1, 6):
            changed = dict(sample, stages_ns=dict(sample["stages_ns"], codec_ns=value))
            with self.assertRaises(ValueError):
                measured_time(dict(manifest=0, timing=changed), 0)

    def test_successor_seal(self):
        row = cost(1, "event_fit", 10)
        seal = dict(row["timing"], manifest=0, publish_and_sync_ns=4)
        expected = dict(row["timing"], publish_and_sync_ns=4)
        exact = dict(manifest=0, timing=row["timing"])
        different = dict(manifest=1, timing=cost(2, "event_fit", 11)["timing"])
        for journal in (None, exact, different):
            self.assertEqual(measured_time(journal, 0, seal, superseded=True), (expected, None))
        with self.assertRaises(ValueError):
            measured_time(different, 1, seal)
        for change in (dict(total_before_publication_ns=11), dict(publish_and_sync_ns=-1),
                       dict(stages_ns={"walk_and_evidence_refs_ns": 4})):
            with self.assertRaises(ValueError):
                measured_time(exact, 0, dict(seal, **change))
        rows = [dict(row, timing=expected), dict(row, timing=expected)]
        measured = account(rows)
        self.assertEqual(measured["total_before_publication_ns"], 20)
        self.assertEqual(measured["publish_and_sync_ns"], 8)
        partial = account([*rows, row])
        self.assertEqual(partial["total_before_publication_ns"], 30)
        self.assertEqual(partial["observed_publish_and_sync_ns"], 8)
        self.assertEqual(partial["missing_sync"], 1)
        self.assertIsNone(partial["publish_and_sync_ns"])
