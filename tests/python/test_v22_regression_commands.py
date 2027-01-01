"""A command name is also its immutable receipt identity."""
import ast
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import v22_capabilities as audit, v22_regression as runner


SOURCE = Path(runner.__file__).read_bytes()


class RegressionCommands(unittest.TestCase):
    def test_guard_registered_once(self):
        body = next(x for x in ast.walk(ast.parse(SOURCE))
                    if isinstance(x, ast.FunctionDef) and x.name == "regression")
        self.assertEqual(sum(isinstance(x, ast.Constant) and x.value == "v22_guard_offsets"
                             for x in ast.walk(body)), 1)

    def test_directed_orders_are_pinned_before_replaying(self):
        with TemporaryDirectory() as directory:
            checks = object.__new__(runner.Checks)
            checks.root = Path(directory)
            name = "directed-receipts"
            path = checks.root/"directed-orders.json"
            path.write_bytes(b"[]")
            command = ["python", "-B", "-m", "unittest", "-v",
                       "tests.python.test_v22_directed_receipts.Directed"]
            class BeforeLaunch(Exception):
                pass
            with patch.object(runner, "save", side_effect=BeforeLaunch) as capture, self.assertRaises(BeforeLaunch):
                checks.run(name, command, env={"TDDE_DIRECTED_CASES": str(path)})
            _, item = capture.call_args.args
            self.assertEqual(item["paired"], {path.name: runner.file_digest(path)})
            self.assertEqual(set(item["paired"]), audit.PAIRED_RECEIPTS[name][1])

    def test_inventory(self):
        julia, commands = audit.regression_commands(SOURCE)
        self.assertTrue({"julia-v22_kernel", "julia-v22_guard_offsets"} <= julia < commands)
        self.assertTrue({"gap", "transport", "unittest", "compute", "reuse-receipts"} <= commands)

    def test_collisions_across_stages_and_arguments(self):
        for name, extra in (("julia-v22_guard_offsets", '("v22_guard_offsets", out/"other"),'),
                            ("julia-v22_kernel", '("v22_kernel",),')):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                audit.regression_commands(SOURCE.replace(b"suites = [", b"suites = [\n            "+extra.encode()))
        for name in ("gap", "transport", "julia-v22_kernel", "reuse-receipts"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                audit.regression_commands(SOURCE.replace(b"self.parallel([",
                    ('self.run("'+name+'", [])\n        self.parallel([').encode(), 1))

    def test_invalid_inventory_stops_before_any_dispatch(self):
        checks = object.__new__(runner.Checks)
        with patch.object(audit, "regression_commands", side_effect=ValueError("conflict")), \
                patch.object(checks, "parallel") as dispatch, self.assertRaisesRegex(ValueError, "conflict"):
            checks.regression()
        dispatch.assert_not_called()
