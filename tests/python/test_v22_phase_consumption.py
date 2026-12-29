"""Adversarial receipts and direct enumeration for paid phase consumption."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v21_effect_invention import emitted_rows
from scripts.v22_capabilities import checked_phase_routes
from scripts.v22_health_review import PhaseReview, phase_batch, phase_events
from scripts.v22_phase_lineage import PhaseLineage
from tests.bench.v22_phase_consumption import (
    ablation_counts, endpoint_readers, frozen_layers, join_reuses, phase_deletions, settled_uses,
)


class PaidComposition(unittest.TestCase):
    def test_deleting_one_admitted_definition_matches_complete_recomposition(self):
        frame = [[0, 0]]
        cells = [[0, 0, 1], [1, 0, 1]]

        def part(i, code):
            p = dict(definition=str(i), admission="grant" if code else None, cells=cells, value=code or 1)
            if code == 3:
                p.update(release=dict(fit=dict(status="competing"), reads=[[1, 1], [1, 2]], sources=["old"]))
            if code == 4:
                p.update(release=dict(fit=dict(status="blocked")))
            return p

        def oracle(rows):
            writes = emitted_rows(frame, 0, [p for p in rows if p["admission"]])["writes"]
            return set(map(tuple, writes))

        for codes in product(range(5), repeat=4):
            parts = [part(i, c) for i, c in enumerate(codes)]
            full = oracle(parts)
            lost, exposed = phase_deletions(frame, parts, sorted(full))
            for i in range(len(parts)):
                without = oracle(parts[:i]+parts[i+1:])
                self.assertEqual(lost[str(i)], sorted(full-without))
                self.assertEqual(exposed[str(i)], sorted(without-full))
        with self.assertRaises(ValueError):
            phase_deletions(frame, [part(1, 1)], [])

    def test_frozen_final_is_scored_independently_of_local_proposals(self):
        committed = [0, 0, 0, 0, 2]
        ticket = dict(forecast=dict(edits=[committed], expects_empty=False), transport=None, registration=None,
                      generation=dict(proposed=[committed], removed=[[0, 1, 0, 0, 2]]))
        summary = dict(exact=True, hits=1, missed=0, covered=True, changed=1, predicted=1, wrong=0)
        values, result = frozen_layers(ticket, summary, [[0, 0]], [[2, 0]])
        self.assertEqual(values["local"], {(1, 0, 0, 2)})
        self.assertEqual((result["added_correct"], result["removed_correct"]), (1, 0))
        self.assertTrue(result["final_exact"])
        with self.assertRaises(ValueError):
            frozen_layers(ticket, dict(summary, hits=2), [[0, 0]], [[2, 0]])
        ticket["generation"]["proposed"] = [[0, 1, 0, 0, 2]]
        with self.assertRaises(ValueError):
            frozen_layers(ticket, summary, [[0, 0]], [[2, 0]])

    def setUp(self):
        payload = json.loads((Path(__file__).parents[1]/"fixtures/v22_scoped_programs.json").read_bytes())
        self.event, self.decision = payload["event"], payload["decision"]
        self.check = dict(payload["check"], action=self.event["action"], event_ref=self.event["event_id"],
                          scoped_settlement=payload["payment"])
        self.frames = payload["frames"]

    def paid(self, check):
        return settled_uses({}, self.event, self.decision, check, *self.frames, None)[0]

    def test_same_slot_aliases_are_not_new_suppliers_or_gain(self):
        uses = self.paid(self.check)
        groups, sites = endpoint_readers(self.decision, uses)
        self.assertEqual([len(p["applications"]) for p in groups], [1, 2, 1])
        self.assertEqual(dict(sites), {(1, 0, 1, 2): [1, 2]})
        uses[0].update(role="replaced", status="not_issued")
        self.assertEqual(endpoint_readers(self.decision, uses)[1][1, 0, 1, 2], [2])
        uses[1].update(status="refuted")
        with self.assertRaises(ValueError):
            endpoint_readers(self.decision, uses)

    def test_payment_order_status_binding_and_actual_command(self):
        for change in (lambda c: c.update(event_ref="future"), lambda c: c.update(action=dict(id=3)),
                       lambda c: c["scoped_settlement"].update(root="another"),
                       lambda c: c["scoped_settlement"]["applications"].reverse(),
                       lambda c: c["scoped_settlement"]["applications"][1].update(status="unreadable")):
            changed = deepcopy(self.check)
            change(changed)
            with self.assertRaises(ValueError):
                self.paid(changed)
        self.decision["scoped_uses"]["applications"][0]["binding"] = "other"
        with self.assertRaises(ValueError):
            self.paid(self.check)

    def test_equal_counts_do_not_link_a_different_source_removal(self):
        action = dict(event="E", command="cmd", experiment=dict(sealed_source_removal=dict(changed_command=True)))
        report = dict(game="G", actions=[action])
        route = dict(event="E", command="cmd", changed_command=True)
        checked = dict(game_id="G", actual_actions=1, phase_routes=[route])
        self.assertEqual(checked_phase_routes(report, checked), dict(routes=1, changed=1))
        for key, value in (("event", "other"), ("command", "other"), ("changed_command", 1)):
            with self.assertRaises(ValueError):
                checked_phase_routes(report, dict(checked, phase_routes=[dict(route, **{key: value})]))

    def test_distinct_frames_and_aliases(self):
        w = dict(write=[0, 0, 1, 2], layers=["local", "final"], existing_phase=True, suppliers=[1, 2],
                 coverage="covered", observed=2)
        p = dict(lost=[w], restored=[], admission="OK", index=2, use="A")
        row = dict(phase=[p, dict(p, use="B"), dict(p, index=1, use="C",
                   lost=[dict(w, layers=None, coverage="intermediate", suppliers=[])])],
                   experiment=dict(sealed_source_removal=None),
                   diagram=dict(graphs=2), quotients=[dict(status="supported"), dict(status="supported")])
        counts = ablation_counts([row])
        self.assertEqual((counts["lost"], counts["positions"], counts["endpoint_positions"]), (3, 2, 1))
        self.assertEqual((counts["supported_quotient"], counts["local_to_final_added"]), (1, 0))
        self.assertEqual(counts["no_source_contrast"], 1)
        row.update(diagram=None)
        self.assertEqual(ablation_counts([row])["supported_quotient"], 0)


def repair():
    """A real PhaseLineage instance. Three definitions share one receipt and one rebinding."""
    trace, rows = PhaseLineage(), []
    for n in range(1, 6):
        ref, before = "e"+str(n), "later-independent-prefix" if n == 5 else "e"+str(n-1)
        root, group = "paid-"+ref, "group-"+ref
        phase = dict(kind="indexed", index=0)
        event = dict(sequence=n, event_id=ref, before_ref=before)
        active, images, consumers, results, decisions, paid = [], [], [], [], [], []
        for k in range(3):
            child = n >= 3
            name, grant = ("new" if child else "old")+str(k), "grant"+str(k)
            if n in (1, 3):
                sources = [dict(before="early", event="training")]
                if child:
                    sources.append(dict(before="e1", event="e2"))
                route = dict(selected=[1, 2] if child else [1], deletions=[])
                if child:
                    route["deletions"].append(dict(left=[2, k, 0], right=[1, 1, 0], removed=2))
                images.append(dict(definition=name, program=dict(old=0, value=k+1, phase=phase),
                                   sources=sources, binding="same", path=dict(question="q", definition="path", route=route)))
                continue
            decision = {2: "refuted", 4: "admitted", 5: "used"}[n]
            status = "refuted" if n == 2 else "supported"
            use = dict(reader="phase", id=ref+name, definition=name, role="same_command", binding="bind",
                       slot=k+1, status=status)
            consumers.append(use)
            admission = grant if n == 5 else None
            wrong = [[k, 0]] if n == 2 else []
            active.append(dict(definition=name, admission=admission, cells=[[k, 0, 1]], phase=phase, value=k+1))
            results.append(dict(definition=name, status=status, wrong=wrong))
            proof = dict(id=grant, event=ref, before=before, group=group, definition=name, source_groups=["g1", "g2"])
            decisions.append(dict(definition=name, status=decision, admission=proof))
            deleted = [dict(layers=["local", "final"], write=[k, 0, 0, k+1], coverage="covered",
                            observed=k+1, existing_phase=False, suppliers=[])] if admission else []
            paid.append(dict(use=use["id"], question="q", definition=name, slot=k+1, admission=admission,
                             phase=0, index=0, role=use["role"], verdict=status, decision=decision, binding="bind",
                             wrong=wrong, lost=deleted, restored=[]))
        f = [[0, 0, 0]]
        answer = dict(trace=dict(parts=active), relations=[emitted_rows(f, 0, active)])
        result = dict(parts=results, generation=dict(accepted=images, decisions=decisions))
        trace.observe(event, root, answer, result, consumers, group, f, [[[1, 2, 3]]])
        rows.append(dict(segment=1, sequence=n, step=n, before=before, event=ref, group=group, root=root,
                         prefix="prefix"+ref, response="response"+ref, command="c"+str(n), attempt="attempt",
                         experiment=dict(sealed_source_removal=dict(trial=dict(action=1), changed_command=False)),
                         boundary="continuous", payment="check"+ref,
                         action=[1, -1, -1], decision="digest"+ref, generated=[x["definition"] for x in images],
                         phase=paid))
    return rows, trace.report()


def feedback(rows, lineage):
    independent = join_reuses(rows, lineage)
    report = dict(game="G", last_prefix="end", status="verified", causal_authority=False, actions=rows,
                  lineage=lineage, deletions=ablation_counts(rows),
                  counts=dict(actions=len(rows), phase=sum(len(r["phase"]) for r in rows)), independent=independent)
    pending = [(r["event"], r["response"], [
        [p[k] for k in ("use", "slot", "definition", "role", "binding", "question")] for p in r["phase"]]) for r in rows]
    return report, pending


class PhaseFaults(unittest.TestCase):
    def test_three_paid_programs_one_reused_event_and_no_global_gain(self):
        report, pending = feedback(*repair())
        result = phase_events(report, pending, 5)
        self.assertEqual(result["independent"]["applications"], 3)
        self.assertEqual(result["independent"]["events"], 1)
        self.assertEqual(result["independent"]["positions"], 3)
        self.assertEqual(result["independent"]["covered"], 3)
        self.assertEqual(result["independent"]["no_phase_free_endpoint"], 3)
        health = dict(phase_consumption=result, actions=5, totals=dict(phase_pending=9))
        case = dict(game="G", receipts=dict(last_prefix="end"), health=health)
        summary = phase_batch([case])["phase_consumption"]
        for foreign in (dict(case, game="other"), dict(case, receipts=dict(last_prefix="same-length-other-game"))):
            with self.assertRaises(ValueError):
                phase_batch([foreign])
        self.assertIsNone(summary["control_gain"])
        self.assertIsNone(summary["phase_prediction_gain"])
        self.assertTrue(all(slot["reuse"] for slot in result["events"][-1]["readers"]))
        result["events"].append(result["events"][-1])
        with self.assertRaises(ValueError):
            phase_batch([case])

    def test_reject_mismatched_consumer_and_cross_boundary_chain(self):
        for change in (lambda r, link: r[2].update(generated=[]),
                       lambda r, link: r[-1].update(segment=2),
                       lambda r, link: link["reuses"].append(link["reuses"][0]),
                       lambda r, link: r[1]["phase"][0].update(slot=2),
                       lambda r, link: r[3].update(attempt="other"),
                       lambda r, link: r[3].update(prefix=r[4]["prefix"]),
                       lambda r, link: r[-1]["phase"][0].update(admission="new-authority"),
                       lambda r, link: link["failure"].update(binding="other"),
                       lambda r, link: link["witnesses"][0].update(counterexample=[2, 123, 0]),
                       lambda r, link: link["validation"]["grant"].update(group="borrowed"),
                       lambda r, link: link["reuses"][0].update(independent=False),
                       lambda r, link: link["reuses"][0].update(unique_phase_writes=[])):
            rows, trace = repair()
            change(rows, trace["links"][0])
            with self.assertRaises(ValueError):
                join_reuses(rows, trace)

    def test_without_independent_prefix_it_stays_pending(self):
        rows, trace = repair()
        rows[-1].update(before=rows[-2]["event"])
        for link in trace["links"]:
            link["reuses"][0].update(before=rows[-2]["event"], independent=False)
        trace.update(independent_events=0, unique_phase_writes=0)
        report, pending = feedback(rows, trace)
        result = phase_events(report, pending, 5)
        self.assertTrue(result["revisions"])
        self.assertEqual(result["independent"]["applications"], 0)
        self.assertEqual(result["deletions"]["applications"], 3)
        self.assertFalse(any(u["reuse"] for row in result["events"] for u in row["readers"]))

    def test_repeat_or_missing_chain_is_rejected(self):
        rows, trace = repair()
        with self.assertRaises(ValueError):
            join_reuses(rows+[rows[-1]], trace)
        with self.assertRaises(ValueError):
            join_reuses(rows, dict(trace, links=trace["links"]*2))
        with self.assertRaises(ValueError):
            join_reuses(rows, dict(trace, links=[]))
        for slot in rows[-1]["phase"]:
            slot["use"] = "duplicate"
        with self.assertRaises(ValueError):
            join_reuses(rows, trace)

    def test_pending_order_definition_and_root_must_all_match(self):
        report, pending = feedback(*repair())
        for change in (lambda x: x[-1][2].reverse(), lambda x: x[-1][2][0].__setitem__(2, "foreign"),
                       lambda x: x.pop(), lambda x: x.__setitem__(3, x[-1])):
            altered = deepcopy(pending)
            change(altered)
            with self.assertRaises(ValueError):
                phase_events(report, altered, 5)
        with self.assertRaises(ValueError):
            phase_events(dict(report, causal_authority=True), pending, 5)

    def test_observer_and_payment_reviewer_agree_on_session_version(self):
        from tests.bench.v22_phase_consumption import review
        with TemporaryDirectory() as directory:
            public = Path(directory)
            (public/"learning").mkdir()
            for scoped, branches, frozen in ((6, 2, False), (5, 1, False), (5, 0, False),
                                             (4, 1, False), (6, 2, True), (0, 0, False)):
                (public/"learning/session.json").write_text(
                    json.dumps(dict(scoped_use_version=scoped, phase_branch_version=branches, frozen=frozen)))
                expected = scoped in (5, 6) and branches > 0 and not frozen
                self.assertEqual(PhaseReview(public, 5).enabled, expected)
                if expected:
                    with self.assertRaisesRegex(ValueError, "No signed payment"):
                        review(public, "g", [], "")
                else:
                    self.assertEqual(review(public, "g", [], "")["status"], "unavailable")
            for scoped, branches in ((7, 2), (6.0, 1), (-1, 1), (6, True), (6, 3), (True, 0)):
                (public/"learning/session.json").write_text(
                    json.dumps(dict(scoped_use_version=scoped, phase_branch_version=branches, frozen=False)))
                with self.subTest(scoped=scoped, branches=branches):
                    self.assertRaisesRegex(ValueError, "Unknown phase consumer protocol", review, public, "g", [], "")
                    self.assertRaisesRegex(ValueError, "Unknown phase consumer protocol", PhaseReview, public, 5)

    def test_observer_cannot_silently_drop_a_phase_attempt(self):
        with TemporaryDirectory() as directory:
            public = Path(directory)
            (public/"learning").mkdir()
            (public/"learning/session.json").write_text(
                json.dumps(dict(scoped_use_version=5, phase_branch_version=1, frozen=False)))
            observed = PhaseReview(public, 5)
            measured = dict(counts={"phase_pending": 1}, boundary="continuous")
            with self.assertRaises(ValueError):
                observed.check({}, measured, dict(scoped_uses=dict(applications=[])))

    def test_only_comparable_questions_trigger_three_window_decline(self):
        sample = repair()[0][-1]
        actions = []
        for step in range(1, 16):
            row = deepcopy(sample)
            row.update(event="evt"+str(step), step=step, root="pay"+str(step))
            for p in row["phase"]:
                p.update(use=p["use"]+str(step), verdict="refuted" if step in (9, 11, 15) else "supported")
            actions.append(row)
        trace = dict(links=[], independent_events=0, unique_phase_writes=0)
        report, pending = feedback(actions, trace)
        result = phase_events(report, pending, 5)
        self.assertEqual(result["verdicts"]["worsening"], 1)
        signal, = result["events"][-1]["signals"].values()
        self.assertEqual(signal["failures_latest_first"], [2, 1, 0])
        actions[-1].update(segment=2)
        self.assertEqual(phase_events(report, pending, 5)["verdicts"]["worsening"], 0)
        actions[-1].update(segment=1)
        actions[-1]["phase"][0].update(verdict="unresolved")
        verdicts = phase_events(report, pending, 5)["verdicts"]
        self.assertEqual((verdicts["worsening"], verdicts["open_questions"]), (1, 1))
        for p in actions[-1]["phase"][1:]:
            p.update(verdict="supported")
        self.assertEqual(phase_events(report, pending, 5)["verdicts"]["worsening"], 0)


if __name__ == "__main__":
    unittest.main()
