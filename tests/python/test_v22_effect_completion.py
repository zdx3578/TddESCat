from copy import deepcopy
import json
import os
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

import numpy as np

from scripts import v22_effect_completion as use
from scripts.v22_experiment_placements import placement_obligation
from scripts.v22_operational import digest
from scripts.v22_placement_contexts import forecast_edits


def sealed(data):
    return dict(data, seal=digest(data))


class TerminalEffect(TestCase):
    def setUp(self):
        self.frame = np.uint8([[1, 2, 2], [1, 1, 1]])
        self.command = [1, -1, -1]
        self.forecast = dict(command=self.command, edits=[[0, 0, 0, 1, 4]], expects_empty=False)
        scope = dict(before="e4", extent=[2, 3], command=self.command)
        self.empty = dict(phase=dict(kind="final", index=None), writes=[], holds=[], conflicts=[],
                          proofs=[], full=False, closed=True)
        self.task = sealed(dict(scope=scope, end_count=None, relations=[self.empty], trace=dict(reason="observational")))
        self.grants = {"old": dict(seal="earlier", group="g", event="e3")}
        self.row = dict(binding="new", ancestor="old", previous="stamp", problem="problem", path="reuse", use=True,
                        value=3, prior=2, execution=dict(value=3), sites=[2, 3], final=[2, 2], slot=1)
        consumer = forecast_edits("e4", self.command, True, [self.row])
        law = dict(problem="problem", prior=2, value=3, targets=[2, 3])
        self.issue = dict(version=5, state="checked", control=False, consumer=consumer, complete=True, rows=[self.row],
                          programs=[law])
        self.order = dict(before="e4", selected=self.command, reads=["e2", "e3", "e4"], mode="full", authority=False,
                          placements=self.issue, seal="current")
        errors = dict(predicted=0, original=2, unchanged=2, latest=2, domain_last=None, final=2, cold=0)
        self.paid = dict(event="e5", boundary="continuous", placements=[
            dict(status="supported", group="h", separation="separate", equal=True, binding="new", errors=errors)])

    def complete(self, *, source=None, grant=None, task=None, order=None):
        return use.complete(task or self.task, self.order if order is None else order, self.forecast if source is None
                            else source, self.frame, self.grants if grant is None else grant)

    def test_exact_issued_scope_and_original_commitment(self):
        actual = self.complete()
        self.assertEqual(actual["relations"][0]["writes"], [[1, 0, 2, 3], [2, 0, 2, 3]])
        self.assertFalse(actual["relations"][0]["full"])
        self.assertFalse(actual["completion"]["control"])
        self.assertEqual(use.baseline(actual), self.task)
        for phase in (dict(phase={"kind": "indexed", "index": 0}), dict(holds=[[1, 0]]),
                      dict(writes=[[0, 0, 1, 4]]), dict(closed=False), dict(conflicts=[{}]), dict(full=True)):
            base = {k: v for k, v in self.task.items() if k != "seal"}
            new = sealed(dict(base, relations=[dict(self.empty, **phase)]))
            self.assertEqual(self.complete(task=new), new)
        self.assertEqual(self.complete(grant={}), self.task)
        self.assertEqual(self.complete(order=dict(self.order, mode="shadow")), self.task)
        self.assertEqual(self.complete(order=dict(self.order, placements=dict(self.issue, complete=False))), self.task)
        law = dict(self.issue["programs"][0], targets=[2, 3, 4])
        self.assertEqual(self.complete(order=dict(self.order, placements=dict(self.issue, programs=[law]))), self.task)
        for source in (dict(command=[2, -1, -1]), dict(edits=[[0, 1, 0, 2, 3]])):
            with self.assertRaises(ValueError):
                self.complete(source=dict(self.forecast, **source))
        for mode in ("no_discovery", "no_opportunity", "no_retention"):
            self.assertEqual(self.complete(order=dict(self.order, mode=mode)), self.task)
        changed = deepcopy(actual)
        changed["completion"]["baseline"]["relation"]["holds"] = [[1, 1]]
        changed["seal"] = digest({k: v for k, v in changed.items() if k != "seal"})
        with self.assertRaises(ValueError):
            use.baseline(changed)

    def test_unknown_late_withdrawal_and_exact_control_denominators(self):
        signed = self.complete()
        report = use.payment(signed, self.order, self.paid)
        self.assertEqual(report["status"], "supported")
        self.assertEqual(report["delta"]["cold"], 0)
        self.assertEqual(report["delta"]["final"], 2)
        self.assertIsNone(report["delta"]["domain_last"])
        for status in ("withdrawn", "unknown"):
            item = dict(self.paid["placements"][0], status=status)
            verdict = use.payment(signed, self.order, dict(self.paid, placements=[item]))
            self.assertEqual(verdict["status"], status)
            self.assertIsNone(verdict["delta"])
        with self.assertRaises(ValueError):
            use.payment(signed, dict(self.order, seal="forged"), self.paid)

    def test_frozen_sources_must_be_complete(self):
        root = Path(__file__).resolve().parents[2]

        def snapshot(missing, paths):
            return {k: (root/k).read_bytes() for k in paths if k != missing}

        with patch("scripts.v22_capabilities.snapshot", side_effect=snapshot):
            self.assertTrue(use.supplied("all_effect_completion"))
            for path in ("julia/TddESCat/src/EffectCompletion.jl", "scripts/v22_effect_completion.py",
                         "scripts/v21_effect_tasks.py", "julia/TddESCat/src/OnlineDriver.jl"):
                with self.assertRaises(ValueError):
                    use.supplied(path)
        with patch("scripts.v22_capabilities.snapshot", return_value={}):
            self.assertFalse(use.supplied("legacy_effect_completion"))

    def test_verified_source_cannot_be_replaced_by_current_or_partial_use(self):
        state = {}
        prior = dict(self.row, path="trial", binding="old", use=False)
        opening = dict(self.order, seal="earlier", frontier=dict(eligible=[1]),
                       placements=dict(self.issue, rows=[prior]))
        ack = dict(self.paid, event="e3", placements=[dict(self.paid["placements"][0], group="g", binding="old")])
        for eligibility in (dict(complete=False), dict(control=True), dict(state="incomplete")):
            use.remember(state, dict(opening, placements=dict(opening["placements"], **eligibility)), ack)
            self.assertEqual(state, {})
        use.remember(state, self.order | {"frontier": {"eligible": [1]}}, self.paid)
        self.assertEqual(state, {})
        for fail in ({"group": None}, {"binding": "different"}):
            invalid = dict(ack, placements=[dict(ack["placements"][0], **fail)])
            with self.assertRaises(ValueError):
                use.remember(state, opening, invalid)
            self.assertEqual(state, {})
        use.remember(state, opening, ack)
        self.assertEqual(state, self.grants)
        task = self.complete()
        real = dict(action_effect_task=task, adjacent_effect=dict(forecast=self.forecast))
        use.verify_order(real, self.order, self.frame, state, True)
        with self.assertRaises(ValueError):
            use.verify_order(real, self.order, self.frame, state, False)
        for defective in (self.task, dict(task, seal="replaced")):
            with self.assertRaises(ValueError):
                use.verify_order(dict(real, action_effect_task=defective), self.order, self.frame, state, True)
        use.remember(state, self.order, dict(self.paid, boundary="level_boundary"))
        self.assertEqual(state, {})
        with self.assertRaises(ValueError):
            use.verify_order(real, self.order, self.frame, state, True)

    def test_full_targets_and_endpoint_consistency_are_mandatory(self):
        partial = dict(self.row, final=[2, 3])
        supplier = forecast_edits("e4", self.command, True, [partial])
        mixed = dict(self.order, placements=dict(self.issue, rows=[partial], consumer=supplier))
        self.assertEqual(self.complete(order=mixed, source=dict(self.forecast, edits=[[0, 2, 0, 2, 3]])), self.task)
        with self.assertRaises(ValueError):
            self.complete(order=mixed)
        self.assertEqual(self.complete(source=dict(self.forecast, edits=[])), self.task)
        self.assertEqual(self.complete(order=dict(self.order, authority=True)), self.task)
        self.assertEqual(self.complete(order=dict(self.order, placements=dict(self.issue, control=True))), self.task)
        two = [dict(self.row, binding="b", final=[2], sites=[3]), dict(self.row, final=[2], sites=[2])]
        supplier = forecast_edits("e4", self.command, True, two)
        order = dict(self.order, placements=dict(self.issue, rows=two, consumer=supplier))
        split = self.complete(order=order)
        self.assertEqual([r["proof"] for r in split["relations"][0]["proofs"]], [["new"], ["b"]])
        wrong = dict(self.issue, rows=two[:1], consumer=forecast_edits("e4", self.command, True, two[:1]))
        self.assertEqual(self.complete(order=dict(order, placements=wrong)), self.task)


    def test_all_strict_signed_subsets(self):
        count = 0
        for n in range(2, 9):
            self.frame = np.full((1, n+1), 2, dtype=np.uint8)
            self.task = sealed(dict(scope=dict(self.task["scope"], extent=[1, n+1]), end_count=None,
                                    relations=[self.empty], trace=self.task["trace"]))
            targets = list(range(1, n+1))
            for bits in range(1, 2**n-1):
                protected = [k for k in targets if bits & (1 << (k-1))]
                added = sorted(set(targets)-set(protected))
                self.forecast["edits"] = [[0, k-1, 0, 2, 3] for k in protected]
                law = dict(self.issue["programs"][0], targets=targets, context=dict(state="consistent", misses=[]),
                           contrast=dict(state="extension", reference=protected, foreign=[]))
                self.issue.update(version=10, programs=[law])
                for sites in (targets, added):
                    self.row.update(sites=sites, final=[3 if k in protected else 2 for k in sites],
                                    latest=[2]*len(sites), reference=[2]*len(sites), cold=3, domain_last=2)
                    self.issue["consumer"] = forecast_edits("e4", self.command, True, [self.row])
                    task = self.complete()
                    self.assertEqual(task["relations"][0]["writes"], [[k-1, 0, 2, 3] for k in added])
                    self.assertEqual(task["completion"]["partitions"][0]["protected"], protected)
                    claim = placement_obligation(law, dict.fromkeys(protected, 3), set(targets)-set(sites),
                                                 set(), dict.fromkeys(targets, 3))

                    def projected(row, stamp=None):
                        issue = dict(self.issue, version=11, obstacles=[dict(slot=1, obligation=row)],
                                     programs=[dict(law, domain=stamp or digest(row))])
                        return self.complete(order=dict(self.order, placements=issue))

                    self.assertEqual(projected(claim), task)
                    self.assertEqual(projected(claim, stamp="other"), self.task)
                    for edits in (dict(targets=added), dict(protected=added), dict(omitted=added),
                                  dict(contested=protected), dict(foreign=protected)):
                        self.assertEqual(projected(dict(claim, **edits)), self.task)
                    self.paid["placements"][0]["actual"] = [3]*len(sites)
                    self.assertEqual(use.payment(task, self.order, self.paid)["delta"]["unchanged"], len(added))
                    result = use.extension_score(task, self.order, self.paid, self.frame, [[3]*n+[2]])
                    self.assertEqual(result, dict(protected=len(protected), added=len(added), outside=1, held=0,
                                                  before=len(added), after=0, external=0, previous=len(added),
                                                  current=0, net=1))
                    other = use.extension_score(task, self.order, self.paid, self.frame, [[3]*n+[7]])
                    self.assertEqual((other["external"], other["net"]), (1, 0))
                    held = deepcopy(self.paid)
                    held["placements"][0].update(group="g")
                    self.assertEqual(use.payment(task, self.order, held)["status"], "unknown")
                    with self.assertRaises(ValueError):
                        use.extension_score(task, self.order, held, self.frame, [[3]*n+[2]])
                    with self.assertRaises(ValueError):
                        use.extension_score(task, self.order, self.paid, self.frame, [[2]*(n+1)])
                    self.assertEqual(use.complete(self.task, self.order, self.forecast, self.frame, self.grants,
                                                  extensions=False), self.task)
                    self.assertEqual(self.complete(grant={}), self.task)
                for key, value in (("reference", []), ("foreign", added), ("state", "challenge")):
                    self.issue["programs"] = [dict(law, contrast=dict(law["contrast"], **{key: value}))]
                    self.assertEqual(self.complete(), self.task)
                self.issue["programs"] = [dict(law, targets=targets+[n+1])]
                self.assertEqual(self.complete(), self.task)
                self.issue["programs"] = [law]
                count += 1
        self.assertEqual(count, 494)

    def test_phase_audit_uses_the_producer_protocol_for_strict_extensions(self):
        from hashlib import sha256
        from scripts.v21_effect_tasks import EffectAudit, phase

        # Two complete empty examples of different durations force a final-only
        # empty observational obligation. Keep the supplier separate from it.
        image = self.frame.tolist()
        roots = [dict(event_id="e2", before_id="e1"), dict(event_id="e4", before_id="e3")]
        history = [(tuple(self.command), ref, image, [image]*n) for n, ref in enumerate(roots, 1)]
        scope = dict(self.task["scope"], cutoff=4, source="blob4", purpose="public_phase", version=1,
                     frame=sha256(self.frame.tobytes(order="F")).hexdigest())
        lesson = dict(paths=[], proposed=0, phase=phase(None), read_count=0, rules=[])
        trace = dict(reason="observational", sources=roots, gap="start", tasks=[lesson], reads=[0])
        self.task = sealed(dict(scope=scope, end_count=None, relations=[self.empty], trace=trace))
        self.forecast.update(edits=[[0, 2, 0, 2, 3]])
        self.row.update(final=[2, 3], reference=[2, 2], latest=[2, 3], cold=3, domain_last=2)
        claim = dict(targets=[2, 3], protected=[3], omitted=[], foreign=[], contested=[])
        program = dict(self.issue["programs"][0], context=dict(state="consistent", misses=[], missing=[]), domain=digest(claim),
                       contrast=dict(state="extension", reference=[3], foreign=[], unseen=[2], inputs=[2], known=[]))
        self.issue.update(version=11, programs=[program], obstacles=[dict(slot=1, obligation=claim)],
                          consumer=forecast_edits("e4", self.command, True, [self.row]))
        source = "38564f01633a0ece0660d67438381aa1047e6dc773fbb91ab6d0b44f6aa5fa1d"
        self.order.update(build=source, frontier=dict(eligible=[1]))
        self.paid["placements"][0]["actual"] = [3, 3]
        task = self.complete()
        self.assertEqual(task["completion"]["version"], 3)
        decision = dict(action_effect_task=task, search_experiment=self.order, adjacent_effect=dict(forecast=self.forecast))
        prior = dict(frame=[image], game_id="sample", guid="scope", available_actions=[1],
                     levels_completed=0, state="NOT_FINISHED")
        previous = dict(event_id="e4", sequence=4, response_blob="blob4"), prior
        result = dict(prior, frame=[[[1, 3, 3], [1, 1, 1]]])
        event = dict(event_id="e5", before_ref="e4", action=dict(id=1))
        verdict, _ = use.grade_use(decision, self.order, self.paid, prior, result, event)
        check = dict(action_effect_task=verdict, search_experiment=self.paid)
        session = dict(action_effect_task_version=1, frozen=False, search_experiment_version=1)
        pin = dict(implementation_commit="2f7cb1f9ac789dfc7ce7a5b6ee2e91e551a686c7", solver_source_sha256=source,
                   implementation_status="verified", learning_build=dict(source_sha256=source))

        def verify(record=decision):
            audit = EffectAudit(Path("sealed-public"))
            audit.history = history.copy()
            audit.effect_grants = self.grants.copy()
            audit.verify(session, record, check, event, previous, result)
            return audit.counts

        with patch("scripts.v22_phase_contract.supervision", return_value=pin):
            counts = verify()
            self.assertEqual((counts["terminal_added"], counts["terminal_vs_final"]), (1, 1))
            self.assertEqual((counts["terminal_protected"], counts["terminal_whole_net"]), (1, 1))
            with self.assertRaises(ValueError):
                verify(dict(decision, search_experiment=dict(self.order, build="2"*64)))
            with self.assertRaisesRegex(ValueError, "terminal effect resolution"):
                verify(dict(decision, action_effect_task=self.task))
            for commit, protocol in (("100fcbe19aa1c037d4a1a117db5fadd809304d1f", 0),
                                     ("9ce35b3522acd0cb43594b662e5ca8578ac68016", 1),
                                     ("8caf84953f77ae269e20ad5a8458a0315de99ca4", 2)):
                self.assertEqual(use.supplied(commit), protocol)
                pin["implementation_commit"] = commit
                with self.assertRaises(ValueError):
                    verify()

    def test_only_the_live_problem_grant_can_be_reused(self):
        leases = use.Grants()
        trial = dict(self.row, path="trial", binding="old", ancestor=None, use=False)
        issue = dict(self.issue, rows=[trial], origins=["g1", "g2"],
                     programs=[dict(self.issue["programs"][0], digest="law")])
        opening = dict(self.order, before="e2", reads=["e0", "e1", "e2"], seal="earlier",
                       frontier=dict(eligible=[1]), placements=issue)
        paid = dict(self.paid, event="e3", placements=[dict(self.paid["placements"][0], binding="old", group="g")])
        use.remember(leases, opening, paid)
        self.assertEqual(self.complete(grant=leases), self.complete())
        for missing in ("g1", "g", "old", "e3", "earlier", "law"):
            lost = deepcopy(leases)
            lost.revoke([missing])
            self.assertEqual(self.complete(grant=lost), self.task)
        self.assertIsNone(leases.opening(dict(self.row, problem="other"), self.command))
        self.assertIsNone(leases.opening(self.row, [2, -1, -1]))
        with self.assertRaises(ValueError):
            overlap = dict(paid, placements=[dict(paid["placements"][0], group="g1")])
            use.remember(use.Grants(), opening, overlap)

    @skipUnless(os.environ.get("TDDE_PLACEMENT_CASES"), "native placement receipts")
    def test_julia_issues_rebuilt_before_reading_the_receipt(self):
        from scripts.v21_effect_tasks import EffectAudit, grade
        from scripts import v22_experiment_placements as placement
        from scripts.v22_experiment_readers import Readers
        from scripts.v22_generated_reads import original

        cases = json.loads(Path(os.environ["TDDE_PLACEMENT_CASES"]).read_bytes())
        self.assertEqual(len(cases), 9)
        history, groups, book, audit = [], {}, {}, EffectAudit()
        hits = []
        for n, row in enumerate(cases, 1):
            frame = np.asarray(row["before"], dtype=np.uint8)
            order, task = row["order"], row["task"]
            self.assertEqual(order["seal"], digest({k: v for k, v in order.items() if k != "seal"}))
            self.assertEqual(order["reads"], ["e0"]+[s.event for s in history])
            if history:
                np.testing.assert_array_equal(history[-1].windows[-1], frame.ravel())
            command = order["selected"]
            pool = Readers(history, command, {}, groups, None, "full")
            issue = placement.commitment(pool, book, frame, order, order.get("predictions"), order.get("recursive"),
                                         row["forecast"], order.get("placements"), version=11)
            before = dict(game_id="example", guid="scope", frame=[row["before"]], levels_completed=0,
                          state="NOT_FINISHED", available_actions=order["menu"])
            _, relations, end = audit.prepare(use.baseline(task), (row["prior"], before), dict(id=command[0]))
            decision = dict(action_effect_task=task, adjacent_effect=dict(forecast=row["forecast"]))
            use.verify_order(decision, order, frame, audit.effect_grants, 3)
            if n == 9:
                initial = cases[4]["order"]
                for ref in (initial["seal"], initial["placements"]["programs"][0]["digest"], "g5", "g7"):
                    revoked = deepcopy(audit.effect_grants)
                    revoked.revoke([ref])
                    with self.assertRaises(ValueError):
                        use.verify_order(decision, order, frame, revoked, 3)
            event, paid = row["event"], row["paid"]
            key = event["event_id"]
            self.assertEqual(key, f"e{n}")
            self.assertEqual(event["before_ref"], row["prior"]["event_id"])
            groups[key] = row["root"]
            frames = np.asarray(row["frames"], dtype=np.uint8).reshape(-1, frame.size)
            if issue:
                payments = placement.measure(order, key, "continuous", frame.ravel(), frames[-1], groups)
                self.assertEqual(paid["placements"], payments)
                placement.retain(book, order, payments, key)
            if "completion" in task:
                expected, _ = use.grade_use(decision, order, paid, before, dict(before, frame=row["frames"]), event)
                hits.append((n, expected["completion"]["image"]["net"], expected["completion"]["delta"]["final"]))
            else:
                expected, _ = grade(row["before"], relations, row["frames"], "continuous", end, False)
                expected.update(seal=task["seal"], event=key)
            self.assertEqual(digest(expected), digest(row["report"]))
            use.remember(audit.effect_grants, order, paid)
            history.append(original(event, command, frame.ravel(), frames))
            audit.history.append((tuple(command), dict(event_id=key, before_id=event["before_ref"]),
                                  row["before"], row["frames"]))
        self.assertEqual(hits, [(7, 1, 1), (9, 1, 1)])
