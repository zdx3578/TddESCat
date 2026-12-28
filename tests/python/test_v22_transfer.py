"""The transfer comparison stops at the first divergent visible prefix."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]
from scripts.v21_collect import arguments, save
from scripts.v21_capture_identity import file_digest, attempt_ledger
from scripts.v22_transfer import compare, schedule, summarize, upstream, verify_plan, ARMS
from scripts.v22_transfer_target import prepare_target
from tests.bench.v22_transfer_review import check_pairing, paid_attempts, pair_boundary
from tests.bench.v22_transfer_evidence import build_identity, recorded_case, terminal


def manifest(games, stage="transfer"):
    settings = dict(stages=dict(public300=300, transfer=50, bootstrap_seed=220526), solver_protocol=56,
                    versions=dict(gap="gap", cap="cap", finsets_for_cap="fin"))
    verifier = dict(commit="a", dirty=False, scripts="digest")
    backend = dict(versions=["gap", "cap", "fin"])
    tools = dict(python="python", julia="julia", rustc="rustc", cargo="cargo")
    build = dict(source_sha256="h", runtime_config=dict(path="/runtime/config", sha256="runtime"),
                 toolchains=dict(tools, compute_python="compute"), locks={"Cargo.lock": "cargo"}, worker="worker")
    seal = dict(commit="a", profile="p", suite="s", games=games, agent="g", official=dict(games=dict.fromkeys(games)),
                scope="bounded_diagnostics", launch_build=build, budget=settings["stages"][stage], verifier=verifier,
                budget_source="config/v22_public25.toml#stages."+stage, native_action_category=backend,
                bundle="/official", build_root="/repo")
    return dict(stage=stage, source_sha256="h", source_tree="t", suite="s", agent="g", config=settings, backend=backend,
                verifier=verifier, profile="p", games=games, launch=seal, runtime="runtime", tools=tools, build_root="/repo")


def sample(arm, game, first):
    return dict(game=game, arm=arm, counts=dict(actions=3), rows=[
        dict(command=[0, -1, -1], prefix="start", after="reset", step=0, valid=False),
        dict(command=[1, -1, -1], prefix="reset", after="p", valid=True, step=1,
             changed=1, predicted=[[1, 2, 0, first]], correct=[[1, 2, 0, first]] if first == 4 else []),
        dict(command=[2, -1, -1], prefix="p", after="q", valid=True, step=2),
        dict(command=[1, -1, -1], prefix="q", after="r", valid=True, step=3)])


class Pairing(unittest.TestCase):
    def test_split(self):
        cold, sealed = sample("cold", "f", 3), sample("sealed", "f", 4)
        for mutation in ("same", "command", "response", "short"):
            with self.subTest(mutation=mutation):
                target = deepcopy(sealed)
                if mutation == "command":
                    target["rows"][2]["command"][0] = 4
                if mutation == "response":
                    target["rows"][2]["after"] = "new"
                if mutation == "short":
                    target["rows"] = target["rows"][:2]
                    target["counts"]["actions"] = 1
                result = compare(cold, target)
                rows = {"cold": cold["rows"], "sealed": target["rows"]}
                self.assertEqual(result, check_pairing("f", rows, result))
                for key, value in (("first_difference", {"kind": "command", "index": 228}),
                                   ("forecast_change", {"added_correct": 9}), ("usage", ["forged"]),
                                   ("unmatched", {"sealed": 1}), ("same_prefix", {}), ("aligned", {})):
                    with self.assertRaises(ValueError):
                        check_pairing("f", rows, dict(result, **{key: value}))
                reason, shared = pair_boundary(cold["rows"], target["rows"])
                self.assertEqual(shared, result["aligned"])
                self.assertEqual(reason, (result["first_difference"] or {}).get("kind"))
                self.assertEqual(result["aligned"]["actions"], 3 if mutation == "same" else 1)
                self.assertEqual(result["forecast_change"]["removed_wrong"], 1)
                self.assertEqual(result["forecast_change"]["added_correct"], 1)
                self.assertEqual(result["unmatched"]["cold"], 0 if mutation == "same" else 2)
        sealed["rows"][2]["prefix"] = "wrong"
        with self.assertRaises(ValueError):
            compare(cold, sealed)

    def test_raw_payments(self):
        with tempfile.TemporaryDirectory() as tmp:
            captures = Path(tmp)
            game = "new-build"
            folder = captures/game/game
            first = folder/"public"/"commands"
            retry = folder/"transport-retry"/"public"/"commands"
            for path in (first, retry):
                path.mkdir(parents=True)
                save(path/"c01.json", dict(command_id="c01", completion="confirmed", kind="reset"))
                save(path/"c02.json", dict(command_id="c02", completion="confirmed", kind="action"))
            initial = attempt_ledger(captures/game, game, "transport-retry")
            selected, counts = paid_attempts(captures, game, initial)
            self.assertEqual((selected, counts["charged_actions"], counts["resets"]), (retry.parent, 2, 2))
            for arm in (first, retry):
                path = arm/"c02.json"
                saved = path.read_bytes()
                path.write_bytes(saved+b" ")
                with self.assertRaises(ValueError):
                    paid_attempts(captures, game, initial)
                path.write_bytes(saved)
            initial[0]["charged_actions"] = 0
            with self.assertRaises(ValueError):
                paid_attempts(captures, game, initial)

    def test_order(self):
        games = [f"f{i}-revision" for i in range(25)]
        order = schedule(games, 4)
        self.assertEqual(order, schedule(games[::-1], 4))
        self.assertIn(sum(r["arms"][0] == "cold" for r in order), (12, 13))
        self.assertNotEqual(order, schedule(games, 5))
        with self.assertRaises(ValueError):
            schedule(games+["f1-other"], 4)

    def test_pre_registration(self):
        games = ["a-r", "b-r"]
        target = manifest(games)
        launch = target["launch"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save(root/"manifest.json", target)
            data = root/"sources"
            data.mkdir()
            seal = dict(packets={game: {} for game in games}, sealed_ns=15)
            for game in games:
                for arm in ARMS:
                    p = data/(game+"-"+arm+".json")
                    save(p, dict(game=game, arm=arm))
                    seal["packets"][game][arm] = file_digest(p)
            jobs = {g: {k: prepare_target(root, g, k, seal, launch) for k in ARMS} for g in games}
            plan = dict(schedule=schedule(games, 220526), source="s", publication=seal, horizon=50,
                        target_sha=file_digest(root/"manifest.json"), signed_ns=16,
                        profiles={g: {a: j["seal"] for a, j in v.items()} for g, v in jobs.items()})
            verify_plan(plan, root, jobs, target, "s")
            for edit in (dict(source="b"), dict(horizon=5), dict(signed_ns=14), dict(schedule=[]),
                         dict(profiles={})):
                with self.assertRaises(ValueError):
                    verify_plan(dict(plan, **edit), root, jobs, target, "s")
            jobs["a-r"]["cold"]["agent"].write_text("different")
            with self.assertRaises(ValueError):
                verify_plan(plan, root, jobs, target, "s")

    def test_upstream(self):
        games = [f"f{i}-revision" for i in range(25)]
        context = manifest(games)
        upstream_data = manifest(games, "public300")
        launch = upstream_data["launch"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in (root/"captures", root/"checks/batch", root.parent/(root.name+"-target")):
                path.mkdir(parents=True)
            target = path
            self.addCleanup(target.rmdir)
            self.addCleanup((target/"status.json").unlink)
            ctx = SimpleNamespace(games=games, config=context["config"], output=target)
            save(target/"status.json", dict(started_ns=4))
            rows = [dict(game=g, capture="/old/captures/"+g, receipts=dict(actions=300),
                         original=dict(origin=dict(earlier_charges=0)), stages={}) for g in games]
            save(root/"manifest.json", upstream_data)
            save(root/"captures/collection-start.json", launch)
            save(root/"captures/collection-end.json", dict(ending=launch, rows=rows))
            save(root/"checks/batch/summary.json",
                 dict(launch_identity=launch, complete=True, actions=7500, charged_actions=7500, budget=300,
                      collection_sealed=True, collection_rows={r["game"]: r for r in rows},
                      original_publications={r["game"]: dict(original=r["original"], stages=r["stages"]) for r in rows},
                      verification=launch["verifier"], commit="a", template="g", verified=25, required=25, missing=[],
                      unsealed=[], errors={}, earlier_charges=0, games={g: dict(win=False) for g in games}, wins=0))
            save(root/"checks/collection.json", rows)
            save(root/"checks/receipts.json", dict(planned=7500, unverified=[], verified=dict(actions=7500)))
            status = dict(complete=True, stage="public300", schema=22, started_ns=2, ended_ns=3,
                          summary=dict(planned_actions=7500, selected=7500, actual=7500, games=25, wins=0, full_horizon=True),
                          manifest=file_digest(root/"manifest.json"))
            save(root/"status.json", status)
            self.assertEqual(upstream(ctx, root, context)[1], launch)
            for edit in (dict(complete=False), dict(stage="public50"), dict(ended_ns=5), dict(manifest="old")):
                save(root/"status.json", dict(status, **edit))
                with self.assertRaises(ValueError):
                    upstream(ctx, root, context)
            save(root/"status.json", status)
            changed = deepcopy(context)
            changed["verifier"]["commit"] = "b"
            with self.assertRaises(ValueError):
                upstream(ctx, root, changed)
            save(root/"checks/collection.json", rows[::-1])
            with self.assertRaises(ValueError):
                upstream(ctx, root, context)

    def test_summary(self):
        games = ["a-r", "b-r"]
        rows = []
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i, game in enumerate(games):
                cases = {}
                for arm in ARMS:
                    directory = root/arm/"checks"/game/"receipts"
                    directory.mkdir(parents=True)
                    from scripts.v22_receipts import METRICS
                    data = dict(game=game, partial=False, counts={}, actions=3, peak=0, consumption=0, plans=0,
                                by_action={a: dict(counts={}) for a in range(1, 8)},
                                rates={k: None for k in METRICS})
                    save(directory/"summary.json", data)
                    counts = dict(actions=3)
                    cases[arm] = dict(game=game, charges=dict(charged_actions=4, earlier_actions=1),
                                      official=dict(win=False), counts=counts, providers=dict(game={}, level={}),
                                      reasons={}, peak=0)
                rows.append(dict(game=game, order=list(ARMS)[::(-1)**i], targets=cases,
                                 comparison=compare(sample("cold", game, 3), sample("sealed", game, 4))))
            outcome = summarize(rows, dict(games=games, budget=4), root)
            self.assertEqual(outcome["aligned"]["actions"], 6)
            self.assertEqual(outcome["forecast_change"]["added_correct"], 2)
            self.assertEqual(outcome["arms"]["sealed"]["costs"]["charged_actions"], 8)
            self.assertEqual(outcome["order_balance"], 0)
            for damage in (dict(trials=1), dict(groups=1), dict(proposed=1), dict(actions=4), dict(correct=1)):
                old = rows[0]["targets"]["cold"]
                with self.subTest(damage=damage):
                    rows[0]["targets"]["cold"] = dict(old, counts=dict(dict(actions=3), **damage))
                    with self.assertRaises(ValueError):
                        summarize(rows, dict(games=games, budget=4), root)
                    rows[0]["targets"]["cold"] = old

            # Continuations have a level provider only. A fabricated game query
            # or a missing level rejection is still an accounting error.
            sealed = rows[0]["targets"]["sealed"]
            sealed["counts"].update(trials=1, continuation_questions=1)
            provider = dict(queries=1, misbinding_rejected=1, empty_rejected=1)
            sealed["providers"]["level"] = provider
            valid = summarize(rows, dict(games=games, budget=4), root)
            self.assertEqual(valid["arms"]["sealed"]["providers"]["game"]["queries"], 0)
            with self.assertRaisesRegex(ValueError, "incomplete transfer effect"):
                summarize(rows, dict(games=games, budget=4,
                                     verifier=dict(scripts={"v22_transfer_effects.py": "pinned"})), root)
            foreign = rows[1]["targets"]["sealed"]["providers"]
            foreign["level"] = sealed["providers"].pop("level")
            sealed["providers"]["level"] = {}
            with self.assertRaises(ValueError):
                summarize(rows, dict(games=games, budget=4), root)
            sealed["providers"]["level"], foreign["level"] = foreign["level"], {}
            sealed["providers"]["game"] = provider
            with self.assertRaisesRegex(ValueError, "unbalanced prior"):
                summarize(rows, dict(games=games, budget=4), root)

    def test_transfer_frozen_questions(self):
        import json
        from tests.bench.v22_transfer_recheck import frozen
        fixture = json.loads((ROOT/"tests/fixtures/v22_transfer.json").read_bytes())
        ticket = fixture["test"]
        decision = dict(adjacent_effect=ticket, task_arbitration=dict(choice=dict(source="base")))
        question, evidence = frozen(decision)
        self.assertEqual(evidence["issued"], ticket["transport"])
        self.assertIsNone(question["alternate"])
        self.assertTrue(question["base_owner"])
        self.assertFalse({"trials", "reads", "probe", "items", "reasons", "transport"} & question["primary"].keys())
        # The native question must be invariant to the expected answers.
        altered = deepcopy(decision)
        proof = altered["adjacent_effect"]["transport"]
        proof.update(trials=[], items=[], probe=None, reasons=[], reads=[])
        again, changed = frozen(altered)
        self.assertEqual(question, again)
        self.assertNotEqual(evidence, changed)

    def test_transfer_base_and_alternative(self):
        import json
        from tests.bench.v22_transfer_recheck import frozen
        fixture = json.loads((ROOT/"tests/fixtures/v22_transfer.json").read_bytes())
        ticket = fixture["test"]
        ticket["generation"]["operational"] = dict(without=fixture["alternative"])
        decision = dict(adjacent_effect=ticket, task_arbitration=dict(choice=dict(source="relation")))
        original = next(e[1:] for e in ticket["forecast"]["edits"] if not e[0])
        ticket["transport"]["extra"] = [original]
        question, evidence = frozen(decision)
        self.assertNotIn(tuple(original), question["primary"]["base"])
        self.assertFalse(question["base_owner"])
        self.assertEqual(evidence["alternate"], fixture["alternative"]["transport"])
        self.assertIsNotNone(question["alternate"])
        ticket["transport"]["extra"] = [[91, 0, 3, 0]]
        with self.assertRaisesRegex(ValueError, "uncommitted additions"):
            frozen(decision)

    def test_mandatory_signed_replay(self):
        from tests.bench.v22_transfer_recheck import verify_decisions
        signed = [dict(issued=dict(probe=None, reads=["before"]), alternate=None)]
        actual = deepcopy(signed)
        verify_decisions(signed, actual)
        actual[0]["issued"]["reads"] = ["after"]
        for mismatch in (actual, [], signed+signed):
            with self.assertRaises(ValueError):
                verify_decisions(signed, mismatch)


    def test_immutable_evidence_segment(self):
        from tests.bench.v22_transfer_recheck import ledger
        with tempfile.TemporaryDirectory() as folder:
            public = Path(folder)
            records = {"agent.toml": {}, "learning/session.json": {"paid_check_version": 1},
                       "events/e-c1.json": {"command_ref": "c1", "response_blob": "ref"},
                       "commands/c1.json": {}, "decisions/c1.json": {}, "checks/c1.json": {},
                       "learning/paid-checks/c1.json": {}, "blobs/ref": {}}
            for relative, content in records.items():
                path = public/relative
                path.parent.mkdir(parents=True, exist_ok=True)
                save(path, content)
            frozen = [dict(event="e-c1", command=[1, -1, -1])]
            original = ledger(public, frozen)
            save(public/"events/e-c2.json", {})
            self.assertEqual(ledger(public, frozen), original)
            save(public/"checks/c1.json", dict(overwritten=True))
            self.assertNotEqual(ledger(public, frozen), original)
            (public/"learning/paid-checks/c1.json").unlink()
            with self.assertRaises(FileNotFoundError):
                ledger(public, frozen)


class Evidence(unittest.TestCase):
    def test_build_relocation_and_version_changes(self):
        games = [f"f{i}-revision" for i in range(25)]
        source = manifest(games, "public300")
        target = json.loads(json.dumps(manifest(games)))
        target.update(machine="another host", uid=42, build_root="/new")
        target["launch"].update(build_root="/new", bundle="/new/offline")
        target["launch"]["launch_build"]["runtime_config"]["path"] = "/new/local"
        key = build_identity(source, "public300")
        self.assertEqual(key, build_identity(target, "transfer"))
        for field, value in (("tools.julia", "future"), ("launch.launch_build.worker", "other"),
                             ("launch.launch_build.toolchains.compute_python", "new"),
                             ("launch.launch_build.runtime_config.sha256", "different"),
                             ("launch.launch_build.locks.Cargo.lock", "changed"),
                             ("launch.official.toolkit", "new"), ("launch.budget", 50.0),
                             ("launch.budget_source", "unsafe"), ("backend.versions", ["a", "b", "c"]),
                             ("verifier.scripts", "new"), ("source_tree", "other"),
                             ("launch.launch_build.toolchains.python", "new")):
            with self.subTest(field=field):
                changed = deepcopy(target)
                obj = changed
                parts = field.split(".", 3)
                for k in parts[:-1]:
                    obj = obj[k]
                obj[parts[-1]] = value
                try:
                    conflicting = build_identity(changed, "transfer")
                except ValueError:
                    continue
                self.assertNotEqual(conflicting, key)

    def test_command_anchors(self):
        game = "g-r"
        stored = Path("/former/target/sealed")
        capture = stored/"captures"/game
        public = capture/game/"transport-retry/public"
        profile = stored/"profiles"/game/"v21_common_public25.toml"
        stages = ("diagnostic", "verify-diagnostic", "windows", "action-categories")
        source = dict(environment="official_offline_http", game_id=game, catalog_sha256="cat",
                      game_source_sha256="src", metadata_sha256="meta", toolkit="kit", engine="engine")
        official = dict(games={game: dict(source_sha256="src", metadata_sha256="meta")},
                        catalog_sha256="cat", toolkit="kit", engine="engine")
        build = dict(source_sha256="sha")
        seal = dict(budget=50, commit="c", agent="a", official=official, native_action_category="gap",
                    transfer=dict(arm="sealed"), bundle="/bundle", launch_build=build)
        origin = dict(status="verified_bounded_launch", commit="c", agent_template="a", official=source,
                      source_sha256="sha", replay_verified=True, attempt_completed_or_won=True,
                      attempt="transport-retry")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()/"sealed"
            local = folder/public.relative_to(stored)
            reports = folder/"checks"/game
            (local/"learning").mkdir(parents=True)
            reports.mkdir(parents=True)
            case = folder/"captures"/game
            save(case/"identity.json", dict(game=game, git_commit="c", ordinary_action_budget=50,
                                            agent_template="a", launch_build=build, official_source=source))
            save(case/"diagnostic.json", {})
            save(local/"learning/session.json", dict(native_action_category="gap"))
            original = dict(origin=origin, selected="transport-retry", completed=True, identity=file_digest(case/"identity.json"),
                            report=file_digest(case/"diagnostic.json"))
            status = dict(game=game, arm="sealed", capture=str(capture), public=str(public), original=original,
                          status="audited", budget=50, commit="c", stages=dict.fromkeys(stages, 0))
            for i, stage in enumerate(stages):
                argv = arguments(stage, game, capture, stored/"checks"/game, bundle=Path(seal["bundle"]),
                                 public=public, limit=50, agent=profile)
                save(reports/(stage+".command.json"), dict(argv=argv, start_ns=i*3+2, end_ns=i*3+3, returncode=0))
            def check(row=status, **kw):
                return recorded_case(folder, seal, row, arm="sealed", **kw)
            self.assertEqual(check(after=1, before=13), (local, 12))
            for edit in (dict(capture="/different/captures/g-r"), dict(public=str(local)), dict(arm="cold"),
                         dict(public=str(capture/game/"public")), dict(stages={}), dict(status="failed"),
                         dict(original=dict(original, report="changed"))):
                with self.assertRaises(ValueError):
                    check(dict(status, **edit))
            for clocks in (dict(after=2), dict(before=12)):
                with self.assertRaises(ValueError):
                    check(**clocks)
            for stage in stages:
                path = reports/(stage+".command.json")
                data = json.loads(path.read_bytes())
                for edit in (dict(argv=[*data["argv"], "--budget", "40"]), dict(returncode=1), dict(start_ns=1)):
                    save(path, dict(data, **edit))
                    with self.assertRaises(ValueError):
                        check(after=1)
                save(path, data)
            save(local/"learning/session.json", dict(native_action_category="old"))
            with self.assertRaises(ValueError):
                check()

    def test_scorecard_and_retry_boundary(self):
        game = "g-r"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for directory in ("events", "blobs", "commands"):
                (folder/directory).mkdir()
            def blob(value):
                raw = json.dumps(value).encode()
                digest = sha256(raw).hexdigest()
                (folder/"blobs"/digest).write_bytes(raw)
                return digest
            request = json.dumps({"card_id": "the-card"})
            save(folder/"commands/c1.json", dict(kind="open_scorecard", path="/api/scorecard/open",
                                                sequence=1, completion="confirmed", http_status=200,
                                                response_blob=blob(dict(card_id="the-card"))))
            save(folder/"events/e-c2.json", dict(event_id="e-c2", sequence=2, action=dict(id=0)))
            save(folder/"events/e-c3.json", dict(event_id="e-c3", sequence=3, action=dict(id=1)))
            def close(*, win=True, guid="current", card="the-card", completed=True):
                state = "WIN" if win else "NOT_FINISHED"
                final = dict(state=state, levels_completed=int(win), win_levels=1, guid="current", game_id=game)
                save(folder/"events/e-c4.json", dict(event_id="e-c4", sequence=4, action=dict(id=2),
                                                   completion="confirmed", response_blob=blob(final)))
                result = dict(id=game, completed=win, runs=[dict(guid=guid, state=state, completed=completed,
                                                                levels_completed=int(win))])
                proof = blob(dict(card_id=card, environments=[result]))
                save(folder/"commands/c5.json", dict(kind="close_scorecard", path="/api/scorecard/close",
                                                    sequence=5, before_ref="e-c4", completion="confirmed",
                                                    request_body=request, request_sha256=sha256(request.encode()).hexdigest(),
                                                    http_status=200, response_blob=proof))
                return dict(game=game, actions=2, resets=1, levels=int(win), state=state, win=win, target_levels=1,
                            scorecard_sha256=proof)
            attempts = [dict(attempt="initial", selected=False, charged_actions=1),
                        dict(attempt="transport-retry", selected=True, charged_actions=2, resets=1, unconfirmed=0)]
            def settle(evidence, budget, **overrides):
                origin = dict(earlier_charges=1, remaining_budget=budget-1, receipt_chain_sha256="chain")
                original = dict(attempts=attempts, selected="transport-retry", origin=origin)
                diag = dict(origin, budget=budget, attempt="transport-retry")
                diag.update(overrides)
                return terminal(folder, original, dict(evidence, diagnostic=diag), game, budget)
            victory = close()
            self.assertEqual(settle(victory, 50), 3)
            self.assertEqual(settle(victory, 3), 3)
            with self.assertRaises(ValueError):
                settle(victory, 2)
            for wrong in (dict(earlier_charges=0), dict(remaining_budget=50), dict(receipt_chain_sha256="another")):
                with self.assertRaises(ValueError):
                    settle(victory, 50, **wrong)
            for edit in (dict(win=1), dict(target_levels=2), dict(scorecard_sha256="foreign"), dict(levels=0)):
                with self.assertRaises(ValueError):
                    settle(dict(victory, **edit), 50)
            for edit in (dict(guid="stale"), dict(card="foreign"), dict(completed=False)):
                with self.assertRaises(ValueError):
                    settle(close(**edit), 50)
            spent = close(win=False)
            self.assertEqual(settle(spent, 3), 3)
            with self.assertRaises(ValueError):
                settle(dict(spent, scorecard_sha256=None), 3)
            with self.assertRaises(ValueError):
                settle(spent, 50)
            with self.assertRaises(ValueError):
                settle(victory, 50)
            (folder/"blobs"/spent["scorecard_sha256"]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                settle(spent, 3)


if __name__ == "__main__":
    unittest.main()
