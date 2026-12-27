"""Read generation accounting must bind every round to the preceding grant."""
from copy import deepcopy
import unittest

from scripts.v21_read_generation import compare_read_route, read_cases, unedited


class ReadApplications(unittest.TestCase):
    def setUp(self):
        self.ports = [dict(cost=1, inputs=[]) for _ in range(4)]
        self.route = dict(work=14, selected=[1], conflict=[dict(selected=[], cut=[1, 2, 3])])
        self.traces = []
        self.counts, self.samples = read_cases(unedited(), dict(root="a"), 3, [self.route] * 2,
                                               ports=self.ports, traces=self.traces)

    def test_paired_timing_retains_every_sample_and_separates_games(self):
        from tests.bench.v22_read_timing import verdict
        games = ["a", "b"]
        events = []
        for i in range(1, 13):
            sides = ["parent", "child"] if i % 2 else ["child", "parent"]
            for arm in sides:
                for game in games:
                    elapsed = 3 if arm == "parent" else 1 if game == "a" else 4
                    events.append(dict(trial=i, arm=arm, game=game, time=elapsed, bytes=1, gctime=0, compile_time=0))
        self.assertTrue(verdict(events, games, "total")["faster"])
        self.assertFalse(verdict(events, games, "b")["faster"])
        self.assertEqual(verdict(events, games, "a")["pairs_faster"], 12)
        for broken in (events[:-1], events[2:4] + events[:2] + events[4:],
                       [dict(events[0], trial=True), *events[1:]], [dict(events[0], time=float("nan")), *events[1:]]):
            with self.assertRaisesRegex(ValueError, "timings"):
                verdict(broken, games, "total")

    def test_transfer_reprices_every_cut_and_rejects_changed_answers(self):
        from tests.bench.v22_read_transfer import replay
        route = dict(self.route, work=1)
        panel = []
        compared = replay(unedited(), unedited(), [route, route], ports=self.ports, panel=panel)
        self.assertEqual([r["position"] for r in panel], [1, 2])
        self.assertEqual(panel[0]["rounds"], panel[1]["rounds"])
        self.assertEqual([r["q"]["rows"] for r in panel[0]["rounds"]], [[], [[1, 2, 3]]])
        self.assertTrue(all(r["parent"] == r["child"] for r in panel[0]["rounds"]))
        self.assertEqual(compared["status"], "equal")
        self.assertEqual(compared["child"]["rounds"], 2)
        self.assertEqual(compared["child"]["states"]*2, self.counts["states"])
        with self.assertRaisesRegex(ValueError, "Unbound read generation round"):
            replay(unedited(), unedited(), [dict(route, selected=[2])], ports=self.ports)

    def test_actual_work_priced_per_definition_and_budget(self):
        from scripts.v21_read_generation import actual_read_work
        pairs = [compare_read_route(unedited(), self.route, trace) for trace in self.traces]
        packet = dict(counters=self.counts)
        legacy = actual_read_work(packet, pairs, self.traces, False)
        self.assertEqual(legacy["child"]["rounds"], 4)
        packet["execution"] = dict(executed={k: v//2 for k, v in self.counts.items()})
        once = actual_read_work(packet, pairs, self.traces, True)
        self.assertEqual(once["status"], "equal")
        self.assertEqual(once["child"]["rounds"], 2)
        # The withdrawn program can have a different remaining budget.
        # The two occurrences must then be paid separately by that arm.
        pairs[1]["rounds"][1]["parent_limit"] -= 1
        split = actual_read_work(packet, pairs, self.traces, True)
        self.assertEqual(split["parent"]["rounds"], 3)
        self.assertEqual(split["child"]["rounds"], 2)
        self.assertEqual(split["status"], "reduced")
        packet["execution"]["executed"]["states"] += 1
        with self.assertRaisesRegex(ValueError, "Detached read execution"):
            actual_read_work(packet, pairs, self.traces, True)

    def test_independent_replay_rejects_early_reuse_reset_and_swapped_accounting(self):
        from types import SimpleNamespace
        from scripts.v22_health import identity
        from scripts.v22_read_health import ReadHealth, measured_methods, method_counts, match_methods
        from scripts.v22_reflection import bind_read_methods

        log = ReadHealth()
        signed = []
        summary = dict(game="g", actions=3, last_prefix="current")
        prices = dict(publications=[], applications=[], charged=0)
        audit = SimpleNamespace(read_health=log, reader=SimpleNamespace(comparisons=lambda: prices))
        for i in range(1, 4):
            event, before = f"e{i}", f"e{i-1}"
            if i == 3:
                log.reset()
                before = "reset"
            actual = dict(event_id=event, command_ref=f"c{i}", action=dict(id=1), before_ref=before,
                          dispatch=dict(decision_sha256=f"d{i}"))
            signed.append(dict(event=event, before=before, command=f"c{i}", action=[1,-1,-1], decision=f"d{i}"))
            sample = dict(order=i, event=event, before=before, root=f"r{i}", questions=1, opportunity=None,
                          status="first_training", proof=None, reasons={}, work=None, publication=None,
                          program="base", parent=None, roots=[])
            if i == 1:
                sample.update(status="verified", publication="v1", roots=["r1"])
                prices["publications"].append(dict(through=i, roots=["r1"], definition="v1",
                                                   prior=None, parent="base", child="f1"))
            else:
                sample.update(proof="v1", reasons={"v1": "used"}, program="f1", parent="base",
                              work=dict(status="reduced", savings=dict(states=3, extensions=1),
                                        parent=dict(states=8, extensions=2), child=dict(states=5, extensions=1)))
                prices["applications"].append(dict(event=event, root=f"r{i}", order=i, grant="v1",
                                                   before="base", after="f1", pairs=[{}]))
                prices["charged"] += 1
            log.accept(actual, (dict(event_id=before), dict(game_id="g")), sample)

        report, costs = measured_methods(audit)
        result = match_methods(report, signed, summary)
        populations = result["populations"]
        self.assertEqual((populations["method_eligible"], populations["method_activated"],
                          populations["method_local_reuse"], populations["method_reduced"]), (1, 1, 1, 2))
        self.assertIsNone(report["speed_gain"])
        self.assertEqual(identity(costs), result["prices"])
        check = dict(read_generation_health=identity(report))
        bind_read_methods(check, dict(read_methods=result), summary)
        with self.assertRaisesRegex(ValueError, "Detached read consumer"):
            match_methods(report, [dict(signed[0], decision="d3"), *signed[1:]], summary)
        early = deepcopy(report)
        early["events"][0]["sample"].update(proof="v1", reasons={"v1": "used"})
        with self.assertRaisesRegex(ValueError, "prior grants"):
            method_counts(early)
        cross = deepcopy(report)
        cross["events"][2]["local_reuse"] = True
        cross["counts"]["local_reuse"] += 1
        with self.assertRaisesRegex(ValueError, "generation segment"):
            method_counts(cross)
        swapped = deepcopy(report)
        swapped["events"][1]["sample"]["work"]["child"]["states"] = 9
        with self.assertRaisesRegex(ValueError, "work comparison"):
            method_counts(swapped)
        with self.assertRaisesRegex(ValueError, "Different read method"):
            bind_read_methods(check, dict(read_methods=dict(result, prices="detached")), summary)
        prices["applications"].reverse()
        with self.assertRaisesRegex(ValueError, "Mixed read application"):
            measured_methods(audit)
        prices["applications"].reverse()
        prices["applications"][1]["before"] = "wrong-parent"
        with self.assertRaisesRegex(ValueError, "Mixed read application"):
            measured_methods(audit)

    def test_health_does_not_join_foreign_receipts_or_cross_resets(self):
        from scripts.v22_read_health import ReadHealth
        health = ReadHealth()
        self.assertIsNone(health.report()["ratios"]["improved"]["rate"])

        def use(i, *, losses=0, reset=False, grant="edit", swap=False):
            event, prior = f"e{i}", f"e{i-1}"
            if reset:
                health.reset()
                prior = "new"
            reading = dict(event="other" if swap else event, before=prior, root=f"r{i}", order=i,
                           publication=None if i > 1 else grant, proof=grant if i > 1 else None,
                           opportunity=None, roots=["r1"], questions=1, status="no_witness",
                           reasons={grant: "used"} if i > 1 else {}, work=None)
            if i > 1:
                reading["work"] = dict(status="regressed" if losses else "equal",
                                       savings=dict(states=-losses, extensions=0))
            health.accept(dict(event_id=event, command_ref=f"c{i}", action=dict(id=1), before_ref=prior),
                          (dict(event_id=prior), dict(game_id="game")), reading)

        use(1)
        with self.assertRaisesRegex(ValueError, "receipt"):
            use(2, swap=True)
        with self.assertRaisesRegex(ValueError, "receipt"):
            use(2, grant="wrong")
        for i in range(2, 17):
            use(i, losses=int(i in (7, 12, 16)))
        self.assertEqual([w["failures"] for w in health.windows], [0, 1, 2])
        self.assertEqual([w["worsening"] for w in health.windows], [False, False, True])
        self.assertEqual(health.first["edit"]["event"], "e7")
        with self.assertRaisesRegex(ValueError, "prefix"):
            use(16)
        for i in range(17, 32):
            use(i, reset=i == 17, losses=int(i in (17, 18, 19, 22, 23, 24, 27, 28, 29, 30)))
        self.assertEqual(health.counts["worsening"], 1)
        self.assertEqual(health.counts["local_reuse"], 15)
        self.assertEqual(health.counts["comparable"], 30)
        self.assertFalse(health.steps[-1]["local_reuse"])

    def test_opportunities_consume_parent_forks_and_consistent_selectors(self):
        from scripts.v21_read_generation import read_opportunity
        hidden = dict(id="yes", q=dict(rows=[[1, 2, 3], [1, 2, 4], [2, 3, 4]],
                                      costs=[5, 1, 5, 1], resources=[[]]*4, prices=[]),
                      trace=dict(forks=[dict(selected=[], remaining=[1, 2, 3])]))
        off = dict(id="no", q=dict(rows=[[1, 2, 3], [1, 4, 5], [2, 4, 6], [3, 5, 6]],
                                   costs=[1]*6, resources=[[]]*6, prices=[]), trace=hidden["trace"])
        self.assertEqual(read_opportunity([off]), dict(forks=1, selectors=7, aliases=5,
                                                       exchanges=4, conclusions=2, witness=None))
        self.assertEqual(read_opportunity([off, hidden])["witness"],
                         dict(id="yes", fork=1, selectors=[3, 4, 6], kind="conclusion",
                              proof=dict(port=2, charge=1, covered=3, alternatives=3)))

    def test_read_opportunities_require_frozen_parent_accounting(self):
        from scripts.v21_effect_invention import InventionAudit
        for factor, enabled, claimed in [(0, 1, 1), (1, 0, 1), (1, 1, 0), (1, True, True), (1, 1, True), (1, 2, 2)]:
            session = dict(effect_invention_version=1, read_generation_version=1, read_factor_version=factor,
                           confirmation_source_version=2, frozen=False, read_opportunity_version=enabled)
            decision = dict(read_generation_version=1, read_factor_version=factor, read_opportunity_version=claimed)
            with self.assertRaisesRegex(ValueError, "read opportunity protocol"):
                InventionAudit().verify(session, decision, {}, {}, None, None)

    def test_repeated_calls_have_two_bills_and_one_training_example(self):
        self.assertEqual(len(self.traces), 2)
        self.assertEqual(len(self.samples), 1)
        comparison = compare_read_route(unedited(), self.route, self.traces[0])
        self.assertEqual(len(comparison["rounds"]), 2)
        self.assertEqual(comparison["status"], "equal")
        self.assertEqual(comparison["child_work"], self.route["work"])
        self.assertEqual(comparison["parent_work"], self.route["work"])
        self.assertEqual(comparison["parent"], comparison["child"])
        self.assertEqual(comparison["parent"]["states"] * 2, self.counts["states"])
        self.assertEqual(comparison["rounds"][1]["parent_limit"], 99990)

    def test_search_factors_preserve_independent_charges_and_one_training_vote(self):
        actual = {}
        counts, seeds = read_cases(unedited(), dict(root="a"), 3, [self.route]*2,
                                   ports=self.ports, execution=actual)
        self.assertEqual((counts, seeds), (self.counts, self.samples))
        self.assertEqual(actual["rounds"], 4)
        self.assertEqual(actual["reused"], [[3,1], [4,2]])
        self.assertEqual({k: 2*v for k,v in actual["executed"].items()}, counts)
        other = deepcopy(self.route)
        other["conflict"][0]["cut"] = [1, 2, 4]
        fresh = {}
        read_cases(unedited(), dict(root="b"), 3, [self.route, other], ports=self.ports, execution=fresh)
        self.assertEqual(fresh["reused"], [[3,1]])
        self.assertGreater(fresh["executed"]["states"], actual["executed"]["states"])

    def test_incomplete_parent_cannot_claim_savings(self):
        comparison = compare_read_route(unedited(), self.route, self.traces[0], parent_budget=11)
        self.assertEqual(comparison["status"], "incomplete")
        self.assertIsNone(comparison["savings"])
        self.assertIsNone(comparison["parent_work"])
        self.assertEqual(comparison["rounds"][-1]["status"], "work_limit")
        blocked = compare_read_route(unedited(), self.route, self.traces[0], parent_budget=9)
        self.assertEqual(blocked["status"], "incomplete")
        self.assertEqual(blocked["rounds"][-1]["status"], "exhausted")

    def test_changed_parent_answer_or_detached_trace_is_rejected(self):
        trace = deepcopy(self.traces[0])
        trace[-1][2]["selected"] = [3]
        with self.assertRaises(ValueError):
            compare_read_route(unedited(), self.route, trace)
        with self.assertRaises(ValueError):
            compare_read_route(unedited(), self.route, self.traces[0][:-1])
        wrong = deepcopy(self.route)
        wrong["conflict"][0]["cut"] = [1, 2]
        with self.assertRaises(ValueError):
            compare_read_route(unedited(), wrong, self.traces[0])
