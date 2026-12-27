import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_validation import diagnostic_chunks, publish_diagnostic
from scripts.v14_public_windows import window_effects, window_verdicts


class LazyDeclarations:
    def __init__(self, fields):
        self.fields = fields

    def get(self, k, default=None):
        if k not in self.fields:
            raise AssertionError(f"Unused evidence materialized at {k}")
        return self.fields.get(k, default)

    def __getitem__(self, k):
        return self.fields[k]


class WindowStorageTests(unittest.TestCase):
    def test_signed_pages_roundtrip(self):
        from hashlib import sha256
        from scripts.v14_public_prefix import expand_revision_terms
        from scripts.v22_window_archive import RevisionPage, archive_chunks

        def digest(value):
            return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()

        with TemporaryDirectory() as folder:
            public = Path(folder)
            (public/"checks").mkdir()
            terms = [dict(code=str(i), ports=["换\\行\n", 'a"中'], guard=[[str(i), i]]) for i in range(5)]
            cols = [[], [1, 2, 3, 4, 5] * 205, [4, 3, 1]]
            value = dict(effect="a\n b", numeric=[[terms[i-1] for i in col] for col in cols], conditions=[])
            packed = dict(value, numeric=dict(slots=cols))
            row = dict(event_ref="e", parent_meaning=packed, replacement_meaning=packed,
                       parent_semantics=digest(value), replacement_semantics=digest(value))
            count = sum(map(len, cols)) * 2
            check = dict(revisions=[row], event_ref="e", revision_terms=dict(
                format="mechanism-numeric-terms/v1", terms=terms, count=count))
            raw = json.dumps(check, ensure_ascii=False).encode()
            file = public/"checks/c.json"
            file.write_bytes(raw)
            rows = expand_revision_terms(json.loads(raw))["revisions"]
            page = RevisionPage(public, "c", "e", sha256(raw).hexdigest())
            for wrap in (lambda x: x, lambda x: [None, x, "null", {}, None, x],
                         lambda x: dict(windows=[dict(actions=[dict(audit=dict(
                             title="\n  null", revisions=x, meta=None))])], marker="null")):
                self.assertEqual(b"".join(archive_chunks(wrap(page))), b"".join(diagnostic_chunks(wrap(rows))))
            with self.assertRaises(ValueError):
                list(archive_chunks(RevisionPage(public, "c", "foreign", page.digest)))
            with self.assertRaises(TypeError):
                list(archive_chunks(dict(fake=object())))
            for invalid in (0, -1, True, 6):
                cols[1][-1] = invalid
                bad = json.dumps(check, ensure_ascii=False).encode()
                file.write_bytes(bad)
                with self.assertRaisesRegex(ValueError, "bad revision page ordinal"):
                    list(archive_chunks(RevisionPage(public, "c", "e", sha256(bad).hexdigest())))
            check["revision_terms"]["count"] -= 1
            bad = json.dumps(check, ensure_ascii=False).encode()
            file.write_bytes(bad)
            with self.assertRaisesRegex(ValueError, "wrong revision page size"):
                list(archive_chunks(RevisionPage(public, "c", "e", sha256(bad).hexdigest())))
            file.write_bytes(raw + b" ")
            target = public/"changed.json.gz"
            with self.assertRaises(ValueError):
                publish_diagnostic(target, archive_chunks(dict(paths=[page])))
            self.assertFalse(target.exists())
            self.assertFalse(list(public.glob(".diagnostic-*")))

    def test_query_occurrences_and_proof_only_readers(self):
        facts = [dict(ref="r", status="refuted"), dict(ref="s", status="supported"), dict(ref="u")]
        fields = dict(before_ref="previous", question_contracts=[dict(question="preserve")],
                      effect_declarations=[dict(query_ref=ref) for ref in ("r", "s", "v", "u", "s")])
        full = window_effects(fields, dict(predicted_values=dict(data=1)), dict(revisions=[2]), facts, summary=False)
        short = window_effects(LazyDeclarations(dict(fields, effect_declarations=[
            LazyDeclarations(row) for row in fields["effect_declarations"]])),
            LazyDeclarations({}), LazyDeclarations({}), facts, summary=True)
        self.assertEqual(full["before"]["forecast"], dict(data=1))
        self.assertEqual(full["revisions"], [2])
        self.assertEqual(short["before"]["uses"], fields["question_contracts"])
        self.assertNotIn("forecast", short["before"])
        self.assertNotIn("revisions", short)
        self.assertEqual([r["query"] for r in short["queries"]], ["r", "s", "v", "u", "s"])

        def outcomes(evidence):
            audit = dict(evidence, residuals=[], sources=[], construction_uses=[], controls=[],
                         arbitration=dict(ranking_verified=True, choice="q"), goal=dict(plan=None, recheck=None),
                         whole_effect=dict(complete=True, unexplained_pixels=0))
            rows = [dict(audit=audit, receipt=dict(public=dict(phases=[])), cognition=dict(verdict="L"))]
            return window_verdicts(rows, [], None)

        self.assertEqual(outcomes(full), outcomes(short))
        self.assertEqual(outcomes(short)["prediction"]["counts"], dict(refuted=1, supported=2, unread=2))
        short["queries"][0]["verification"]["status"] = "supported"
        self.assertNotEqual(outcomes(full), outcomes(short))
        self.assertEqual(facts[0]["status"], "refuted")

    def test_atomic_report_plain_and_gzip(self):
        payload = dict(windows=[dict(start=1, end=5, actions=[dict(作用="同令", values=list(range(30000)))])],
                       termination=None)
        expected = (json.dumps(payload, indent=2, ensure_ascii=False)+"\n").encode()
        with TemporaryDirectory() as folder:
            root = Path(folder)
            output = root/"windows.json"
            archive = root/"windows.json.gz"
            publish_diagnostic(output, diagnostic_chunks(payload))
            publish_diagnostic(archive, diagnostic_chunks(payload))
            self.assertEqual(output.read_bytes(), expected)
            self.assertEqual(gzip.decompress(archive.read_bytes()), expected)

            def interrupted():
                yield b"partial"
                raise OSError("write interrupted")

            with self.assertRaises(OSError):
                publish_diagnostic(output, interrupted())
            self.assertEqual(output.read_bytes(), expected)
            self.assertEqual(set(root.iterdir()), {output, archive})

    def test_v22_sealed_stream_and_replay(self):
        from hashlib import sha256
        from scripts.v21_collect import arguments, save
        from scripts import v22_window_archive as windows

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            launch = dict(window_storage=windows.FORMAT)
            cmd = arguments("windows", "g", root, root, public=root/"public", seal=launch)
            self.assertEqual(cmd[-3:], ["--seal-windows", "--output", str(root/windows.ARCHIVE)])
            other = arguments("action-categories", "g", root, root, public=root/"public", seal=launch)
            self.assertEqual(other[-2:], ["--output", str(root/"action-categories.json")])
            self.assertNotIn("--v19-summary", cmd)
            save(root/"windows.command.json", dict(argv=cmd, returncode=0))
            data = dict(作用="历史", windows=[{"value": "保留全部参数和原始次序"}]*50000)
            original = (json.dumps(data, indent=2, ensure_ascii=False)+"\n").encode()
            archive = root/windows.ARCHIVE
            proof = windows.publish(archive, diagnostic_chunks(data), publish_diagnostic)
            self.assertEqual((proof["json_bytes"], proof["json_sha256"]), (len(original), sha256(original).hexdigest()))
            self.assertGreater(proof["json_bytes"], windows.CHUNK)
            self.assertFalse((root/windows.PLAIN).exists())
            self.assertEqual(windows.verify(root, launch), proof)
            row = dict(game="g", window_archive=proof)
            second = dict(row, game="h")
            totals = windows.summary([row, second])
            self.assertEqual(totals, windows.summary([second, row]))
            self.assertEqual(totals["json_bytes"], 2*len(original))
            self.assertEqual(totals["bytes"], 2*archive.stat().st_size)
            with self.assertRaises(ValueError):
                windows.summary([row, row])
            restored = root/"restored.json"
            self.assertEqual(windows.restore(root, launch, row, restored), proof)
            self.assertEqual(restored.read_bytes(), original)
            with self.assertRaises(FileExistsError):
                windows.restore(root, launch, row, restored)
            self.assertEqual(restored.read_bytes(), original)
            self.assertFalse(list(root.glob(".windows-*")))
            for changed in ({}, dict(window_storage="unknown")):
                with self.assertRaises(ValueError):
                    windows.verify(root, changed, row)
            for bad in ({}, dict(proof, bytes=1), dict(proof, json_sha256="other")):
                with self.assertRaises(ValueError):
                    windows.verify(root, launch, dict(row, window_archive=bad))
            save(root/"windows.command.json", dict(argv=cmd, returncode=1))
            with self.assertRaises(ValueError):
                windows.verify(root, launch, row)

    def test_corruption_cannot_publish_a_replay(self):
        from hashlib import sha256
        from scripts.v21_collect import arguments, save
        from scripts import v22_window_archive as windows

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            launch = dict(window_storage=windows.FORMAT)
            cmd = arguments("windows", "g", root, root, public=root/"public", seal=launch)
            save(root/"windows.command.json", dict(argv=cmd, returncode=0))
            target = root/"replayed.json"
            archive = root/windows.ARCHIVE
            proof = windows.publish(archive, diagnostic_chunks(dict(groups=["a"]*4096)), publish_diagnostic)
            original = archive.read_bytes()
            for data in (original[:-2], original[:-8]+bytes(8), original+b"\0", gzip.compress(b"{}\n")):
                archive.write_bytes(data)
                with self.assertRaises(ValueError):
                    windows.restore(root, launch, dict(window_archive=proof), target)
                self.assertFalse(target.exists())
            # Recompute the outer digest so CRC, truncation and the inner hash
            # each have to be checked independently of the transport checksum.
            for data in (original[:-2], original[:-8]+bytes(8), gzip.compress(b"{}\n")):
                archive.write_bytes(data)
                forged = dict(proof, bytes=len(data), sha256=sha256(data).hexdigest())
                save(root/windows.METADATA, forged)
                with self.assertRaises((ValueError, OSError, EOFError)):
                    windows.restore(root, launch, dict(window_archive=forged), target)
                self.assertFalse(target.exists())
                self.assertFalse(list(root.glob(".windows-*")))
            archive.write_bytes(original)
            save(root/windows.METADATA, proof)
            (root/windows.PLAIN).write_text("{}")
            with self.assertRaises(ValueError):
                windows.verify(root, launch)
            (root/windows.PLAIN).unlink()
            archive.rename(root/"foreign")
            archive.symlink_to(root/"foreign")
            with self.assertRaises(OSError):
                windows.verify(root, launch)

    def test_legacy_windows_are_preserved(self):
        from scripts.v21_collect import arguments, save
        from scripts import v22_window_archive as windows

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cmd = arguments("windows", "g", root, root, public=root/"public")
            self.assertEqual(cmd[-2:], ["--output", str(root/windows.PLAIN)])
            save(root/"windows.command.json", dict(argv=cmd, returncode=0))
            original = root/windows.PLAIN
            save(original, dict(record="旧版逐字节保留"))
            self.assertIsNone(windows.restore(root, {}, {}, root/"copy"))
            self.assertEqual((root/"copy").read_bytes(), original.read_bytes())
            with self.assertRaises(ValueError):
                windows.verify(root, dict(window_storage=windows.FORMAT))
