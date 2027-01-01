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

    def test_launch_timings_are_pinned_only_for_public_queues(self):
        games = ["one", "two", "three"]
        source = self.root/"history"
        for g, elapsed in zip(games, (3, 5, 5)):
            f = source/g/"diagnostic.command.json"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps(dict(start_ns=10, end_ns=10+elapsed, verdict="unrelated")))
        queue = growth.queue_for(games, source)
        self.assertEqual(queue["order"], ["two", "three", "one"])
        self.assertNotIn("unrelated", json.dumps(queue))
        self.assertIsNone(growth.queue_for(games, None))
        calls = growth.commands(self.root, self.root/"bundle", self.root/"papers", "a"*40, 3, queue)
        for name, argv in calls.items():
            if name in main.PUBLIC:
                self.assertEqual(argv[-2:], ["--dispatch-history", str(source)])
            else:
                self.assertNotIn(str(source), argv)
        f.write_text(json.dumps(dict(start_ns=10, end_ns=21)))
        self.assertNotEqual(growth.queue_for(games, source), queue)

    def test_recheck_observed_starts_and_sealed_order_without_old_captures(self):
        games = ["one", "two"]
        stage = self.root/"public50"
        checks = stage/"checks"
        checks.mkdir(parents=True)
        growth.check_queue(stage, games, None)
        plan = dict(policy="longest_processing_time_first", source="/earlier",
                    elapsed_ns={"one": 1, "two": 2}, order=games[::-1])
        stamp = chain.write(checks, "schedule.json", plan)
        chain.write(stage, "status.json", dict(summary=dict(schedule=stamp)))
        journal = dict(decisions=[dict(start=games[::-1])], completed=games)
        chain.write(checks, "dispatch.json", journal)
        growth.check_queue(stage, games, plan)
        for wrong in (None, dict(plan, order=games), dict(plan, elapsed_ns={"one": True, "two": 2})):
            with self.assertRaises(ValueError):
                growth.check_queue(stage, games, wrong)
        (checks/"dispatch.json").write_text(json.dumps(dict(journal, decisions=[dict(start=games)])))
        with self.assertRaises(ValueError):
            growth.check_queue(stage, games, plan)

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

    def test_mode_is_a_profile_setting_even_when_legacy_environment_is_present(self):
        from scripts import v22_search_config as cfg
        source = main.read(main.PROFILE)
        with patch.dict(os.environ, {"TDDESCAT_SEARCH_MODE":"no_failure"}):
            self.assertEqual(cfg.select(source, "public50"), "full")
            for name in controls.MODES:
                self.assertEqual(cfg.select(source, "public50", name), name)
                with self.assertRaises(ValueError):
                    cfg.select(source, "public300", name)
            self.assertEqual(os.environ["TDDESCAT_SEARCH_MODE"], "no_failure")
            from tddesc_tools.isolation import role_environment
            self.assertNotIn("TDDESCAT_SEARCH_MODE", role_environment(main.runtime_paths(main.ROOT), "solver"))
        for illegal in ("shadow", "disabled", True):
            with self.assertRaises(ValueError):
                cfg.select(source, "public50", illegal)
        with self.assertRaises(ValueError):
            cfg.select(dict(source, unified_search_mode="no_discovery"), "public50")

    def test_mode_cannot_be_rebound_after_collection_opens(self):
        from scripts import v22_search_config as cfg
        from scripts.v21_collect import arguments
        game, agent = self.games[0], self.root/"template.toml"
        identity = dict(game=game, ordinary_action_budget=50, git_commit="a"*40, agent_template="b"*64,
                        solver_sources="c"*64)
        seal = dict(unified_search_mode="no_failure", search_experiment_mode="no_failure",
                    search_config_version=1, games=self.games, budget=50, commit="a"*40, agent="b"*64,
                    launch_build=dict(source_sha256="c"*64))
        capture = self.root/game
        manifest = self.root/"collection-start.json"
        manifest.write_text(json.dumps(seal))
        argv = arguments("diagnostic", game, capture, self.root, bundle=self.root, agent=agent, seal=seal, limit=50)
        self.assertEqual(argv[-3], str(manifest))
        pin = cfg.read_pin(manifest, argv[-1], capture, agent, identity)
        self.assertEqual(pin["mode"], "no_failure")
        cfg.check_pin(seal, dict(identity, search_configuration=pin))
        for field, changed in dict(game="other", git_commit="d"*40, ordinary_action_budget=51,
                                   agent_template="e"*64, solver_sources="f"*64).items():
            with self.assertRaises(ValueError):
                cfg.read_pin(manifest, argv[-1], capture, agent, dict(identity, **{field:changed}))
        for changed in (dict(search_experiment_mode="full"), dict(search_config_version=True),
                        dict(unified_search_mode="full", search_experiment_mode="full")):
            alt = dict(seal, **changed)
            manifest.write_text(json.dumps(alt))
            with self.assertRaises(ValueError):
                cfg.read_pin(manifest, argv[-1], capture, agent, identity)
            with self.assertRaises(ValueError):
                cfg.check_pin(alt, dict(identity, search_configuration=pin))
        with self.assertRaises(ValueError):
            cfg.check_pin(seal, identity)
        with self.assertRaises(ValueError):
            cfg.check_pin({}, dict(identity, search_configuration=pin))
        cfg.check_pin({}, identity)

    def test_session_must_be_bound_to_launch_for_all_attempts(self):
        public = self.root/"public"
        (public/"learning").mkdir(parents=True)
        decl = dict(unified_search_mode="no_opportunity", unified_search_version=2,
                    unified_search_build="a"*64, search_experiment_version=1, search_experiment_mode="no_opportunity")
        session = dict(decl, frozen=False)
        path = public/"learning/session.json"
        path.write_text(json.dumps(session))
        search.verify_launch(public, decl)
        current = dict(decl, search_config_version=1)
        cfg = public/"agent.toml"
        cfg.write_text('[execution]\nunified_search_mode = "no_opportunity"\n')
        search.verify_launch(public, current)
        cfg.write_text('[execution]\nunified_search_mode = "full"\n')
        with self.assertRaises(ValueError):
            search.verify_launch(public, current)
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
