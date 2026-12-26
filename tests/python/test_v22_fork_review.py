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
