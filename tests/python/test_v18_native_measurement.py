"""Exercise actual current-user credentials and a tiny measured native child."""

import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tddesc_tools.isolation import check_build_access, host_policy, optional_time
from tddesc_tools.native_usage import peak_rss_kib


class NativeMeasurement(unittest.TestCase):
    def test_current_user_build_preflight(self):
        runtime = {"host_access": {"mode": "current_user"}}
        measured = check_build_access(Path.cwd(), runtime, [Path(__file__)])
        owner = host_policy(runtime)["solver"]
        self.assertEqual(measured["access_profile"], "current_user")
        self.assertIs(measured["filesystem_separation_verified"], False)
        self.assertEqual(measured["identity"], dict(uids=[owner["uid"]] * 3,
                                                    gids=[owner["gid"]] * 3,
                                                    groups=sorted(os.getgroups())))

    def test_child_exit_and_usage(self):
        with TemporaryDirectory() as base:
            report = Path(base) / "report"
            result = subprocess.run([*optional_time(report), sys.executable, "-I", "-S", "-c",
                                     "raise SystemExit(7)"], timeout=8, env={**os.environ, "LC_ALL": "C"})
            self.assertEqual(result.returncode, 7)
            match = re.search(r"Maximum resident set size \(kbytes\): (\d+)", report.read_text())
            self.assertIsNotNone(match)
            self.assertGreater(int(match.group(1)), 0)

    def test_filesystem_byte_units(self):
        from tddesc_tools.storage import disk_usage

        with TemporaryDirectory(prefix="native disk ") as base:
            (Path(base) / "sample").write_bytes(b"abc")
            report = disk_usage(base)
            self.assertTrue(report["scan_complete"], report["errors"])
            self.assertEqual(report["logical_bytes"], 3)
            sizes = report["filesystem"]
            volume = os.statvfs(base)
            self.assertLess(abs(sizes["capacity_bytes"] - volume.f_blocks * volume.f_frsize), 1024)
            self.assertGreater(sizes["available_bytes"], 0)
            self.assertGreater(sizes["used_bytes"], 0)

    def test_native_unit(self):
        self.assertEqual(peak_rss_kib(1025), 2 if sys.platform == "darwin" else 1025)
