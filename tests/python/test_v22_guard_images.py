from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tests.bench import v22_guard_images as audit


def sample():
    table = dict(i=1, rows=3, terms=2, guards=4, qualified=3, scoped_digest="a"*64)
    repair = dict(i=1, first_event="a", second_event="b", parent=table["scoped_digest"],
                  conflict="b"*64, repaired="c"*64)
    proof = dict(tables=[table], checkpoints=sha256(table["scoped_digest"].encode()).hexdigest(),
                 history="d"*64, old_absent=0, old_partial=0, old_complete=4, old_events=12, revisions=[repair])
    record = dict(name="p", digest="m", identity=dict(measurement="before", driver="tool"),
                  trial=dict(tables=1, guards=4, answers=12, images=3, covers=0, queued=4, round=0,
                             refit=False, heap_growth=40, time=2.0, gctime=0.2, bytes=100, compile_time=0),
                  meters=[dict(numeric_cover_schedules=1)], proof=proof)
    new = deepcopy(record)
    new["identity"]["measurement"] = "after"
    new["trial"].update(images=2, heap_growth=20, bytes=80)
    new["meters"][0].update(numeric_guard_image_opportunities=3, numeric_guard_image_incomplete=1,
                            numeric_guard_image_builds=1, numeric_guard_image_reuses=1,
                            numeric_guard_image_rows=6, numeric_guard_image_evaluations_saved=2)
    return record, new


