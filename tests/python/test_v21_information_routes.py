from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_information_routes import InformationAudit, check_routes, preference, relation
from tests.bench.v14_program_process import Fairness


class InformationRoutes(unittest.TestCase):
    @staticmethod
    def prior(row):
        previous = Fairness()
        previous.remaining = dict.fromkeys(row["previous"])
        previous.round_number = row["number"]
        return previous

    def test_history_keeps_its_own_rank(self):
        rows = [dict(action=i, rank=i, priority=[False, False, 0], unseen=i == 3,
                     information=p) for i, p in enumerate([0.1, 0.9, 0.2], 1)]
        order = dict(rows=rows, scored=True, history_active=True)
        self.assertEqual([preference(order, i, h) for i in (False, True) for h in (False, True)], [1, 3, 2, 3])
        rows[-1].update(priority=[False, False, 1])
        self.assertEqual(preference(order, True, True), 2)
        self.assertEqual(preference(dict(order, scored=False), True, True), 1)

    def test_history_ticket_keeps_its_own_service(self):
        binding = dict(prefix="earlier", baseline=dict(id=2), history=dict(ticket="another"))
        p = dict(source="relation", reason="test_history_response", subject=[binding])
        self.assertFalse(relation(p))
        binding.update(action=dict(id=1))
        self.assertFalse(relation(p))
        del binding["history"]["ticket"]
        self.assertTrue(relation(p))

    def test_legacy_and_isolated(self):
        legacy = InformationAudit(None, None, 0)
        legacy.observe({}, {}, False)
        with self.assertRaises(ValueError):
            legacy.observe(dict(information_designs=[]), {}, False)
        active = InformationAudit(None, None, 1)
        for v in (None, False, True, 0, 2):
            with self.assertRaises(ValueError):
                active.observe(dict(information_route_version=v), {}, False)
        isolated = dict(information_route_version=1, isolated_probe={})
        active.observe(isolated, {}, True)
        with self.assertRaises(ValueError):
            active.observe(dict(isolated, task_arbitration=dict(circuit_routes={})), {}, True)

    @unittest.skipUnless(os.getenv("TDDE_INFORMATION_ROUTES"), "needs Julia arbitration records")
    def test_rebuild_all_eight_from_the_same_paid_round(self):
        rows = json.loads(Path(os.environ["TDDE_INFORMATION_ROUTES"]).read_bytes())
        self.assertEqual(len(rows), 10)
        commands = questions = evaluations = 0
        for row in rows:
            prior = self.prior(row)
            actual = row["arb"]
            route = check_routes(actual, prior, set(), enabled=True)
            self.assertEqual(len(route["cases"]), 8)
            evaluations += len(route["outcomes"])
            commands += sum(c["changed_command"] for c in route["cases"])
            questions += sum(c["changed_question"] for c in route["cases"])
            with self.assertRaises(ValueError):
                check_routes(actual, prior, set(), enabled=False)
            for tamper in (lambda r: r["cases"].pop(),
                           lambda r: r["cases"][0].update(id=True),
                           lambda r: r["cases"][3].update(direct=False),
                           lambda r: r["cases"][-1].update(changed_command=1),
                           lambda r: r["outcomes"][-1]["result"]["independent"].pop(),
                           lambda r: r["outcomes"][1]["cost"].update(elapsed_ns=-1),
                           lambda r: r["outcomes"][0]["result"]["trace"]["choice"].update(question="new"),
                           lambda r: r["outcomes"].append(r["outcomes"][0]),
                           lambda r: r.update(order=None) if r["order"] else r["direct_slots"].pop()):
                case = deepcopy(actual)
                tamper(case["circuit_routes"])
                with self.assertRaises(ValueError):
                    check_routes(case, prior, set(), enabled=True)
            self.assertEqual(set(prior.remaining), set(row["previous"]))
            self.assertEqual(prior.round_number, row["number"])
        self.assertGreater(commands, 0)
        self.assertGreater(questions, 0)
        self.assertLess(evaluations, 8*len(rows))
        first = rows[0]
        for tamper in (lambda o: o.update(scored=False),
                       lambda o: o["rows"][0].update(information=None),
                       lambda o: o["rows"][1].update(information=0),
                       lambda o: o["rows"][-1].update(unseen=False),
                       lambda o: o.update(delayed=False),
                       lambda o: o.update(prefix="changed"),
                       lambda o: o["rows"].pop()):
            arb = deepcopy(first["arb"])
            tamper(arb["circuit_routes"]["order"])
            with self.assertRaises(ValueError):
                check_routes(arb, self.prior(first), set(), enabled=True)

    @unittest.skipUnless(os.getenv("TDDE_INFORMATION_ROUTES"), "needs Julia arbitration records")
    def test_no_credit_for_a_missing_design(self):
        first = json.loads(Path(os.environ["TDDE_INFORMATION_ROUTES"]).read_bytes())[0]
        audit = InformationAudit(None, None, 1)
        with self.assertRaisesRegex(ValueError, "posterior"):
            audit.observe(dict(task_arbitration=first["arb"], information_route_version=1), {}, False)
