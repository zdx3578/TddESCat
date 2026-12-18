"""Exercise host supervision with an actual local process and no game commands."""
from io import StringIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from tddesc_tools.public_run import supervised_solver
from tddesc_tools.review_service import ReviewService


class NativeSupervisor(unittest.TestCase):
    def test_monitor_startup_exception_terminates_child(self):
        with TemporaryDirectory() as directory:
            runtime = {"julia_cache": {"depot": directory}}
            with self.assertRaisesRegex(RuntimeError, "startup"):
                with supervised_solver(runtime, "solver", [sys.executable, "-I", "-c", "import time; time.sleep(10)"]) as child:
                    self.assertIsNone(child.poll())
                    raise RuntimeError("startup")
            self.assertIsNotNone(child.returncode)
            self.assertNotEqual(child.returncode, 0)

    def test_native_cpu_capacity(self):
        with TemporaryDirectory() as directory:
            service = ReviewService(Path(directory), {"max_workers": 2}, StringIO(), None)
            available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
            self.assertEqual(service.limit, min(available, 2))
