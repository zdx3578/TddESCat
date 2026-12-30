from itertools import product
from pathlib import Path
import unittest

from tests.bench.v18_checkpoint_costs import (
    ORDINARY_PHASES, account, checked_cursor_clock, checked_pages, checkpoint_windows, cursor_clock, measured_time,
)


def cost(step, phase, ns):
    timer = None if ns is None else dict(total_before_publication_ns=ns, stages_ns={"walk_and_evidence_refs_ns": ns//2})
    return dict(step=step, phase=phase, timing=timer, gap=None if timer else "superseded_journal",
                pages=dict(changed_pages=2, reused_pages=1, changed_descriptors=1))


class CheckpointArithmetic(unittest.TestCase):
    def test_cursor_timing_contract_is_pinned_to_the_writer(self):
        source = (Path(__file__).resolve().parents[2]/"julia/TddESCat/src/CognitiveStore.jl").read_bytes()
        old = b"store_construction_cursors(store,release,previous;metrics)"
        self.assertEqual(cursor_clock(old), "nested")
        self.assertEqual(cursor_clock(source), "exclusive")
        for changed in (b"", old + source, source.replace(b"record_release_cost!", b"other"),
                        source.replace(b"metrics=cursor_costs", b"metrics=unknown")):
            self.assertRaises(ValueError, cursor_clock, changed)

    def test_cursor_writes_are_exclusive_and_reuse_never_claims_a_write(self):
        def task(cursors):
            return dict(knowledge_release=dict(pending=dict(open_construction=dict(cursors=cursors))))

        marker = dict(format="construction-cursors/v1", count=32, source=dict(bytes=16384, sha256="a"*64))
        before = task(dict(marker, source=dict(marker["source"], sha256="b"*64)))
        after = task(marker)
        inline = task([])
        legacy = dict(walk_and_evidence_refs_ns=1, codec_ns=7, raw_hash_ns=20, knowledge_release_ns=19)
        fields = dict(legacy, construction_cursor_codec_ns=9, construction_cursor_raw_hash_ns=2,
                      construction_cursor_content_write_and_verify_ns=13)

        def test(counters, old=before, new=after, protocol="exclusive"):
            timer = dict(total_before_publication_ns=100, stages_ns=counters)
            measured, gap = measured_time(dict(manifest="after", timing=timer), "after")
            self.assertIsNone(gap)
            checked_cursor_clock(measured, new, old, lambda: protocol)

        test(fields)
        test(fields, None)
        test(fields, inline)
        receipt = dict(fields, construction_cursor_compression_verification_and_receipts_ns=4)
        test(receipt)
        del receipt["construction_cursor_content_write_and_verify_ns"]
        test(receipt)
        for protocol in ("exclusive", "nested"):
            test(legacy, after, after, protocol)
            test(legacy, after, inline, protocol)
            # Below the total, yet known to count the same write in two intervals.
            self.assertRaises(ValueError, test, legacy, before, after, protocol)
            self.assertRaises(ValueError, test, fields, after, after, protocol)
            self.assertRaises(ValueError, test, fields, before, inline, protocol)
        self.assertRaises(ValueError, test, fields, before, after, "nested")
        self.assertRaises(ValueError, test, legacy, after, task(dict(marker, count=33)))
        for field in ("knowledge_release_ns", "construction_cursor_codec_ns", "construction_cursor_raw_hash_ns",
                      "construction_cursor_content_write_and_verify_ns"):
            self.assertRaises(ValueError, test, {k: v for k, v in fields.items() if k != field})
        for extra in (dict(construction_cursor_other_ns=1), dict(construction_cursor_codec_ns=True),
                      dict(knowledge_release_ns=90)):
            self.assertRaises(ValueError, test, dict(fields, **extra))
        checked_cursor_clock(None, after, before, lambda: self.fail("Missing timing was inferred"))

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
