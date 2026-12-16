from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tddesc_tools.public_run import _solver_arguments
from scripts.v14_public_validation import same_public_projection


class NativeJuliaOptions(unittest.TestCase):
    @patch("scripts.v14_public_validation.compute_paths", return_value={})
    def test_profile_needs_exact_explicit_bounded_options(self, _paths):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            template = root / "template.toml"
            base = '[learning]\nengine="/a"\npolicy_file="/b"\n[environment]\n'
            template.write_text(base + '[execution]\n')
            live = (base + 'game_id="test"\nbase_url="here"\n[compute]\n[execution]\n'
                    'max_ordinary_actions=3\njulia_opt_level=0\njulia_trace_compile=true\n')
            (root / "agent.toml").write_text(live)

            def matches(options, cap=3):
                return same_public_projection(template, root, "test", ordinary_cap=cap,
                                              diagnostic_overrides=options)

            allowed = dict(julia_opt_level=0, julia_trace_compile=True)
            self.assertTrue(matches(allowed))
            for cap in (None, 1, False):
                self.assertFalse(matches(allowed, cap))
            for overrides in ({}, {"julia_opt_level": 0}, dict(allowed, julia_opt_level=False),
                              dict(allowed, julia_opt_level=1), dict(allowed, julia_trace_compile=1),
                              dict(allowed, max_ordinary_actions=3)):
                self.assertFalse(matches(overrides))
            (root / "agent.toml").write_text(live.replace("level=0", "level=false"))
            self.assertFalse(matches(allowed))
            (root / "agent.toml").write_text(live + "extra=true\n")
            self.assertFalse(matches(allowed))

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
        self.assertFalse(any(str(arg).startswith("--heap-size-hint=") for arg in flags()))
        command = flags(solver_heap_hint_bytes=1342177280)
        self.assertLess(command.index("--heap-size-hint=1342177280"), command.index("--startup-file=no"))
        for hint in (0, False, -1, "12"):
            with self.assertRaises(ValueError):
                flags(solver_heap_hint_bytes=hint)
        for level in range(4):
            command = flags(julia_opt_level=level)
            self.assertLess(command.index(f"--optimize={level}"), command.index("--startup-file=no"))
        for level in (-1, 4, False, 0.0, "0", None):
            with self.assertRaises(ValueError):
                flags(julia_opt_level=level)
