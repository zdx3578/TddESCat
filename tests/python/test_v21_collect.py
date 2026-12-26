from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v21_collect import AGENT, BUDGET, COMMON_PROFILE, arguments, budget, collect, collect_one, plan
from scripts.v21_scoped_claims import check_scoped_withdrawal, parse_withdrawal


class NativeSuite(unittest.TestCase):
    def test_isolation_margin_only_changes_budget(self):
        ids, bundle = plan()
        game = ids[0]
        limit = budget(COMMON_PROFILE)
        self.assertGreater(limit, 300)
        default = arguments("diagnostic", game, Path("case"), Path("audit"), bundle=bundle)
        extended = arguments("diagnostic", game, Path("case"), Path("audit"), bundle=bundle, limit=limit)
        self.assertEqual([(a, b) for a, b in zip(default, extended, strict=True) if a != b],
                         [("300", str(limit))])

    def test_sealed_common_runtime(self):
        from scripts.v21_capture_identity import COMMON_AGENT, PROFILE, runtime_template
        from unittest.mock import patch

        self.assertEqual(runtime_template(PROFILE), AGENT)
        self.assertEqual(runtime_template(COMMON_PROFILE), COMMON_AGENT)
        games, source = plan()
        passed = arguments("diagnostic", games[0], Path("captures"), Path("out"), bundle=source,
                           limit=budget(COMMON_PROFILE), agent=runtime_template(COMMON_PROFILE))
        self.assertEqual(passed[passed.index("--agent")+1], str(COMMON_AGENT))
        self.assertNotIn("--julia-opt-level", passed)
        self.assertEqual(passed[passed.index("--budget")+1], "375")
        with TemporaryDirectory() as folder:
            changed = Path(folder) / "changed.toml"
            with patch("scripts.v21_capture_identity.COMMON_AGENT", changed):
                for old, new in [("level = 1", "level = true"), ("8589934592", "20"),
                                 ("relation_guards = true", "relation_guards = false")]:
                    changed.write_text(COMMON_AGENT.read_text().replace(old, new))
                    with self.assertRaisesRegex(ValueError, "common runtime"):
                        runtime_template(COMMON_PROFILE)

    def test_unchanged_native_public_entry(self):
        ids, bundle = plan()
        self.assertEqual(25, len(set(ids)))
        self.assertEqual(300, BUDGET)
        for game in ids:
            dest = Path("/captures") / game
            report = Path("/reports") / game
            cmd = arguments("diagnostic", game, dest, report, bundle=bundle)
            self.assertEqual(cmd[4:], ["scripts.v14_public_validation", "diagnostic", "--game", game, "--budget",
                                       "300", "--agent", str(AGENT), "--bundle", str(bundle), "--output", str(dest)])
            run = arguments("verify-diagnostic", game, dest, report)
            self.assertEqual(run[-4:], ["--check-windows", "--recheck-context", "--recheck-categories",
                                       "--recheck-discovery"])
            with self.assertRaises(ValueError):
                arguments("action-categories", game, dest, report)
            selected = dest / game / "transport-retry" / "public"
            for stage in ("action-categories", "windows"):
                self.assertIn(str(selected), arguments(stage, game, dest, report, public=selected))

    def test_failed_or_foreign_cases_are_never_restarted_or_truncated(self):
        ids, bundle = plan()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            logs, captures = path / "logs", path / "captures"
            logs.mkdir()
            captures.mkdir()
            calls = []

            def before_transport(stage, argv, output):
                calls.append(stage)
                return 1

            r = collect_one(ids[0], captures, logs, bundle, execute=before_transport)
            self.assertEqual(r["status"], "unsealed")
            self.assertEqual(r["stages"], {"diagnostic": 1})
            original = captures / ids[1]
            original.mkdir()
            r = collect_one(ids[1], captures, logs, bundle, execute=before_transport)
            self.assertEqual(r["status"], "failed")
            self.assertEqual(calls, ["diagnostic"])
            self.assertTrue(original.exists())
            with self.assertRaises(ValueError):
                collect(captures, logs)
            with self.assertRaises(ValueError):
                collect(path / "c", path / "c" / "same")

    def test_only_one_use_in_a_bounded_session(self):
        key = "9/" + "c" * 64
        options = dict(max_ordinary_actions=10, withdraw_scoped_use=key)
        session = dict(frozen=False, scoped_use_version=2, withdraw_scoped_use=key)
        self.assertEqual(parse_withdrawal(key), (9, "c" * 64))
        self.assertIsNone(check_scoped_withdrawal(options, session))
        for invalid in (False, None, "1/a", key + "\n", key.upper(), "0/" + "d" * 64, "9" * 21 + "/" + "f" * 64):
            with self.assertRaises(ValueError):
                parse_withdrawal(invalid)
        for opt, config in (({}, session), (options, dict(session, frozen=True)),
                            (dict(options, withdraw_click_sequence=4), session),
                            (dict(options, max_ordinary_actions=True), session),
                            (options, dict(session, withdraw_scoped_use="5/" + "a" * 64))):
            with self.assertRaises(ValueError):
                check_scoped_withdrawal(opt, config)
