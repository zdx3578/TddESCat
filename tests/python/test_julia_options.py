from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tddesc_tools.public_run import _solver_arguments
from scripts.v14_public_validation import check_click_withdrawal, same_public_projection


class NativeJuliaOptions(unittest.TestCase):
    def test_click_withdrawal_is_an_exact_session_override(self):
        option = dict(max_ordinary_actions=10, withdraw_click_sequence=9)
        session = dict(response_operator_version=44, frozen=False, withdraw_click_sequence=9)
        check_click_withdrawal(option, session)
        check_click_withdrawal({}, {})
        for settings, actual in (({}, session), (option, {}), (option, dict(session, frozen=True)),
                                 (dict(option, max_ordinary_actions=False), session),
                                 (option, dict(session, response_operator_version=43)),
                                 (option, dict(session, withdraw_click_sequence=8)),
                                 (dict(option, withdraw_click_sequence=1), dict(session, withdraw_click_sequence=True))):
            with self.assertRaises(ValueError):
                check_click_withdrawal(settings, actual)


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
            pin = dict(mode="no_retention")
            search = live.split("julia_opt_level")[0] + 'unified_search_mode="no_retention"\n'
            (root/"agent.toml").write_text(search)
            self.assertTrue(same_public_projection(template, root, "test", ordinary_cap=3, search_configuration=pin))
            self.assertFalse(same_public_projection(template, root, "test", ordinary_cap=3))
            self.assertFalse(same_public_projection(template, root, "test", ordinary_cap=3,
                                                    search_configuration=dict(mode="full")))
            (root/"agent.toml").write_text(live)
            for cap in (None, 1, False):
                self.assertFalse(matches(allowed, cap))
            for overrides in ({}, {"julia_opt_level": 0}, dict(allowed, julia_opt_level=False),
                              dict(allowed, julia_opt_level=1), dict(allowed, julia_trace_compile=1),
                              dict(allowed, max_ordinary_actions=3)):
                self.assertFalse(matches(overrides))
            (root / "agent.toml").write_text(live.replace("level=0", "level=false"))
            self.assertFalse(matches(allowed))
            withheld = dict(allowed, withhold_motion_grant_sequence=2)
            (root / "agent.toml").write_text(live + "withhold_motion_grant_sequence=2\n")
            self.assertTrue(matches(withheld))
            self.assertFalse(matches(withheld, None))
            self.assertFalse(matches(allowed))
            self.assertFalse(matches(dict(withheld, withdraw_click_sequence=2)))
            withheld = dict(allowed, withhold_motion_priority_sequence=2)
            (root / "agent.toml").write_text(live + "withhold_motion_priority_sequence=2\n")
            self.assertTrue(matches(withheld))
            self.assertFalse(matches(withheld, None))
            self.assertFalse(matches(dict(withheld, withhold_motion_grant_sequence=2)))
            self.assertFalse(matches(dict(withheld, withhold_regulation_sequence=2)))
            self.assertFalse(matches(dict(withheld, withdraw_click_sequence=2)))
            withheld = dict(allowed, withhold_regulation_sequence=2)
            (root / "agent.toml").write_text(live + "withhold_regulation_sequence=2\n")
            self.assertTrue(matches(withheld))
            self.assertFalse(matches(dict(withheld,withhold_motion_grant_sequence=2)))
            self.assertFalse(matches(dict(withheld,withdraw_click_sequence=2)))
            withdrawal = dict(allowed, withdraw_click_sequence=2)
            (root / "agent.toml").write_text(live + "withdraw_click_sequence=2\n")
            self.assertTrue(matches(withdrawal))
            self.assertFalse(matches(withdrawal, None))
            self.assertFalse(matches(allowed))
            for v in (0, -1, True, 3, 2**63):
                self.assertFalse(matches(dict(allowed, withdraw_click_sequence=v)))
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
