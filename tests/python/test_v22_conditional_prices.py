"""Separate the realized two-command effect from authority to call the second step."""
from collections import Counter
from copy import deepcopy
import unittest

from tests.bench.v22_conditional_prices import comparison, contract


def price(command, *, complete=False, permission=True, safe=True, outside=4):
    return dict(first=[6, 1, 2], second=command, safe=safe, whole=complete, attained=safe and complete,
                earned=permission and safe and complete, progress=0, new=int(complete), lost=0, outside=outside,
                transient=1, visits=7, price=2, protected=2, damage=int(not safe))


class Prices(unittest.TestCase):
    def test_same_commands_are_retained_not_an_intervention_win(self):
        actual = price([6, 3, 5], complete=True)
        totals = Counter()
        comparison(totals, actual, actual)
        self.assertEqual(totals["retained"], 1)
        self.assertEqual(totals["changed"], 0)
        self.assertEqual(totals["gained"], 0)
        with self.assertRaises(ValueError):
            comparison(totals, actual, dict(actual, outside=8))

    def test_different_commands_may_have_the_same_result_without_permission(self):
        a = price([6, 3, 5], complete=True, permission=False)
        b = price([6, 3, 6], complete=True)
        totals = Counter()
        comparison(totals, a, b)
        self.assertEqual(totals["changed"], 1)
        self.assertEqual(totals["gained"], 0)
        self.assertEqual(totals["earned_delta"], 1)
        self.assertFalse(totals["dominates"])

    def test_measure_both_advances_and_new_damage_without_a_weighted_sum(self):
        a, b = price([6, 2, 1]), price([6, 3, 1], complete=True, outside=50)
        count = Counter()
        comparison(count, a, b)
        self.assertEqual(count["gained"], 1)
        self.assertEqual(count["outside_delta"], 46)
        self.assertFalse(count["dominates"])
        comparison(count, dict(b, outside=1), a)
        self.assertEqual(count["lost"], 1)
        self.assertEqual(count["dominated"], 1)
        comparison(count, a, dict(b, outside=1))
        self.assertEqual(count["dominates"], 1)

    def test_boundary_unknown_and_absent_arm_do_not_become_a_loss(self):
        a = price([6, 3, 1], complete=True)
        totals = Counter()
        comparison(totals, a, None)
        comparison(totals, dict(a, attained=None, progress=1), a)
        self.assertEqual(totals["unavailable"], 1)
        self.assertEqual(totals["unknown"], 1)
        self.assertFalse(totals["lost"] or totals["gained"])
        with self.assertRaises(ValueError):
            comparison(totals, a, dict(a, price=1))

    def test_whole_target_must_hold_before_earning_credit(self):
        first, caller = [1, -1, -1], [2, -1, -1]
        check = dict(throughout=0, endpoint=0, protected=2)
        arm = dict(grant=dict(arm=first, eligible=True, check=check, commands=dict(rebind=caller)),
                   outcomes=[dict(command=caller, cost=2, earned=True, progress=0, members=dict(
                       newly_complete=True, new=1, lost=0, outside=5, transient=2, visits=7))])
        paid = contract(arm, "rebind", caller)
        self.assertTrue(paid["attained"] and paid["earned"])
        with self.assertRaises(ValueError):
            contract(arm, "rebind", first)
        bad = deepcopy(arm)
        bad["grant"]["check"]["throughout"] = 1
        with self.assertRaises(ValueError):
            contract(bad, "rebind", caller)
        bad["grant"]["eligible"] = False
        bad["outcomes"][0]["earned"] = False
        veto = contract(bad, "rebind", caller)
        self.assertTrue(veto["whole"])
        self.assertFalse(veto["attained"])

    def test_an_identical_program_on_another_game_is_not_repeat_evidence(self):
        from tests.bench.v22_conditional_prices import repeated

        def row(game, step, complete, caller=2):
            task = dict(consumer=[caller, -1, -1], output=[[0, 0, 9]], program="a",
                        goals=[[0, 0, 5]], holds=[])
            outcome = price(task["consumer"], complete=complete)
            arm = dict(roles={"rebind": outcome, "physical": outcome, "control": outcome})
            return dict(step=step, game=game, arms={"ballot": arm, "coverage": arm},
                        prefix=game+str(step), use=task, anchor="a")

        rows = [row("a", 1, True), row("a", 2, True), row("a", 3, False), row("b", 1, True), row("a", 4, True, 3)]
        rows.append(dict(row("a", 5, True), anchor="b"))
        counts = repeated(rows)
        self.assertEqual(counts["ballot_rebind"]["targets"], 4)
        self.assertEqual(counts["ballot_rebind"]["replicated"], 1)
        self.assertEqual(counts["ballot_rebind"]["mixed"], 1)
        self.assertEqual(counts["ballot_rebind"]["stable"], 0)
        with self.assertRaises(ValueError):
            repeated(rows+rows[:1])

    def test_only_a_fixed_command_pair_proves_consumer_contrast(self):
        from tests.bench.v22_conditional_prices import reduce_rows

        a, b = price([6, 3, 1]), price([6, 3, 1], complete=True)
        b["first"] = [6, 1, 7]
        def run(paid):
            return dict(first=paid["first"], landed=True, direct=False, guarded=True, gate=True,
                        state="natural", progress=0, roles={"control": paid, "rebind": paid, "physical": paid})
        task = dict(consumer=a["second"], output=[[0, 0, 9]], program="a", goals=[[0, 0, 5]], holds=[])
        row = dict(step=1, game="a", prefix="p", use=task, anchor="base", voted=False, initial={}, mode="universal",
                   adjacency="unverified", arms={"ballot": run(a), "active": run(b), "coverage": run(a)},
                   first={"coverage": a["first"]})
        results = reduce_rows([row])
        self.assertEqual(results["paired"]["ballot_physical_to_active_physical"]["gained"], 1)
        row["arms"]["active"]["roles"]["physical"] = dict(b, second=[6, 4, 1])
        with self.assertRaises(ValueError):
            reduce_rows([row])
    def test_missing_duplicate_and_crossed_physical_requests_are_rejected(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tests.bench.v22_conditional_prices import wires
        from tests.bench.v22_dispatch_probes import branch_key
        from scripts.v22_forks import file_digest

        with TemporaryDirectory() as temp:
            folder = Path(temp)
            game, address, cmd = "game", "before", [6, 3, 4]
            name = branch_key(game, address, cmd)
            source = folder/(name+".jsonl.gz")
            source.write_bytes(b"arbitrary receipt bytes")
            proof = dict(sha256=file_digest(source), guid="a", card="b", verified=2, status="aligned")
            original = dict(file=source.name, mode="new", id=name, command=cmd, game=game, prefix=address,
                            proof=proof, stamp="first")
            intent = dict(mode="new", physical=name, slot=name, claim="first")
            copies = [intent, dict(intent, mode="shared", claim="later")]
            summary = dict(receipts={name: original}, physical=copies, counts=dict(new=1, shared=1,
                           aligned=1, prefix_commands=2))
            self.assertEqual(wires(folder, summary), {proof["sha256"]})
            for altered in (copies[::-1], [intent], [intent, intent]):
                with self.assertRaises(ValueError):
                    wires(folder, dict(summary, physical=altered))
            with self.assertRaises(ValueError):
                wires(folder, dict(summary, receipts={name: dict(original, command=[6, 4, 3])}))
            source.write_bytes(b"changed receipt")
            with self.assertRaises(ValueError):
                wires(folder, summary)
