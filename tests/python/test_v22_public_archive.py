"""The public evidence transport never issues a command or modifies a capture."""
from gzip import compress, decompress
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import v22_public_archive as archive
from scripts.v14_public_prefix import read_public_file, read_public_decision_and_prediction, checked_payment_seal


class PublicArchive(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.public = self.base/"public"
        self.public.mkdir()
        self.dest = self.base/"evidence"

    def write(self, name, data):
        path = self.public/name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        path.write_bytes(raw)
        return sha256(raw).hexdigest()

    def supervision(self, state):
        self.write("supervision.json", dict(state=state, implementation_commit="c"*40))

    def pack(self, **options):
        report = archive.pack(self.public, self.dest, **options)
        self.assertFalse(report["formal_acceptance"])
        return archive.PublicArchive(self.dest, report["index_sha256"])

    def test_real_bytes_random_order_and_exact_restoration(self):
        self.supervision("FINISHED")
        (self.public/"空目录").mkdir()
        self.write(".writer.lock", b"")
        self.write("checks/a.json", b" \n" + b"{}" * archive.CHUNK + b"\r\n")
        data = os.urandom(archive.CHUNK + 11)
        self.write("blobs/" + sha256(data).hexdigest(), data)
        self.write("decisions/决策", b"opaque\xff")
        os.chmod(self.public/"checks/a.json", 0o640)
        os.utime(self.public/"checks/a.json", ns=(5, 1_000_000_300))
        names = sorted(p.relative_to(self.public) for p in self.public.rglob("*") if p.is_file())
        expected = {name: read_public_file(self.public, name) for name in names}
        reader = self.pack()
        self.assertEqual(decompress((self.dest/archive.DATA).read_bytes()), b"".join(v[0] for v in expected.values()))
        for name in reversed(names):
            self.assertEqual(reader.read(name), expected[name][0])
            self.assertEqual(reader.read(name, digest_only=True), sha256(expected[name][0]).hexdigest())
        for name in ("../other", "/outside", "blobs//hash", "dir/./name", "..", "", "a\x00b", "a\\b"):
            with self.assertRaises(ValueError):
                reader.read(name)
        with self.assertRaises(KeyError):
            reader.read("absent")
        result = reader.verify(public=self.public)
        self.assertTrue(result["verified_against_original"])
        restored = reader.restore(self.base/"copy")
        self.assertEqual(reader.verify(public=restored), result)
        self.assertEqual(restored.name, "public")
        self.assertTrue((restored/"空目录").is_dir())
        for name, (raw, info) in expected.items():
            self.assertEqual((restored/name).read_bytes(), raw)
            for path in (self.public/name, restored/name):
                self.assertEqual(archive.attributes(path.lstat()), archive.attributes(info))
        with self.assertRaises(FileExistsError):
            reader.restore(restored.parent)
        with self.assertRaises(ValueError):
            reader.restore(self.public/"unexpected")
        with self.assertRaises(ValueError):
            archive.pack(self.public, self.public/"unexpected")
        self.assertFalse((self.public/"unexpected").exists())

    def test_index_is_pinned_and_member_integrity_is_independent(self):
        self.supervision("FINISHED")
        for i in range(3):
            self.write(str(i), bytes([i]) * 4096)
        reader = self.pack()
        with self.assertRaisesRegex(ValueError, "changed index"):
            archive.PublicArchive(self.dest, "a"*64)
        path = self.dest/archive.DATA
        payload = path.read_bytes()
        index = self.dest/archive.INDEX
        manifest = index.read_bytes()
        index.write_bytes(manifest + b" ")
        with self.assertRaisesRegex(ValueError, "changed index"):
            reader.verify()
        with self.assertRaisesRegex(ValueError, "changed index"):
            reader.restore(self.base/"untrusted")
        index.write_bytes(manifest)
        for i in (0, 1, -1):
            entry = json.loads(manifest)["entries"][i]
            for offset in (0, entry["packed"]//2, entry["packed"] - 1):
                broken = bytearray(payload)
                broken[entry["offset"] + offset] ^= 1
                path.write_bytes(broken)
                with self.assertRaises(ValueError):
                    reader.read(entry["path"])
                with self.assertRaises(ValueError):
                    reader.verify()
                # Reading one good member makes no claim about the rest.
                self.assertEqual(reader.read("2"), bytes([2]) * 4096)
        with self.assertRaises(ValueError):
            reader.restore(self.base/"partial")
        self.assertFalse((self.base/"partial/public").exists())
        for wrong in (payload[:-1], payload+b"x"):
            path.write_bytes(wrong)
            with self.assertRaises(ValueError):
                reader.read("0")
        path.write_bytes(payload)
        for change in (dict(size=False), dict(size=42), dict(packed=0), dict(offset=True), dict(path="/foreign"),
                       dict(path="a/../b"), dict(path="1"), dict(mode=0o4777), dict(sha256="1"*64)):
            altered = json.loads(manifest)
            altered["entries"][0].update(change)
            index.write_bytes(archive.encode(altered))
            with self.assertRaises(ValueError):
                archive.PublicArchive(self.dest, sha256(index.read_bytes()).hexdigest()).verify()
        # Even a newly pinned outer file cannot attach a second gzip member.
        altered = json.loads(manifest)
        entry = altered["entries"][-1]
        extra = compress(b"")
        path.write_bytes(payload+extra)
        altered["bytes"] += len(extra)
        entry["packed"] += len(extra)
        entry["packed_sha256"] = sha256(payload[entry["offset"]:]+extra).hexdigest()
        index.write_bytes(archive.encode(altered))
        with self.assertRaises(ValueError):
            archive.PublicArchive(self.dest, sha256(index.read_bytes()).hexdigest()).verify()

    def test_fail_closed_on_races_foreign_blobs_symlinks_and_non_regular_files(self):
        self.supervision("FINISHED")
        self.write("checks/a", b"old")
        original = archive.write_gzip

        def changed(*args, **options):
            original(*args, **options)
            self.write("checks/a", b"new")

        with patch.object(archive, "write_gzip", changed), self.assertRaisesRegex(ValueError, "changed"):
            self.pack()
        self.assertFalse((self.dest/archive.INDEX).exists())
        self.dest = self.base/"links"
        (self.public/"alias").symlink_to(self.public/"checks")
        with self.assertRaises(ValueError):
            self.pack()
        (self.public/"alias").unlink()
        os.mkfifo(self.public/"pipe")
        with self.assertRaises(ValueError):
            self.pack()
        (self.public/"pipe").unlink()
        self.write("blobs/" + "a"*64, b"x")
        with self.assertRaisesRegex(ValueError, "unbound"):
            self.pack()

    def running_case(self):
        from tests.python.test_v14_public_evidence import VerifiedLedgerTests

        sample = VerifiedLedgerTests()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        self.public = sample.public
        self.supervision("RUNNING")
        before, after = sample.before, sample.after
        self.write("learning/session.json", dict(raw_action_dispatch_version=1, paid_check_version=1,
                   source_capability_version=1, source_semantics_version=1, cognitive_closure_version=32))
        self.write("predictions/" + before["command_ref"] + ".json", dict(action=before["action"]))
        ref = after["command_ref"]
        path = "decisions/" + ref + ".json"
        decision = json.loads((self.public/path).read_bytes())
        decision["paid_check_version"] = 1
        key = self.write(path, decision)
        after["dispatch"]["decision_sha256"] = key
        self.write("events/" + after["event_id"] + ".json", after)
        command = json.loads((self.public/"commands"/(ref + ".json")).read_bytes())
        command["dispatch"] = after["dispatch"]
        self.write("commands/" + ref + ".json", command)
        self.write("learning/paid-checks/" + ref + ".json", dict(version=1, command=ref, event=after["event_id"],
                   before=after["before_ref"], response=after["response_blob"], decision=key,
                   check=sha256((self.public/sample.check).read_bytes()).hexdigest()))
        parent = None
        for event, phase in ((before, "settled"), (before, "dispatch"), (after, "settled")):
            parent = sample.blob(dict(event=event["event_id"], sequence=event["sequence"], parent=parent,
                                 response=event["response_blob"],
                                 changes=dict(phase=phase), cognitive_progress=dict(completed=event["event_id"])))
            self.write("learning/cognitive-journal/" + event["event_id"] + "-" + phase + ".json", dict(manifest=parent))
        self.write("learning/cognitive-current.json", dict(manifest=parent))
        return before, after

    def test_running_prefix_has_no_future_mutable_root_or_claim_to_full_recovery(self):
        from scripts.check_v13_process import check_command_binding

        _, event = self.running_case()
        with self.assertRaises(ValueError):
            self.pack()
        for paid in (0, False, -1, 2):
            with self.assertRaises(ValueError):
                self.pack(paid=paid)
        self.write("checks/c000000003.json", b"unpaid")
        reader = self.pack(paid=1)
        report = reader.verify(public=self.public)
        self.assertEqual(report["source"]["scope"], archive.PAID)
        self.assertEqual(report["source"]["paid"], 1)
        restored = reader.restore(self.base/"prefix")
        self.assertEqual(restored.name, "paid-files")
        for path in ("checks/c000000003.json", "learning/cognitive-current.json", "supervision.json"):
            with self.assertRaises(KeyError):
                reader.read(path)
            self.assertFalse((restored/path).exists())
        name = event["command_ref"] + ".json"
        check_command_binding(restored, event, "game")
        decision, prediction = read_public_decision_and_prediction(restored, name)
        self.assertEqual(event["action"], prediction["action"])
        checked_payment_seal(restored, json.loads(reader.read("learning/session.json")), decision, event,
                             reader.read("decisions/"+name, digest_only=True), reader.read("checks/"+name, digest_only=True))
        self.write("checks/c000000003.json", b"unrelated")
        self.assertEqual(report, reader.verify(public=self.public))
        self.write("checks/"+name, b"changed")
        with self.assertRaises(ValueError):
            reader.verify(public=self.public)
        self.dest = self.base/"changed"
        with self.assertRaises(ValueError):
            self.pack(paid=1)

    def test_published_but_uncommitted_journal_and_pending_payment_are_invalid(self):
        _, event = self.running_case()
        path = self.public/"learning/paid-checks"/(event["command_ref"] + ".pending")
        path.write_bytes(b"pending")
        with self.assertRaises(ValueError):
            self.pack(paid=1)
        path.unlink()
        cursor = json.loads((self.public/"learning/cognitive-current.json").read_bytes())
        root = json.loads((self.public/"blobs"/cursor["manifest"]).read_bytes())
        fake = dict(root, parent=None)
        data = json.dumps(fake).encode()
        key = sha256(data).hexdigest()
        self.write("blobs/" + key, data)
        self.write("learning/cognitive-current.json", dict(manifest=key))
        with self.assertRaisesRegex(ValueError, "uncommitted"):
            self.pack(paid=1)
