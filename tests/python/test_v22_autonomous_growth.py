"""The experiment scheduler may neither leak controls into acceptance nor silently replace evidence."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import v22_autonomous_growth as growth, v22_acceptance as main
from scripts import v22_growth_controls as controls, v22_chain_review as chain
from scripts import v22_unified_search as search


class Registration(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.profile = growth.settings()
        self.games = main.plan()[0]

    def test_order_and_explicit_links(self):
        calls = growth.commands(self.root, self.root/"data", self.root/"papers", "a"*40, 3)
        self.assertEqual(list(calls), ["protocol", *chain.ORDER, "review"])
        self.assertEqual(calls["protocol"][-2:], ["scripts.v22_protocol", "--check"])
        for stage in chain.ORDER:
            argv = calls[stage]
            self.assertEqual(argv[argv.index("--stage")+1], stage)
            self.assertEqual(argv[argv.index("--output")+1], str(self.root/stage))
            self.assertEqual(argv[argv.index("--jobs")+1], "3")
            self.assertEqual(argv[argv.index("--bundle")+1], str(self.root/"data"))
            if stage in ("constructions", "refine", "intervention", "transfer"):
                parent = {"intervention":"public50", "transfer":"public300"}.get(stage, "derived")
                self.assertEqual(argv[argv.index("--source")+1], str(self.root/parent))
            else:
                self.assertNotIn("--source", argv)
        review = calls["review"]
        self.assertIn("--require-complete", review)
        self.assertEqual([review[i+1] for i,v in enumerate(review) if v=="--stage"],
                         [str(self.root/stage) for stage in chain.ORDER])

    def test_randomization_every_game_every_mode_once(self):
        table = controls.waves(self.games, self.profile)
        self.assertEqual(table, controls.waves(self.games, self.profile))
        self.assertEqual(len(table), 4)
        for wave in table:
            self.assertCountEqual(wave, self.games)
            totals = [list(wave.values()).count(mode) for mode in controls.MODES]
            self.assertEqual(sorted(totals), [6, 6, 6, 7])
        for game in self.games:
            self.assertCountEqual([wave[game] for wave in table], controls.MODES)
        with self.assertRaises(ValueError):
            controls.waves([*self.games[1:], self.games[1]], self.profile)
        with self.assertRaises(ValueError):
            controls.waves(self.games, dict(self.profile, controls=["full"]))

    def test_only_native_mode_can_run_formally(self):
        with patch.dict(os.environ, {"TDDESCAT_SEARCH_MODE":"no_failure"}), patch.object(main, "Context") as ctx:
            with self.assertRaisesRegex(ValueError, "research"):
                main.run(None)
            ctx.assert_not_called()
            with self.assertRaisesRegex(ValueError, "research"):
                growth.guard()
        with patch.dict(os.environ, {"TDDESCAT_SEARCH_MODE":"full"}):
            with self.assertRaises(RuntimeError):
                with controls.mode("no_retention"):
                    self.assertEqual(os.environ["TDDESCAT_SEARCH_MODE"], "no_retention")
                    raise RuntimeError()
            self.assertEqual(os.environ["TDDESCAT_SEARCH_MODE"], "full")

    def test_session_must_be_bound_to_launch_for_all_attempts(self):
        public = self.root/"public"
        (public/"learning").mkdir(parents=True)
        decl = dict(unified_search_mode="no_opportunity", unified_search_version=2,
                    unified_search_build="a"*64, search_experiment_version=1, search_experiment_mode="no_opportunity")
        session = dict(decl, frozen=False)
        path = public/"learning/session.json"
        path.write_text(json.dumps(session))
        search.verify_launch(public, decl)
        for key, value in dict(unified_search_mode="full", unified_search_version=1,
                               unified_search_build="b"*64, search_experiment_version=True,
                               search_experiment_mode="full", frozen=True).items():
            path.write_text(json.dumps(dict(session, **{key:value})))
            with self.assertRaises(ValueError, msg=key):
                search.verify_launch(public, decl)
        path.write_text(json.dumps(session))
        with self.assertRaises(ValueError):
            search.verify_launch(public, {})
        with self.assertRaises(ValueError):
            search.verify_launch(public, dict(decl, search_experiment_mode="no_retention"))

    def test_research_difference_is_the_switch_alone(self):
        full = dict(unified_search_mode="full", search_experiment_mode="full", budget=50, commit="a"*40)
        candidate = dict(full, unified_search_mode="no_retention", search_experiment_mode="no_retention")
        controls.validate_peer(full, candidate, "no_retention")
        for edit in [dict(budget=300),dict(search_experiment_mode="full"),dict(commit="b"*40),dict(extra="test")]:
            with self.assertRaises(ValueError):
                controls.validate_peer(full, dict(candidate, **edit), "no_retention")

    def test_program_failure_blocks_downstream_even_if_log_exists(self):
        shell = [main.sys.executable, "-c", "raise SystemExit(3)"]
        with self.assertRaisesRegex(RuntimeError, "protocol"):
            growth.invoke(self.root, "protocol", shell)
        self.assertEqual(json.loads((self.root/"protocol.command.json").read_text())["returncode"], 3)
        with self.assertRaises(FileExistsError):
            growth.invoke(self.root, "protocol", shell)