class TestGuardImages(unittest.TestCase):
    def test_seed_refit_binds_every_round_to_real_work_and_order(self):
        raw = json.dumps(dict(inputs=[["p", "e"]])).encode()
        common = dict(name="job-000001", ref="e", digest="d", work=1, raw_batch=sha256(raw).hexdigest(),
                      relevance="columns", driver="test", gap="gap", julia="julia", batch="batch")
        port = dict(slot=1, qualified=2, answers=10, queue=1, images=1, claims=2,
                    scoped_digest="a"*64, readings="r")
        scope = dict(work=1, time=1., gctime=0., bytes=100, heap_growth=-1, peak_bytes=320, compile_time=0.,
                     signature=[dict(id="r", effects=[port])],
                     counters=dict(numeric_refit_singletons_requested=10, numeric_refit_singletons_scheduled=3,
                                   numeric_cover_proof_opportunities=8, numeric_cover_guard_visits=2,
                                   numeric_guard_image_opportunities=2, numeric_guard_image_builds=2,
                                   numeric_guard_image_rows=6, numeric_guard_image_evaluations_saved=4))
        with tempfile.TemporaryDirectory() as root, patch.object(audit, "read_prefix") as check, \
                patch.object(audit, "read_public_file", return_value=(raw, None)):
            paths = [Path(root)/name for name in ("old", "new")]
            for i, path in enumerate(paths):
                path.mkdir()
                (path/"identity.json").write_text(json.dumps(dict(common, measurement=path.name)))
                for run in range(3):
                    counters = dict(scope["counters"], numeric_training_frames_reused=run)
                    record = dict(scope, run=run, counters=counters, time=run+i)
                    (path/f"scope-{run}.json").write_text(json.dumps(record))
            report = audit.review_seeds(None, *paths, 2)
            check.assert_called_once_with(None, "e-settled.json", "d")
            self.assertEqual(report["medians"]["time"], [1.5, 2.5])
            self.assertEqual(report["summary"]["answers"], 10)
            self.assertEqual(len(report["work_by_round"]), 2)
            self.assertIsNone(report["online_control"])
            for file, key, value in (("identity", "relevance", "other"), ("identity", "measurement", "old"),
                                     ("scope-0", "work", 2), ("scope-1", "bytes", True),
                                     ("scope-2", "run", 1), ("scope-2", "time", float("inf")),
                                     ("scope-2", "counters", scope["counters"])):
                target = paths[1]/f"{file}.json"
                saved = target.read_bytes()
                target.write_text(json.dumps(dict(json.loads(saved), **{key: value})))
                with self.assertRaises(ValueError):
                    audit.review_seeds(None, *paths, 2)
                target.write_bytes(saved)
            for i, path in enumerate(paths):
                target = path/"scope-1.json"
                record = json.loads(target.read_bytes())
                record["signature"][0]["effects"][0]["scoped_digest"] = "b"*64
                target.write_text(json.dumps(record))
                message = "non-reproducible" if i else "changed guard work"
                with self.assertRaisesRegex(ValueError, message):
                    audit.review_seeds(None, *paths, 2)

    def test_contrast_replay_binds_columns_to_real_producer_order(self):
        raw = json.dumps(dict(inputs=[["p", "e"]])).encode()
        a = dict(name="job-000001", ref="e", digest="d", work=1, raw_batch=sha256(raw).hexdigest(),
                 measurement="old", relevance="indexed", driver="test")
        b = dict(a, measurement="new", relevance="columns")
        port = dict(slot=1, qualified=2, answers=10, queue=1, images=1, claims=2,
                    scoped_digest="a"*64, readings="r")
        full = dict(run=1, work=1, time=1., gctime=0., bytes=100, heap_growth=25,
                    compile_time=0., peak_bytes=320, signature=[dict(id="r", effects=[port])],
                    counters=dict(contrast_rows_indexed=15, numeric_cover_guard_visits=3))
        delta = deepcopy(full)
        delta["time"] = 2.  # Less indexing may still take longer.
        delta["counters"].update(contrast_rows_indexed=6, contrast_fields_indexed=7,
                                 contrast_revision_fields=5, contrast_revision_columns=3,
                                 contrast_revision_probes=2)
        with tempfile.TemporaryDirectory() as root, patch.object(audit, "read_prefix") as check, \
                patch.object(audit, "read_public_file", return_value=(raw, None)):
            paths = [Path(root)/tag for tag in ("old", "new")]
            for path, head, record in zip(paths, (a, b), (full, delta), strict=True):
                path.mkdir()
                (path/"identity.json").write_text(json.dumps(head))
                (path/"scope-1.json").write_text(json.dumps(record))
            out = audit.review_contrasts(None, *paths, 1)
            check.assert_called_once_with(None, "e-settled.json", "d")
            self.assertEqual(out["medians"]["time"], [1., 2.])
            self.assertEqual(out["summary"]["answers"], 10)
            self.assertIsNone(out["online_control"])
            for key in ("raw_batch", "work", "ref", "driver"):
                (paths[1]/"identity.json").write_text(json.dumps(dict(b, **{key: "other"})))
                with self.assertRaisesRegex(ValueError, "different contrast input"):
                    audit.review_contrasts(None, *paths, 1)
            for path, head in zip(paths, (a, b), strict=True):
                (path/"identity.json").write_text(json.dumps(dict(head, raw_batch="stale")))
            with self.assertRaisesRegex(ValueError, "unbound contrast job"):
                audit.review_contrasts(None, *paths, 1)
        for key in port:
            altered = deepcopy(delta)
            altered["signature"][0]["effects"][0][key] = "different"
            with self.assertRaisesRegex(ValueError, "rule 1 slot 1"):
                audit.contrast_sample(full, altered, 1)
        for key in audit.CONTRAST | {"numeric_cover_guard_visits"}:
            altered = deepcopy(delta)
            del altered["counters"][key]
            with self.assertRaises(ValueError):
                audit.contrast_sample(full, altered, 1)
        for key, value in (("work", 0), ("run", 2), ("time", float("inf"))):
            with self.assertRaises(ValueError):
                audit.contrast_sample(full, dict(delta, **{key: value}), 1)

    def test_filter_and_rejection(self):
        old, new = sample()
        self.assertEqual(audit.compare_sample(old, new)["reuses"], 1)
        for section, key, value in (("identity", "driver", "other"), ("trial", "queued", 3),
                                    ("trial", "images", 1), ("proof", "history", "unrelated")):
            altered = deepcopy(new)
            altered[section][key] = value
            with self.assertRaises(ValueError):
                audit.compare_sample(old, altered)
        for key in ("opportunities", "builds", "reuses", "rows", "incomplete", "evaluations_saved"):
            altered = deepcopy(new)
            altered["meters"][0].pop(audit.PREFIX + key)
            with self.assertRaisesRegex(ValueError, "table 1"):
                audit.compare_sample(old, altered)
        new["proof"]["tables"][0]["qualified"] = 4
        with self.assertRaisesRegex(ValueError, "table 1"):
            audit.compare_sample(old, new)

    def test_refit_preserves_each_port_even_if_shared_answers_split(self):
        before, after = sample()
        port = dict(slot=1, qualified=3, claims=4, queue=4, answers=12, images=3,
                    scoped_digest="e"*64, readings="f"*64)
        for record in (before, after):
            record.update(work=1, run=1, signature=[dict(id="role", effects=[port.copy()])],
                          counters=record["meters"][0], **record["trial"])
            record["identity"].update(ref="e", work=1, digest="p")
        result = audit.scope_sample(before, after)
        self.assertEqual(result["summary"]["images_after"], 3)
        self.assertEqual(result["counts"]["reuses"], 1)
        with tempfile.TemporaryDirectory() as tmp:
            dirs = []
            for record in (before, after):
                directory = Path(tmp)/record["identity"]["measurement"]
                directory.mkdir()
                (directory/"identity.json").write_text(json.dumps(record["identity"]))
                (directory/"scope-1.json").write_text(json.dumps(record))
                later = deepcopy(record)
                later["run"] = 2
                later["counters"]["numeric_training_frames_reused"] = 1
                (directory/"scope-2.json").write_text(json.dumps(later))
                dirs.append(directory)
            with patch.object(audit, "read_prefix") as bind:
                summary = audit.review_scope(None, *dirs, rounds=2)
                bind.assert_called_once_with(None, "e-settled.json", "p")
                self.assertEqual(summary["medians"]["bytes"], [100, 80])
                self.assertEqual(summary["work_by_round"][1]["numeric_training_frames_reused"], 1)
                later["counters"]["numeric_training_frames_reused"] = 2
                (dirs[1]/"scope-2.json").write_text(json.dumps(later))
                with self.assertRaisesRegex(ValueError, "other scope work"):
                    audit.review_scope(None, *dirs, rounds=2)
        no_source = deepcopy(after)
        no_source["signature"][0]["effects"][0]["images"] = 2
        no_source["counters"] = before["counters"]
        with self.assertRaisesRegex(ValueError, "without corresponding sharing"):
            audit.scope_sample(before, no_source)
        after["signature"][0]["effects"][0]["readings"] = "z"*64
        with self.assertRaisesRegex(ValueError, "rule 1 port 1"):
            audit.scope_sample(before, after)

    def test_prefix_requires_original_ticket_and_adjacent_receipt(self):
        raw = b'{"action":{"id":6,"x":5,"y":2}}'
        event = dict(before_ref="prior", sequence=4, action=json.loads(raw)["action"], command_ref="c4",
                     dispatch=dict(prediction_sha256=sha256(raw).hexdigest()))
        prior = dict(sequence=3)
        name = "current-settled.json"
        with patch.object(audit, "read_receipt", side_effect=lambda p, r: (prior if r == "prior" else event, {})), \
                patch.object(audit, "checked_source_epoch", return_value=(Path(name), dict(manifest="m"))), \
                patch.object(audit, "boundary", return_value="continuous"), \
                patch.object(audit, "read_public_file", return_value=(raw, None)) as source:
            self.assertEqual(audit.read_prefix(None, name, "m"), event)
            source.return_value = (raw + b" ", None)
            with self.assertRaisesRegex(ValueError, "prediction"):
                audit.read_prefix(None, name, "m")
            source.return_value = (raw, None)
            prior["sequence"] = 2
            with self.assertRaisesRegex(ValueError, "incomparable"):
                audit.read_prefix(None, name, "m")
            prior["sequence"] = 3
            event["action"]["x"] += 1
            with self.assertRaisesRegex(ValueError, "incomparable"):
                audit.read_prefix(None, name, "m")

    def test_witness_and_reuse(self):
        old, new = sample()
        for x in (old, new):
            x["proof"]["revisions"][0]["second_event"] = "a"
        with self.assertRaisesRegex(ValueError, "revision"):
            audit.compare_sample(old, new)

    def test_actual_queries_require_an_independent_receipt(self):
        refs = ["a", "b", "c", "d"]
        proof = dict(event="e", scope="s", expression="term", queries=refs)
        pairs = {ref: (dict(query_ref=ref, numeric_scope="s", expression="term", value=2,
                            holds=True, guard="proven"),
                       dict(query_ref=ref, event="e", observable=True, actual=2)) for ref in refs}
        pairs["b"][0]["value"] = 3
        pairs["c"][0]["guard"] = "unknown"
        pairs["d"][1]["observable"] = False
        used = set()
        counts, first, errors = audit.check_users(pairs, proof, 2, used)
        self.assertEqual(errors, {"b"})
        self.assertEqual(counts, dict(confirmed=1, refuted=1, unqualified=1, unobserved=1))
        self.assertEqual(first, dict(ref="b", projected=3, observed=2))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit.check_users(pairs, proof, 2, used)
        with self.assertRaisesRegex(ValueError, "public frame"):
            audit.check_users(pairs, proof, 4, set())
        pairs["c"][1]["event"] = "another"
        with self.assertRaisesRegex(ValueError, "unrelated"):
            audit.check_users(pairs, proof, 2, set())
        with self.assertRaisesRegex(ValueError, "unconsumed"):
            audit.check_users(pairs, proof | {"queries": []}, 2, set())

    def test_wrong_values_must_follow_the_exact_rejected_definition(self):
        old = dict(numeric=[["rejected", "other"]])
        new = dict(numeric=[["other", "different"]])
        row = dict(event_ref="e", withdrawn="prior", replacement="later", domain_continuous=True,
                   parent_meaning=old, parent_semantics=audit.identity(old),
                   replacement_meaning=new, replacement_semantics=audit.identity(new),
                   refuted_queries=["a", "b"])
        query = dict(definition_version="prior", expression="rejected", semantic_digest=audit.identity(old))
        pairs = {k: (query, dict(event="e", status="refuted")) for k in ("a", "b", "c")}

        def link(*rows):
            return audit.revision_links("e", rows, pairs, set(pairs), set(pairs))

        self.assertEqual(link()["pending"], 3)
        summary = link(row)
        self.assertEqual((summary["linked"], summary["pending"]), (2, 1))
        change, = summary["changes"]
        self.assertEqual((change["absent"], change["absent_queries"], change["all_added"]), (1, 2, 1))
        both = dict(numeric=[["other"], ["rejected"]])
        kept = link(row | dict(replacement_meaning=both, replacement_semantics=audit.identity(both)))
        self.assertEqual(kept["changes"][0]["absent_queries"], 0)
        for key, val in (("event_ref", "unrelated"), ("withdrawn", "another"), ("parent_semantics", "bad"),
                         ("replacement_meaning", old), ("refuted_queries", ["a", "a"])):
            with self.assertRaises(ValueError):
                link(row | {key: val})
        with self.assertRaises(ValueError):
            link(row, row)
        with self.assertRaises(ValueError):
            audit.revision_links("e", [row], pairs, set(pairs), {"a"})
        query["expression"] = "different"
        with self.assertRaisesRegex(ValueError, "lost the rejected parent"):
            link(row)

    def test_only_independent_prefixes_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            folders = []
            events = []
            for i in range(15):
                events.append(dict(event_id=str(i), sequence=i + 1, before_ref=str(i - 1),
                                   version_refs=dict(game="g"), intervention_group="a", action=dict(id=6)))
                old, new = sample()
                if i in (6, 11, 12):
                    new["trial"]["time"] = 3.0
                for j, record in enumerate((old, new)):
                    folder = Path(tmp)/f"{i}-{j}"
                    folders.append(folder)
                    folder.mkdir()
                    record["name"] = str(i)
                    for rnd in (0, 1):
                        if rnd:
                            record["proof"]["revisions"] = []
                        for mode in (False, True):
                            record["trial"].update(round=rnd, refit=mode)
                            (folder/f"trial-{rnd}-{str(mode).lower()}.json").write_text(json.dumps(record))
            with patch.object(audit, "read_prefix", side_effect=lambda p, n, d: events[int(n)]):
                result = audit.review(None, folders, rounds=1)
                self.assertEqual(result["trends"]["False-time"]["trend"], "worsening_twice")
                self.assertEqual(result["trends"]["True-bytes"]["trend"], "flat")
                self.assertIsNone(result["online_control"])
                self.assertIsNone(result["online_prediction"])
                for invalid in (folders[:2]*2, folders[:2]+folders[4:6]):
                    with self.assertRaisesRegex(ValueError, "context"):
                        audit.review(None, invalid, rounds=1)
                events[1]["intervention_group"] = "reset"
                with self.assertRaisesRegex(ValueError, "context"):
                    audit.review(None, folders[:4], rounds=1)
                (folders[1]/"first-error.json").write_text("{}")
                with self.assertRaisesRegex(ValueError, "recorded"):
                    audit.review(None, folders[:2], rounds=1)
