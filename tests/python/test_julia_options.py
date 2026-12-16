from pathlib import Path
import unittest

from tddesc_tools.public_run import _solver_arguments


class NativeJuliaOptions(unittest.TestCase):
    def test_compiler_timing_is_explicit_and_cold_only(self):
        def flags(*, resume=False, recovery=False, **execution):
            return _solver_arguments(Path("."), {"julia": {"executable": "julia"}},
                                     "agent.toml", Path("public"), dict(execution=execution),
                                     recovery=recovery, resume=resume)

        for option in ("--trace-compile=stderr", "--trace-compile-timing"):
            self.assertNotIn(option, flags())
            self.assertIn(option, flags(julia_trace_compile=True))
            self.assertNotIn(option, flags(julia_trace_compile=True, recovery=True))
            self.assertNotIn(option, flags(julia_trace_compile=True, resume=True))
        for trace in (1, 0, "true", None):
            with self.assertRaises(ValueError):
                flags(julia_trace_compile=trace)

    def test_explicit_level_is_part_of_the_actual_command(self):
        def flags(**execution):
            return _solver_arguments(Path("."), {"julia": {"executable": "julia"}},
                                     "agent.toml", Path("public"), dict(execution=execution), recovery=False)
        self.assertFalse(any(str(arg).startswith("--optimize=") for arg in flags()))
        for level in range(4):
            command = flags(julia_opt_level=level)
            self.assertLess(command.index(f"--optimize={level}"), command.index("--startup-file=no"))
        for level in (-1, 4, False, 0.0, "0", None):
            with self.assertRaises(ValueError):
                flags(julia_opt_level=level)
