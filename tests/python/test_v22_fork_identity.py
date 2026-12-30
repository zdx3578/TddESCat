"""原局、已声明复用与新物理两臂的身份及时间不能串换。"""
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.v21_capture_identity import attempt_ledger, file_digest
from scripts.v22_fork_identity import analyze
from scripts.v22_forks import route


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value)+"\n")
    return file_digest(path)


class Identities(TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root, self.source = base/"intervention", base/"public50"
        self.games = ["g"+str(i) for i in range(25)]
        self.build = "a"*40
        self.jobs = []
        for game in self.games:
            p = self.origin(game)
            job = dict(game=game, public=str(p), plans=[], search=[])
            self.jobs.append(job)
            path = self.root/game
            seal = save(path/"scheduled.json", [])
            save(path/"summary.json", dict(game=game, seal=seal, arms=[]))
            tag = save(path/"search/schedule.json", dict(game=game, plans=[]))
            save(path/"search/summary.json", dict(game=game, seal=tag, cases=[]))
        manifest = save(self.source/"manifest.json", dict(stage="public50", games=self.games,
                        launch=dict(commit=self.build, budget=50, games=self.games)))
        save(self.source/"status.json", dict(stage="public50", complete=True, started_ns=1, ended_ns=50,
                                             manifest=manifest))
        self.plan = dict(command="c2", selected=[1, -1, -1], alternative=[6, 2, 3], step=1,
                         prefix="p", binding="b", excluded=None)
        self.job = self.jobs[0]
        self.job["search"].append(self.plan)
        self.path = self.root/"g0"/"search"
        self.seal = save(self.path/"schedule.json", dict(game="g0", plans=self.job["search"]))
        self.records = [dict(binding="b", step=1, arms={})]
        self.arm("selected")
        self.arm("alternative")
        self.finish()

    def finish(self):
        attempts = []
        for game in self.games:
            row = json.loads((self.source/"checks"/game/"status.json").read_bytes())
            for issued in row["original"]["attempts"]:
                pin = dict(game=game, commit=self.build, name=issued["attempt"])
                attempts.append(dict(issued, pin=pin))
        census = save(self.source/"checks/collection-evidence.json", dict(status="verified", attempts=attempts))
        parent = self.source/"status.json"
        save(parent, dict(json.loads(parent.read_bytes()), summary=dict(collection_evidence=census)))
        seal = save(self.root/"schedule.json", dict(commit=self.build, source=str(self.source), attempts=self.jobs))
        manifest = save(self.root/"manifest.json", dict(stage="intervention", games=self.games,
                        verifier=dict(commit=self.build, dirty=False)))
        planned = sum(len(j["search"]) for j in self.jobs)
        summary = dict(schedule=seal, source=str(self.source), public_commit=self.build,
                       trials=25, arms=0, search_experiment=dict(planned=planned, arms=2*planned))
        if "generated" in self.job:
            reuse = int(bool(self.job["plans"]))
            summary.update(arms=2*reuse, generated_route=dict(counts=dict(planned=1), reuse=reuse, extra_arms=2-2*reuse))
        save(self.root/"summary.json", summary)
        save(self.root/"status.json", dict(stage="intervention", complete=True, started_ns=100,
                                           ended_ns=1000, manifest=manifest, summary=summary))

    def origin(self, game, *, retry=False):
        root = self.source/"captures"/game
        name = "transport-retry" if retry else "initial"
        public = root/game/("transport-retry" if retry else "")/"public"
        card, guid = game+name+"-card", game+name+"-guid"
        for i, (kind, url, body, result) in enumerate([
            ("open_scorecard", "/api/scorecard/open", {}, dict(card_id=card)),
            ("reset", "/api/cmd/RESET", dict(card_id=card, game_id=game), dict(guid=guid, game_id=game)),
            ("close_scorecard", "/api/scorecard/close", dict(card_id=card), dict(card_id=card))], 1):
            request = json.dumps(body)
            response = json.dumps(result).encode()
            blob = sha256(response).hexdigest()
            (public/"blobs").mkdir(exist_ok=True, parents=True)
            (public/"blobs"/blob).write_bytes(response)
            key = f"c{i:09d}"
            save(public/"commands"/(key+".json"), dict(command_id=key, sequence=i, kind=kind,
                completion="confirmed", http_status=200, path=url, response_blob=blob, request_body=request,
                request_sha256=sha256(request.encode()).hexdigest(), expected_guid=None))
        original = dict(selected=name, attempts=attempt_ledger(root, game, name))
        save(self.source/"checks"/game/"status.json", dict(game=game, public=str(public), status="audited",
                                                           original=original))
        return public

    def arm(self, side, *, game="g0", kind="search", guid=None, card=None, first=None, reverse=False,
            missing=False, close=None, override=None):
        folder = self.root/game/("" if kind == "legacy" else kind)
        seal = file_digest(folder/("schedule.json" if kind == "search" else "scheduled.json"))
        card = card or kind+side+"card"
        guid = guid or kind+side+"guid"
        if first is None:
            first = (500 if kind == "search" else 150)+(100 if side == "alternative" else 0)
        actions = [(0, -1, -1), tuple(override or self.plan[side])]
        items = [("/api/scorecard/open", {}, dict(card_id=card))]
        for a, x, y in actions:
            items.append((*route(game, card, guid if a else None, (a, x, y)),
                          dict(game_id=game, guid=guid, action_input=dict(id=a, data=dict(x=x, y=y) if a==6 else {}))))
        items.append(("/api/scorecard/close", dict(card_id=card), dict(card_id=close or card)))
        file = folder/side/"0.jsonl.gz"
        file.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(file, "wt") as stream:
            for j, (url, body, reply) in enumerate(items):
                text = json.dumps(reply)
                start = first+j*10
                request = dict(path=url, request=body, seal=seal, started_ns=start)
                if missing and j == 1:
                    del request["started_ns"]
                received = start-1 if reverse and j == 2 else start+5
                response = dict(status=200, body=text, sha256=sha256(text.encode()).hexdigest(), received_ns=received)
                print(json.dumps(request), file=stream)
                print(json.dumps(response), file=stream)
        label = dict(guid=guid, card=card, verified=1, status="aligned", sha256=file_digest(file))
        if kind == "search":
            self.records[0]["arms"][side] = label
            save(folder/"summary.json", dict(game=game, seal=seal, cases=self.records))
        return label

    def test_separate_and_repeatable(self):
        report = analyze(self.root)
        self.assertEqual(report, analyze(self.root))
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["counts"]["attempts"], 25)
        self.assertEqual(report["counts"]["physical_arms"], 2)
        self.assertEqual(report["counts"]["exchanges"], 8)
        self.assertNotIn("g0initial-guid", json.dumps(report))

    def test_original_identity_reuse_any_game_and_prior_attempt(self):
        self.job["public"] = str(self.origin("g0", retry=True))
        self.finish()
        self.assertEqual(analyze(self.root)["counts"]["attempts"], 26)
        for args in [dict(guid="g0initial-guid"), dict(card="g0transport-retry-card"),
                     dict(guid="g18initial-guid"), dict(card="g3initial-card")]:
            self.arm("selected", **args)
            with self.assertRaisesRegex(ValueError, "duplicate|reused"):
                analyze(self.root)

    def test_missing_identity_is_unknown_and_does_not_disable_other_checks(self):
        public = Path(self.job["public"])
        row = json.loads((public/"commands/c000000002.json").read_bytes())
        (public/"blobs"/row["response_blob"]).unlink()
        report = analyze(self.root)
        self.assertEqual(report["status"], "unknown")
        self.assertEqual(report["counts"]["physical_arms"], 2)
        self.arm("selected", card="g0initial-card")
        with self.assertRaises(ValueError):
            analyze(self.root)

    def test_duplicate_branch_identity_and_wrong_close(self):
        for args in [dict(guid="searchselectedguid"), dict(card="searchselectedcard"), dict(close="foreign")]:
            self.arm("alternative", **args)
            with self.assertRaises(ValueError):
                analyze(self.root)

    def test_parallel_game_clocks_but_no_shared_identity(self):
        self.jobs[1]["search"] = [self.plan]
        save(self.root/"g1/search/schedule.json", dict(game="g1", plans=[self.plan]))
        self.records = [dict(binding="b", step=1, arms={})]
        for side in ("selected", "alternative"):
            self.arm(side, game="g1", guid="g1"+side+"guid", card="g1"+side+"card")
        self.finish()
        self.assertEqual(analyze(self.root)["counts"]["search_arms"], 4)
        self.arm("alternative", game="g1", guid="searchselectedguid", card="g1alternativecard")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            analyze(self.root)

    def test_mutated_source_command_and_overlapping_stage(self):
        path = Path(self.job["public"])/"commands/c000000002.json"
        data = path.read_bytes()
        path.write_bytes(data+b" ")
        with self.assertRaisesRegex(ValueError, "chain"):
            analyze(self.root)
        path.write_bytes(data)
        stage = self.source/"status.json"
        save(stage, dict(json.loads(stage.read_bytes()), ended_ns=100))
        with self.assertRaisesRegex(ValueError, "overlapping"):
            analyze(self.root)

    def test_missing_and_replaced_source_census(self):
        path = self.source/"checks/collection-evidence.json"
        old = path.read_bytes()
        path.unlink()
        report = analyze(self.root)
        self.assertEqual(report["status"], "unknown")
        self.assertIn(dict(missing=["collection_evidence"]), report["missing"])
        path.write_bytes(old+b" ")
        with self.assertRaises(ValueError):
            analyze(self.root)
        path.write_bytes(old)
        public = Path(self.job["public"])
        cmd = public/"commands/c000000002.json"
        cmd.write_bytes(cmd.read_bytes()+b" ")
        local = self.source/"checks/g0/status.json"
        row = json.loads(local.read_bytes())
        row["original"]["attempts"] = attempt_ledger(self.source/"captures/g0", "g0", "initial")
        save(local, row)
        with self.assertRaisesRegex(ValueError, "sealed source"):
            analyze(self.root)

    def test_no_fork_opportunity(self):
        self.job["search"] = []
        seal = save(self.path/"schedule.json", dict(game="g0", plans=[]))
        save(self.path/"summary.json", dict(game="g0", seal=seal, cases=[]))
        for side in ("selected", "alternative"):
            (self.path/side/"0.jsonl.gz").unlink()
        self.finish()
        report = analyze(self.root)
        self.assertEqual(report["status"], "no_opportunity")
        self.assertEqual(report["counts"]["physical_arms"], 0)
        self.assertFalse(report["causal_credit"])

    def test_missing_reversed_crossed_or_out_of_range_clock(self):
        for args in [dict(missing=True), dict(reverse=True), dict(first=500), dict(first=520),
                     dict(first=980), dict(first=100)]:
            with self.subTest(args=args):
                self.arm("alternative", **args)
                with self.assertRaisesRegex(ValueError, "time|clock"):
                    analyze(self.root)

    def test_no_crossed_click_no_extra_wire(self):
        self.arm("alternative", override=[6, 3, 2])
        with self.assertRaises(ValueError):
            analyze(self.root)
        self.arm("alternative")
        (self.path/"selected/1.jsonl.gz").write_bytes(b"")
        with self.assertRaises(ValueError):
            analyze(self.root)

    def test_explicit_identical_legacy_reuse_is_not_a_new_arm(self):
        folder = self.root/"g0"
        self.job["plans"] = [self.plan]
        item = dict(self.plan, index=1, game="g0", tasks=[self.plan])
        tag = save(folder/"scheduled.json", [item])
        evidence = {s: self.arm(s, kind="legacy") for s in ("selected", "alternative")}
        save(folder/"summary.json", dict(game="g0", seal=tag, arms=[dict(index=0, evidence=evidence)]))
        self.job["generated"] = [self.plan]
        task = dict(plan=self.plan, index=1, reuse=0)
        request = save(folder/"generated/scheduled.json", [task])
        response = dict(game="g0", seal=request, legacy=tag, receipts=[dict(index=0, reuse=0, arms=evidence)])
        save(folder/"generated/summary.json", response)
        self.finish()
        result = analyze(self.root)
        self.assertEqual(result["counts"]["physical_arms"], 4)
        self.assertEqual(result["counts"]["shared_pairs"], 1)
        altered = dict(task, plan=dict(self.plan, alternative=[6, 3, 2]))
        self.job["generated"] = [altered["plan"]]
        request = save(folder/"generated/scheduled.json", [altered])
        save(folder/"generated/summary.json", dict(response, seal=request))
        self.finish()
        with self.assertRaisesRegex(ValueError, "different prefix or command"):
            analyze(self.root)

    def test_fresh_generated_pair_then_search(self):
        folder = self.root/"g0/generated"
        self.job["generated"] = [self.plan]
        tag = save(folder/"scheduled.json", [dict(index=1, reuse=None, plan=self.plan)])
        legacy = file_digest(folder.parent/"scheduled.json")
        arms = {s: self.arm(s, kind="generated") for s in ("selected", "alternative")}
        save(folder/"summary.json", dict(game="g0", seal=tag, legacy=legacy,
                                          receipts=[dict(index=0, reuse=None, arms=arms)]))
        self.finish()
        result = analyze(self.root)
        self.assertEqual(result["counts"]["generated_arms"], 2)
        self.assertEqual(result["counts"]["search_arms"], 2)
        self.assertEqual(result["counts"]["exchanges"], 16)
        self.arm("selected", first=210)
        with self.assertRaisesRegex(ValueError, "clock"):
            analyze(self.root)
