"""破坏有序成员、按步付费、生成后的首次使用与独立对照。"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import v22_lifecycle as life
from scripts.v22_paid_chain import selected_capture


def payment(points, value, *, phase=0):
    return dict(id="p", members=points, expected=1, actual=value, phase=phase,
                status="unknown" if value is None else "supported" if value == 1 else "refuted")


class MemberPayments(TestCase):
    def setUp(self):
        self.points = [[2, 0], [0, 0], [1, 0]]
        self.program = dict(id="p", members=self.points, phase=0)
        self.issue = dict(extent=[1, 3], seal="issue", repairs=[self.program],
                          rows=[dict(id="cell", status="known", sites=[3, 1, 2], value=1, causes=["p"])])
        self.frames = [[[0, 14, 14]]]
        self.paid = [payment([[0, 0]], 0), payment([[2, 0], [1, 0]], 14)]

    def test_split_program_is_counted_once(self):
        row = dict(event="e", generated_reads=dict(seal="issue", examples=[
            dict(program=self.program, use=u) for u in self.paid]))
        data = dict(frame=self.frames)
        check = dict(generated_reads=dict(event="e", source="issue", uses=self.paid))
        result = life.member_review(row, dict(generated_reads=self.issue), check, data)
        self.assertEqual(dict(programs=1, members=3, groups=2, split=1, representatives=2,
                              whole_refuted=1, member_refuted=3), result)
        self.frames[0][0][0] = 1
        with self.assertRaisesRegex(ValueError, "member payment"):
            life.member_review(row, dict(generated_reads=self.issue), check, data)

    def test_missing_repeated_substituted_or_shuffled_member(self):
        for paid in (self.paid[:1], self.paid*2, self.paid[::-1], self.paid[:1]+[payment([[1, 0], [2, 0]], 14)]):
            with self.assertRaises(ValueError):
                life.member_outcomes(self.program, self.issue, paid, self.frames)
        for group in (self.points[::-1], self.points[:-1], [self.points[0]]*3):
            with self.assertRaises(ValueError):
                life.member_outcomes(dict(self.program, members=group), self.issue, self.paid, self.frames)

    def test_intermediate_phase_is_ordered_and_may_be_missing(self):
        for phase in (1, 2):
            program = dict(self.program, phase=phase)
            issue = dict(self.issue, phases=[dict(program, value=1)])
            paid = [payment([p], self.frames[0][0][p[0]] if phase == 1 else None, phase=phase)
                    for p in self.points]
            self.assertEqual(life.member_outcomes(program, issue, paid, self.frames), paid)
            with self.assertRaises(ValueError):
                life.member_outcomes(program, issue, paid[::-1], self.frames)
        for phase, group in ((-1, self.points), (1, [[-1, 0]]), (1, [[0, 1]])):
            program = dict(self.program, phase=phase, members=group)
            issue = dict(self.issue, phases=[dict(program, value=1)])
            with self.assertRaises(ValueError):
                life.member_outcomes(program, issue, [], self.frames)


class CommandClocks(TestCase):
    def setUp(self):
        self.commands = [dict(command="a")]
        self.trace = dict(ledger=[dict(generation=1, sequence=i, command=cmd, stage=phase, elapsed_ns=i)
                                  for i, (cmd, phase) in enumerate([("reset", "public_roundtrip"),
                                      ("a", "public_roundtrip"), ("a", "persist_check")], 1)],
                          per_command=dict(a=dict(public_roundtrip=2, persist_check=3)),
                          missing_or_repeated=[], unmeasured_tail=[[1, "a", "report"]],
                          total_ns=dict(public_roundtrip=2, persist_check=3, outside_completed_commands=1))

    def test_charge_only_completed_actions(self):
        self.assertEqual(life.check_clocks(self.commands, self.trace, preview=False),
                         dict(dispatches=1, measured_ns=5, incomplete=[], outside_ns=1,
                              open_intervals=[[1, "a", "report"]]))
        more = [*self.commands, dict(command="b")]
        self.trace["per_command"]["b"] = {}
        self.trace["missing_or_repeated"].append("b")
        self.assertEqual(life.check_clocks(more, self.trace, preview=True)["incomplete"], ["b"])
        with self.assertRaises(ValueError):
            life.check_clocks(more, self.trace, preview=False)

    def test_duplicate_negative_or_displaced(self):
        for field, value in (("elapsed_ns", -1), ("elapsed_ns", False), ("sequence", 2), ("command", "reset"),
                             ("stage", "public_roundtrip")):
            trace = deepcopy(self.trace)
            trace["ledger"][-1][field] = value
            with self.assertRaises(ValueError):
                life.check_clocks(self.commands, trace, preview=True)
        self.trace["per_command"]["a"]["persist_check"] = 1
        with self.assertRaises(ValueError):
            life.check_clocks(self.commands, self.trace, preview=True)

    def test_reopen_identical_execution_boundaries(self):
        with TemporaryDirectory() as root:
            public = Path(root)
            raw = public/"learning/execution.jsonl"
            raw.parent.mkdir()
            records = [dict(generation=1, sequence=i, command="a", stage="rank", counters={}, reuse={},
                            monotonic_ns=i*2, previous_ns=None if i == 1 else 2) for i in range(1, 4)]
            raw.write_text("".join(json.dumps(r)+"\n" for r in records))
            lines, gaps = life.measure(records[:2])
            trace = dict(ledger=lines, unmeasured_tail=list(map(list, gaps)))
            life.original_timing(public, trace, preview=True)
            with self.assertRaises(ValueError):
                life.original_timing(public, trace, preview=False)
            trace["ledger"][0]["elapsed_ns"] += 1
            with self.assertRaises(ValueError):
                life.original_timing(public, trace, preview=True)

    def test_last_window_is_disjoint_and_paid(self):
        rows = [dict(command=str(i), step=i, failures=[], progress=[i-1, i]) for i in range(1, 7)]
        trace = dict(per_command={r["command"]: {"learning": 5} for r in rows})

        def totals(part):
            return dict(generated_methods={}, generated_reads={}, generated_route=life.route_summary(part),
                        generated_by_action=life.by_action(part), capability=life.finite_window(part))
        windows = [dict(first=a, last=b, progress=[a-1, b], checked=b+1-a, tail=b-a < 4,
                        phases_ns=dict(learning=5*(b+1-a)), **totals(rows[a-1:b])) for a, b in ((1, 5), (6, 6))]
        summary = dict(actions=6, windows=windows, **totals(rows))
        result = life.verify_windows(rows, summary, trace)
        self.assertEqual([(25, False), (5, True)], [(r["measured_ns"], r["tail"]) for r in result])
        for mutation in (dict(first=5), dict(tail=False), dict(progress=[0, 6]), dict(phases_ns={})):
            with self.assertRaises(ValueError):
                life.verify_windows(rows, dict(summary, windows=[windows[0], dict(windows[1], **mutation)]), trace)
        with self.assertRaises(ValueError):
            life.verify_windows(rows, dict(summary, windows=windows[:-1]), trace)


class IssuedPrograms(TestCase):
    def test_prior_reset_scope_and_unique_consumer(self):
        issued = dict(status="empty", sources=["reset"], revision=dict(definition="learned"))
        calls = [dict(id=k, reader=k, definition="learned", status="supported") for k in ("joint", "relative")]
        paid = dict(status="settled", uses=calls, definition="learned", sources=["source"], needed=[3, 8],
                    missing=[0, 0], errors=[3, 4, 4], outcomes=[2, 1, 2], revision=None)
        rows = [dict(step=1, capability=issued), dict(step=2, event="payment", capability=paid)]
        known = dict(reset=0, source=1, payment=2)
        result = life.consumers(rows, known)
        self.assertEqual((result["calls"], result["counts"]["read_difference"]), (2, 5))
        for changed in (dict(needed=[9, 8]), dict(uses=calls*2), dict(sources=["payment"]),
                        dict(outcomes=[3, 1, 2]), dict(definition="other")):
            with self.assertRaises(ValueError):
                life.consumers([rows[0], dict(rows[1], capability=dict(paid, **changed))], known)
        with self.assertRaises(ValueError):
            life.consumers(rows + [dict(rows[1], step=3)], known)
        with self.assertRaises(ValueError):
            life.consumers(rows[1:], known)

    def test_both_sources_must_precede_issuance(self):
        known = dict(first=1, second=2, issue=3, next=4)
        program = dict(id="p", conflict=["first", "second"], values=[4, 9], answers=[17, 53],
                       added=[2], phase=0, members=[[0, 0]])
        use = payment([[0, 0]], 0)
        witness = dict(program=program, use=use, old=[[4], [4]], issued="issue")

        def paid(example, step=4):
            reads = dict(changes=[program], examples=[example])
            return life.program_uses([dict(event="next", step=step, generated_reads=reads)], known)
        self.assertIn("immediate_refuted", paid(witness, 3)["examples"])
        self.assertIn("later_refuted", paid(witness)["examples"])
        for broken in (dict(issued="second"), dict(old=[[4], [8]]), dict(program=dict(program, values=[4, 4])),
                       dict(use=dict(use, members=[[1, 0]])), dict(use=dict(use, status="unknown"))):
            with self.assertRaises(ValueError):
                paid(dict(witness, **broken))

    def test_declined_or_passive_cannot_take_credit_for_a_change(self):
        route = dict(event="e", before="prior", selected=[4, -1, -1], without=[2, -1, -1], opened="prior",
                     kind="continue", handoff="executed", companion=False, changed=True, served=True,
                     offered=[4, -1, -1], checks=1, matched=1, unread=0, withdrawn=None, outside=1, damage=0)
        row = dict(step=2, before="prior", event="e", action=route["selected"], segment=1, prefix="chain",
                   progress=[0, 1], decision="seal")

        def changed(**edit):
            return life.changes([dict(row, generated_route=dict(route, **edit))], dict(prior=1, e=2))
        self.assertIsNone(changed()["decisions"][0]["independent_counterfactual"])
        for broken in (dict(companion=True), dict(opened="e"), dict(without=route["selected"]),
                       dict(served=False), dict(opened="missing", changed=False)):
            with self.assertRaises(ValueError):
                changed(**broken)

    def test_bind_only_the_selected_attempt(self):
        with TemporaryDirectory() as root:
            captures = Path(root)/"captures"
            initial = captures/"g/g/public"
            receipts = Path(root)/"checks/g/receipts"
            receipts.mkdir(parents=True)
            initial.mkdir(parents=True)
            retry = captures/"g/g/transport-retry/public"
            status = receipts.parent/"status.json"

            def resolve(preview=False):
                return selected_capture(captures, receipts, "g", preview=preview)
            self.assertEqual(resolve(True), initial)
            retry.mkdir(parents=True)
            with self.assertRaises(ValueError):
                resolve(True)
            attempts = [dict(attempt="initial", selected=False), dict(attempt="transport-retry", selected=True)]
            record = dict(game="g", status="audited", public=str(retry),
                          original=dict(selected="transport-retry", attempts=attempts))
            status.write_text(json.dumps(record))
            self.assertEqual(resolve(), retry)
            status.write_text(json.dumps(dict(record, public=str(initial))))
            with self.assertRaises(ValueError):
                resolve()
            attempts[0]["selected"] = True
            status.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                resolve()
            with self.assertRaises(ValueError):
                selected_capture(captures, receipts, "../g", preview=True)
