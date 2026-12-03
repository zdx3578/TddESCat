import contextlib
import errno
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tddesc_tools.storage import DISK_REPORT, disk_usage, record_disk_usage, report_disk_usage


class RunStorageTest(unittest.TestCase):
    def test_disk_usage_scans_once_and_counts_real_blocks(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            logs = root / "logs"
            logs.mkdir()
            (logs / "worker.log").write_bytes(b"worker")
            artifact = root / "sparse.journal"
            with artifact.open("wb") as stream:
                stream.seek(8 * 1024**2)
                stream.write(b"e")
            os.link(artifact, logs / "same-inode.log")
            os.link(logs / "worker.log", logs / "rotated.log.1")
            (root / "not-traversed").symlink_to(root, target_is_directory=True)
            (root / DISK_REPORT).write_text("previous measurement")
            scanned = []
            original = os.scandir

            def scandir(fd):
                scanned.append(os.fstat(fd).st_ino)
                return original(fd)

            with patch.object(os, "scandir", side_effect=scandir):
                result = disk_usage(root)
            self.assertCountEqual(scanned, [root.stat().st_ino, logs.stat().st_ino])
            self.assertTrue(result["scan_complete"])
            self.assertEqual(result["file_count"], 4)
            self.assertEqual(result["unique_file_count"], 2)
            self.assertEqual(result["symlink_count"], 1)
            self.assertEqual(result["logs"]["logical_bytes"], len(b"worker"))
            self.assertEqual(result["artifacts"]["logical_bytes"], artifact.stat().st_size)
            self.assertEqual(result["artifacts"]["allocated_bytes"], artifact.stat().st_blocks * 512)
            self.assertGreaterEqual(result["filesystem"]["available_bytes"], 0)

    def test_partial_scan_reports_unreadable_entries_even_when_run_stops(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            blocked = root / "blocked"
            blocked.mkdir()
            (blocked / "hidden").touch()
            (root / "solver.log").write_text("existing")
            original = os.scandir
            inode = blocked.stat().st_ino

            def scandir(fd):
                if os.fstat(fd).st_ino == inode:
                    raise PermissionError(errno.EACCES, "simulated denied traversal")
                return original(fd)

            output = io.StringIO()
            with patch.object(os, "scandir", side_effect=scandir), contextlib.redirect_stderr(output):
                with self.assertRaises(KeyboardInterrupt):
                    with record_disk_usage(root):
                        raise KeyboardInterrupt()
            result = json.loads((root / DISK_REPORT).read_bytes())
            self.assertFalse(result["scan_complete"])
            self.assertEqual(result["file_count"], 1)
            self.assertEqual(result["errors"][0]["path"], "blocked")
            self.assertIn("DISK_USAGE ", output.getvalue())
            self.assertIsNotNone(result["filesystem"])

    def test_missing_directory_keeps_the_filesystem_and_stderr_report(self):
        with TemporaryDirectory() as directory, contextlib.redirect_stderr(io.StringIO()):
            target = Path(directory) / "not-created"
            result = report_disk_usage(target)
            self.assertFalse(result["scan_complete"])
            self.assertIsNotNone(result["filesystem"])
            self.assertIn("report_write_error", result)
            self.assertFalse(target.exists())

    def test_nested_case_is_accounted_for_by_its_parent_run(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            case = root / "checked"
            case.mkdir()
            with patch.dict(os.environ, {"TDDESC_STORAGE_PARENT": str(root)}):
                with record_disk_usage(case):
                    (case / "process.log").touch()
            self.assertFalse((case / DISK_REPORT).exists())
            self.assertEqual(disk_usage(root)["logs"]["files"], 1)
