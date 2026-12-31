from copy import deepcopy
from io import StringIO
import json
from types import SimpleNamespace
import unittest

from tests.bench.v14_computation_process import digest
from tests.bench.v22_inverse_public import check_prior_inputs, evaluate
from tests.bench.v22_inverse_reads import Picture
from tests.bench.v22_terminal_capture import issue


CMD = [1, -1, -1]
FRAMES = [[[1, 0, 0, 0]], [[0, 1, 0, 0]], [[0, 0, 1, 0]]]


def sample(last=0):
    call = dict(method="method", id="reader", purpose="terminal", generation=2, members=[2], inputs=[0], expected=1)
    reader = dict(call, ports=[])
    plan = dict(sequence=4, command=CMD, before="p3", calls=[call])
    plan["seal"] = digest(plan)
    review = SimpleNamespace(previous=dict(command=CMD), active=dict(reader=reader))
    order = issue(review, dict(generated_methods=plan), 4, "p3", CMD)
    order.update(dispatch="dispatch")
    rows = [dict(op="game", game="g"), dict(op="start", sequence=1, frame=FRAMES[0], event="p1")]
    common = dict(op="issue", command=CMD, calls=[], readers={}, previous=None, seal=None, dispatch="dispatch")
    for step in (2, 3, 4):
        event = "p"+str(step)
        final = step == 4
        use = dict(call, status="refuted" if last != 1 else "supported", actual=last)
        rows.append(order if final else dict(common, sequence=step, before="p"+str(step-1)))
        rows.append(dict(op="close", event=event, group=event, payment="paid", continuous=True, boundary="continuous",
                         click=None, seal=order["seal"] if final else None, uses=[use] if final else [],
                         counts=dict(role_terminal=int(final), improved=int(final and last == 1),
                                     regressed=int(final and last == 0)),
                         frame=[[0, last, 1, 0]] if final else FRAMES[step-1]))
    rows.append(dict(op="footer", coverage=dict(g=dict(paid=3, pending=None)), formal_acceptance=False, control=False))
    return rows


def audit(rows, seen=(), checked=None):
    capture = StringIO()
    result = evaluate(rows, dict(games=["g"], budget=3, partial=False), set(seen), StringIO(), capture, checked)
    return result, list(map(json.loads, capture.getvalue().splitlines()))


class TerminalAudit(unittest.TestCase):
    def test_same_cardinality_does_not_preserve_absence_from_history(self):
        basis = dict(identities=[("p1", 1, -1, -1), ("p2", 6, 2, 3)], distinct=[1, 2],
                     captures=({"g": "a"}, {"g": "b"}))
        original = json.loads(json.dumps(basis))
        check_prior_inputs(original, basis)
        changed = deepcopy(original)
        changed["identities"][1][-1] = 4
        for row in (changed, dict(original, captures=original["captures"][::-1]),
                    dict(original, distinct=[2, 2])):
            with self.assertRaisesRegex(ValueError, "historical inputs"):
                check_prior_inputs(row, basis)

    def test_fixed_before_result_and_both_directions_of_damage(self):
        gain, hot = audit(sample(0))
        loss, cold = audit(sample(1))
        third, other = audit(sample(2))
        self.assertEqual(hot[-1]["packet"], cold[-1]["packet"])
        self.assertEqual(hot[-1]["packet"], other[-1]["packet"])
        self.assertEqual(gain["totals"]["rechecked_gain"], 1)
        self.assertEqual(loss["totals"]["rechecked_loss"], 1)
        self.assertEqual(third["totals"]["rechecked_both_wrong"], 1)
        self.assertFalse(gain["without_largest"]["compared"])
        self.assertFalse(hot[-1]["packet"]["authority"])

    def test_conflicting_ancestry_and_prior_input_are_not_fresh(self):
        data = sample()
        data[5]["group"] = "p2"
        before = (Picture(FRAMES[2]).seal, *CMD)
        result, rows = audit(data, [before])
        self.assertFalse(rows[-1]["separate"])
        self.assertFalse(rows[-1]["first"])
        self.assertEqual(result["cohorts"]["new_input"]["compared"], 0)
        self.assertEqual(result["cohorts"]["distinct_roots"]["compared"], 0)
        self.assertEqual(result["cohorts"]["first_root"]["compared"], 1)

    def test_boundary_and_unresolved(self):
        data = sample()
        data[5].update(boundary="terminal", continuous=False)
        result, rows = audit(data)
        self.assertEqual(rows[-1]["packet"]["records"], [])
        self.assertEqual(result["totals"]["rechecked_changed"], 0)
        close = data[-2]
        close.update(boundary="terminal", continuous=False)
        close["uses"][0].update(status="unknown", actual=None)
        close["counts"].update(role_terminal=0, regressed=0)
        result, _ = audit(data)
        self.assertEqual(result["totals"]["unresolved"], 1)
        self.assertEqual(result["totals"]["compared"], 0)

    def test_reject_wrong_inputs_skips_and_duplicate_group_payments(self):
        rows = sample()
        with self.assertRaises(ValueError):
            audit(rows[:-1])
        for slot, changes in ((-1, dict(coverage=dict(g=dict(paid=2)))), (-2, dict(event="p2")),
                              (-2, dict(uses=[])), (-3, dict(before="p2")), (-3, dict(command=[7, -1, -1])),
                              (-2, dict(seal="other")), (-2, dict(click=dict(point=[1, 1]))),
                              (-2, dict(continuous=False)), (-2, dict(counts=dict(role_terminal=0)))):
            alt = deepcopy(rows)
            alt[slot].update(changes)
            with self.assertRaises(ValueError):
                audit(alt)
        with self.assertRaises(ValueError):
            issue(SimpleNamespace(active={}), dict(generated_methods=dict(sequence=1, command=CMD, before="p",
                  seal="detached")), 1, "p", CMD)
