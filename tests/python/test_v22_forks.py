from copy import deepcopy
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v22_receipts import held_targets, image
from scripts.v22_forks import (RESET, effect, fixtures, intervals, outcomes, read_arm, statistics)


def data(command=0):
    return dict(game_id="example", guid="a", state="NOT_FINISHED", levels_completed=0, win_levels=1,
                frame=[[[4, 5], [7, 8]]], available_actions=[1, 2, 5, 7], full_reset=False,
                action_input=dict(id=command, data={"game_id": "example"} if command else {}))


def exchange(raw):
    body = json.dumps(raw)
    return dict(body=body, status=200, sha256=sha256(body.encode()).hexdigest())


def request(path, **fields):
    return dict(path="/api/"+path, request=fields, seal="seal")


def goal():
    return dict(id="x", family="y", step=1, command="c2", before="reset", prefix="p", decision_sha256="d",
                goals=[[0, 0, 4, 9]], holds=[[1, 1, 8]], reasons=["early"], horizon="endpoint", excluded=None,
                suppliers=["s"], selected=[1, -1, -1], alternative=[5, -1, -1])


class Forks(unittest.TestCase):
    def test_latest_generation_count_is_recomputed_before_opening_any_physical_arm(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from scripts.v22_forks import select
        with TemporaryDirectory() as root:
            folder, game = Path(root), "hidden"
            target = folder/"captures"/game/game/"public"
            (target/"learning").mkdir(parents=True)
            (target/"learning/session.json").write_text(json.dumps(dict(frozen=False)))
            receipts = folder/"checks"/game/"receipts"
            receipts.mkdir(parents=True)
            for file, data in (("plans", []), ("generated-plans", ["link"])):
                (receipts/f"{file}.json").write_text(json.dumps(data))
            report = dict(paired=1, reviewed=5, changed=1)
            case = dict(selected="original")
            row = dict(game=game, public=str(target), original=case,
                       receipts=dict(commitments="u", actions=5, last_prefix="p", generated_route=report))
            ledger = SimpleNamespace(pairs=[], prefix="p", rows=[],
                                     route_review=SimpleNamespace(issued=True, scheduled=["link"]))
            verified = dict(game=game, commitment_sha256="u", totals=dict(actions=5))
            with (patch("scripts.v21_capture_identity.original_case", return_value=case),
                  patch("scripts.v21_capture_identity.require_original"), patch("scripts.v22_window_archive.verify"),
                  patch("scripts.v22_phase_contract.contract_for_launch", return_value=True),
                  patch("scripts.v22_phase_contract.projection_for_launch", return_value=False),
                  patch("scripts.v22_phase_contract.availability_for_launch", return_value=False),
                  patch("scripts.v22_fibre_contract.contract_for_launch", return_value=4),
                  patch("scripts.v22_fibre_contract.public_protocol", return_value=4),
                  patch("scripts.v22_receipts.Receipts", return_value=ledger) as receipt,
                  patch("scripts.v22_receipts.audit", return_value=verified),
                  patch("scripts.v22_generated_routes.summary", return_value=report)):
                for version in (2, 3, 4):
                    ledger.route_review.version = version
                    self.assertEqual(select(folder, {"budget": 5, "commit":"old"}, row), (target, ledger))
                    receipt.assert_called_with(strict_regions=True, strict_projection=False, strict_availability=False)
                    corrupt = deepcopy(row)
                    corrupt["receipts"]["generated_route"]["changed"] = 0
                    with self.subTest(version=version), self.assertRaisesRegex(ValueError, "experiment counts"):
                        select(folder, {"budget": 5, "commit":"old"}, corrupt)

    def test_arm_from_wire(self):
        packet = [request("scorecard/open"), exchange({"card_id": "c"}),
                  request("cmd/RESET", game_id="example", card_id="c"), exchange(data()),
                  request("cmd/ACTION1", game_id="example", guid="a"), exchange(data(1)),
                  request("scorecard/close", card_id="c"), exchange({})]
        frame = data()
        del frame["game_id"], frame["guid"]
        prefix = [dict(action=RESET, response=frame)]
        with TemporaryDirectory() as folder:
            target = Path(folder)/"raw.gz"
            def verify(wire):
                with gzip.open(target, "wt") as sink:
                    for row in wire:
                        sink.write(json.dumps(row)+"\n")
                return read_arm("example", prefix, [1, -1, -1], target, "seal")
            result, _ = verify(packet)
            self.assertEqual((result["status"], result["verified"]), ("aligned", 1))
            for j, field, val in ((0, "path", "redirect"), (1, "sha256", "changed"), (4, "seal", "new"),
                                  (4, "request", {}), (5, "status", 500), (6, "request", {"card_id": "other"})):
                changed = deepcopy(packet)
                changed[j][field] = val
                with self.subTest(field=field), self.assertRaises(ValueError):
                    verify(changed)
            divergent = deepcopy(packet[:4]+packet[-2:])
            divergent[3] = exchange(dict(data(), full_reset=True))
            result, obs = verify(divergent)
            self.assertEqual(result["fields"], ["full_reset"])
            self.assertIsNone(obs)
            with self.assertRaises(ValueError):
                verify(packet+packet[-2:])

    def test_planned_holds_survive_seal_and_readback(self):
        ticket = dict(forecast=dict(quotient=dict(held=[[1, 1]])), generation=dict(programs=dict(bindings=[
            dict(status="issued", held=[[0, 1, 1]]), dict(status="unpaid", held=[[0, 0, 0]])])))
        plan = dict(goal(), holds=held_targets(ticket, image(data()["frame"][-1])))
        self.assertEqual(plan["holds"], [[1, 1, 8]])
        self.assertEqual(plan, json.loads(json.dumps(plan)))
        planned = [dict(command="c1", event="reset", response=data()),
                   dict(step=1, action=(1, -1, -1), command="c2", decision="d", prefix="p")]
        restored = json.loads(json.dumps(list(fixtures("example", planned, [plan]))))
        self.assertEqual(restored[0]["tasks"], [plan])
        restored[0]["tasks"][0]["holds"][0][-1] += 1
        with self.assertRaisesRegex(ValueError, "unlicensed hold"):
            list(fixtures("example", planned, restored[0]["tasks"]))

    def test_prior_identity_and_holds(self):
        event = dict(step=1, action=(1,-1,-1), command="c2", decision="d", prefix="p")
        prior = dict(command="c1", event="reset", response=data())
        input = [prior, event]
        t = goal()
        x = list(fixtures("example", input, [t]))
        self.assertEqual(len(x), 1)
        for field, val in (("prefix", "changed"), ("before", "next"), ("decision_sha256", "bad"),
                           ("goals", [[0, 1, 2, 3]]), ("holds", [[0, 0, 4]]), ("horizon", "later"),
                           ("alternative", t["selected"]), ("alternative", [7,-1,-1])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                list(fixtures("example", input, [dict(t, **{field: val})]))
        chosen = dict(frame=[[[9, 5], [7, 8]]])
        other = dict(frame=[[[9, 5], [7, 3]]])
        self.assertTrue(effect(t, chosen)["hit"])
        self.assertFalse(effect(t, other)["hit"])
        arms = dict(selected=dict(card="1",guid="s",status="aligned"),
                    alternative=dict(card="2",guid="t",status="aligned"))
        replies = dict(selected=chosen, alternative=other)
        self.assertEqual(outcomes(x[0], arms, replies)[0]["verdict"], "selected_only")
        arms["alternative"]["status"] = "divergent"
        self.assertEqual(outcomes(x[0], arms, replies)[0]["verdict"], "incomparable")
        arms["selected"]["guid"] = "t"
        with self.assertRaises(ValueError):
            outcomes(x[0], arms, replies)

    def test_grouped_resampling(self):
        def item(game, verdict, i):
            return dict(game=game, verdict=verdict, plan=dict(goal(), prefix=str(i)))
        a = [item("a", "selected_only", i) for i in range(3)]
        b = [item("b", "alternative_only", 4), item("b", "both", 5), item("b", "incomparable", 7)]
        self.assertIsNone(intervals([], 19, 500)["delta"])
        self.assertIsNone(intervals(a, 19, 500)["interval95"])
        x = intervals(a+b, 19, 500)
        self.assertEqual(x["delta"], 2/5)
        self.assertEqual(x["joint"], 1/5)
        self.assertEqual((x["games"], x["comparable"], x["interval95"]), (2, 5, [-.5, 1.]))
        reports = [dict(game=k, cases=r, arms=[], excluded=[]) for k,r in (("a", a+a[:1]), ("b", b))]
        overall = statistics(reports, dict(bootstrap_seed=19, bootstrap_replicates=500))
        self.assertEqual((overall["evaluations"], overall["unique"]), (7,6))
        self.assertEqual(overall["changed"], x)
        self.assertEqual(sum(g["comparable"] for g in overall["by_game"].values()), 5)
