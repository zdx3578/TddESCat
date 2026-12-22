"""The cold start and resume must use the same checkout as the online window reader."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.python.v14_native_online_resume import ROOT, supervisor


class ResumeEntry(unittest.TestCase):
    def test_checkout_and_late_window_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            case = Path(directory)
            (case / "grade").mkdir()
            for resume in (False, True):
                with patch("subprocess.Popen") as start, supervisor(case, 1, resume=resume):
                    cmd = start.call_args.args[0]
                self.assertEqual(cmd[:4], [sys.executable, "-I", str(ROOT / "scripts/run.py"), "public-run"])
                self.assertEqual("--resume-online" in cmd, resume)
                self.assertEqual(start.call_args.kwargs["cwd"], ROOT)
            # Match the supervisor's clean interpreter. Test lazy imports after
            # the launcher's argument parser has returned, from a foreign cwd.
            code = """
import runpy, sys
from pathlib import Path
sys.argv.pop(0)
root = Path(sys.argv[0]).parents[1]
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
except SystemExit as error:
    assert error.code == 0
from scripts.v14_public_prefix import read_public_file
from tddesc_tools.window_observer import watch_public_windows
for fn in (read_public_file, watch_public_windows):
    assert Path(sys.modules[fn.__module__].__file__).resolve().is_relative_to(root)
"""
            subprocess.run([*cmd[:2], "-c", code, *cmd[2:4], "--help"], cwd=directory, check=True,
                           stdout=subprocess.PIPE)
