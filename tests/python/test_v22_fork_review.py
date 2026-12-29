"""Crossed environments, incomplete pairs and stale build evidence must fail closed."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v21_capture_identity import file_digest
from scripts.v22_capabilities import add_evidence
from scripts.v22_forks import fixtures, outcomes, read_arm
from scripts.v22_receipts import observation
from tests.bench.v22_fork_review import review_game
from tests.python.test_v22_forks import RESET, data, exchange, goal, request


def save(root, name, value):
    (root/name).write_text(json.dumps(value))


def prepare(root):
    game = "example"
    history = [dict(action=RESET, command="c1", event="reset", response=observation(data())),
               dict(action=(1, -1, -1), command="c2", decision="d", step=1, prefix="p", response=observation(data(1)))]
    plans = [goal()]
    items = list(fixtures(game, history, plans))
    save(root, "scheduled.json", items)
    seal = file_digest(root/"scheduled.json")
    record = dict(game=game, seal=seal, cases=[], arms=[], excluded=[])
    save(root, "start.json", record)
    info, replies = {}, {}
    for side, a in (("selected", 1), ("alternative", 5)):
        card = side+"-card"
        (root/side).mkdir()
        path = root/side/"0.jsonl.gz"
        with gzip.open(path, "wt") as out:
            for row in [request("scorecard/open"), exchange({"card_id": card}),
                        request("cmd/RESET", game_id=game, card_id=card), exchange(dict(data(), guid=side)),
                        request("cmd/ACTION"+str(a), game_id=game, guid=side), exchange(dict(data(a), guid=side)),
                        request("scorecard/close", card_id=card), exchange({})]:
                if "seal" in row:
                    row["seal"] = seal
                out.write(json.dumps(row)+"\n")
        info[side], replies[side] = read_arm(game, history[:1], items[0][side], path, seal)
    record.update(arms=[dict(index=0, evidence=info, selected_reproduced=True)], cases=outcomes(items[0], info, replies))
    for name in ("progress.json", "summary.json"):
        save(root, name, record)
    return record, items, history, plans


class Review(unittest.TestCase):
    def test_recompute(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            record, items, history, plans = prepare(root)

            def verify(seen=None):
                return review_game(root, "example", history, plans, set() if seen is None else seen)

            seen = set()
            self.assertEqual(verify(seen), (record, items))
            with self.assertRaises(ValueError):
                verify(seen)
            for name in ("scheduled.json", "start.json", "progress.json", "summary.json"):
                original = (root/name).read_bytes()
                edited = deepcopy(items if name == "scheduled.json" else record)
                if isinstance(edited, list):
                    edited[0]["alternative"][0] = 2
                else:
                    edited["cases"][0]["verdict"] = "selected_only"
                save(root, name, edited)
                with self.subTest(name=name), self.assertRaises(ValueError):
                    verify()
                (root/name).write_bytes(original)
            (root/"selected"/"1.jsonl.gz").touch()
            with self.assertRaises(ValueError):
                verify()
            (root/"selected"/"1.jsonl.gz").unlink()
            (root/"selected"/"0.jsonl.gz").write_bytes((root/"alternative"/"0.jsonl.gz").read_bytes())
            with self.assertRaises(ValueError):
                verify()

    def test_checker_is_not_solver_build(self):
        report = dict(stages=[dict(build="checker")], evidence=[], build="checker",
                      items=[dict(evidence=[], observed=dict(intervention=0))])
        add_evidence(report, 0, (1,), ["intervention"], public=dict(build="solver"))
        self.assertEqual(report["items"][0]["observed"]["intervention"], 0)
        report["build"] = "solver"
        add_evidence(report, 0, (1,), ["intervention"], public=dict(build="solver"))
        self.assertEqual(report["items"][0]["observed"]["intervention"], 1)


class GeneratedIntervention(unittest.TestCase):
    def test_scheduled_pair_and_empty_windows_rebuilt_from_http(self):
        """A generated experiment can be the only pair in a public50 collection.

        Fixtures replace the solved trajectories and the HTTP transport,
        retaining the real schedule, grouping, summaries and wire rereader.
        """
        from contextlib import nullcontext
        from types import SimpleNamespace
        from unittest.mock import patch

        import numpy as np
        from scripts import v22_forks
        from scripts.v22_generated_routes import paired_request
        from tests.bench import v22_fork_review

        games = ["example", *(f"g{i}" for i in range(24))]
        launch = dict(games=games, budget=50, commit="fixture")
        rows = [dict(game=g, receipts=dict(plans=0)) for g in games]
        options = dict(bootstrap_seed=3, bootstrap_replicates=10)
        initial = observation(data())
        history = [dict(action=RESET, command="c1", event="reset", response=initial),
                   dict(action=(1, -1, -1), command="c2", decision="d", step=1, prefix="p",
                        response=observation(data(1)))]
        selected = [1, -1, -1]
        other = [5, -1, -1]
        effect = dict(members=[[0, 0]], value=9, phase=0, guards=[[1, 1, 8]])
        offer = dict(kind="experiment", command=selected, effect=effect, scope="s", proof="v")
        issue = dict(offer=offer, selected=selected, before="reset", without=other, served=True, changed=True)
        event = dict(command_ref="c2", dispatch=dict(decision_sha256="d"))
        predictions = {tuple(selected): {"goal": effect}, tuple(other): {}}
        task = paired_request(event, issue, np.asarray(initial["frame"][-1]), predictions, 1, "p")

        def selected_rows(folder, seal, row):
            active = row["game"] == "example"
            reader = SimpleNamespace(issued=[True], scheduled=[task] if active else [])
            return folder/row["game"], SimpleNamespace(route_review=reader, pairs=[], uses=[])

        def capture(base, game, prefix, action, path, seal):
            self.assertEqual((game, prefix), ("example", history[:1]))
            side = path.parent.name
            card = side+"-card"
            echo = action[0]
            records = [request("scorecard/open"), exchange({"card_id": card}),
                       request("cmd/RESET", game_id=game, card_id=card), exchange(dict(data(), guid=side)),
                       request("cmd/ACTION"+str(echo), game_id=game, guid=side), exchange(dict(data(echo), guid=side)),
                       request("scorecard/close", card_id=card), exchange({})]
            with gzip.open(path, "wt") as out:
                for row in records:
                    if "seal" in row:
                        row["seal"] = seal
                    out.write(json.dumps(row)+"\n")

        with TemporaryDirectory() as folder:
            root, source = Path(folder), Path(folder)/"source"
            ctx = SimpleNamespace(bundle=None, output=root, games=games, config=dict(stages=options), jobs=1)
            with patch.object(v22_forks, "original", return_value=(source, launch, rows)), \
                    patch.object(v22_forks, "select", side_effect=selected_rows), \
                    patch.object(v22_forks, "timeline", return_value=history), \
                    patch.object(v22_forks, "capture_arm", side_effect=capture), \
                    patch.object(v22_forks, "official", side_effect=lambda *a: nullcontext(None)):
                result = v22_forks.intervention(ctx, source)
            status = dict(summary=json.loads(json.dumps(result)))
            with patch.object(v22_fork_review, "select", side_effect=selected_rows), \
                    patch.object(v22_fork_review, "timeline", return_value=history):
                verified = v22_fork_review.review(root, status, source, launch, rows, options)
                report = verified["generated_route"]
                self.assertEqual((result["planned"], result["exercised"]), (0, False))
                self.assertEqual((report["counts"]["planned"], report["extra_arms"]), (1, 2))
                self.assertEqual(len(report["by_game"]), 25)
                self.assertEqual(report["by_mode"]["changed"]["guard_visits"], 2)
                self.assertTrue(report["exercised"])
                self.assertEqual(report["by_kind"]["experiment"]["comparable"], 1)
                self.assertEqual(report["by_kind"]["prepare"]["planned"], 0)
                wire = root/"example"/"generated"/"selected"/"0.jsonl.gz"
                wire.write_bytes((wire.parent.parent/"alternative"/wire.name).read_bytes())
                with self.assertRaises(ValueError):
                    v22_fork_review.review(root, status, source, launch, rows, options)
