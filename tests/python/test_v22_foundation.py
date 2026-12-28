"""Independent checks of first error, downstream repair and censored opportunities."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import unittest

import numpy as np

from scripts.v22_foundation import FoundationWindows, contact_effects, observe_foundation
from scripts.v22_foundation_review import verify_foundation
from scripts.v22_health import forecast_metrics, observe
from scripts.v22_health_catalog import live_rates
from scripts.v22_live_health import feedback
from scripts.v22_step_readings import layers, order_result


def ticket(local, generated, members, registered, final, windows=(), claims=()):
    def point(value):
        return [[0, 0, 0, value]] if value else []
    def wires(value):
        return [[0, *p] for p in point(value)]
    generation = dict(ordered=dict(status="direct" if windows else "unknown_net", windows=windows),
                      proposed=wires(generated) if local != generated else [],
                      removed=wires(local) if local != generated else [],
                      operational=dict(version=2, extra=point(members) if members != generated else [],
                                       without=dict(forecast=dict(edits=wires(generated), predicted=int(bool(generated)),
                                                                  expects_empty=False, reads=[]),
                                                    ordered={}, transport=None,
                                                    registration=None, information=None, holding=None)
                                       if members != generated else None))
    return dict(generation=generation, reads=[], forecast=dict(edits=wires(final)),
                transport=dict(extra=point(final) if final != registered else []),
                registration=dict(changes=[[0, 0, members, registered]] if members != registered else []),
                operational=dict(claims=list(claims)) if claims else None)


def measure(proposal, steps, *, start=None, domain=None):
    frames = [np.array([row] if start is None else row, dtype=np.uint8) for row in steps]
    if start is None:
        start = np.zeros_like(frames[-1])
    actual, phases, restored = observe(start, frames)
    images, pairs = layers(proposal, start)
    counts, signals, _ = forecast_metrics(images, actual, final="final", pairs=pairs)
    counts.update(restored=restored, phase_edits=sum(map(len, phases)))
    order_result(proposal["generation"], phases, counts, signals, {})
    detail = observe_foundation(proposal, start, frames[-1], phases, actual, images,
                                (proposal["operational"] or {}).get("claims", ()), counts, signals)
    if domain is not None:
        outcome = contact_effects(domain, proposal["forecast"]["command"], start, frames[-1], counts, signals)
        if outcome is not None:
            detail["contact"] = outcome
    prior = dict(frame=[start.tolist()])
    data = dict(frame=[frame.tolist() for frame in frames])
    def verify(score=counts, row=detail):
        verify_foundation(prior, data, proposal, score, row, domain=domain)
    verify()
    return counts, signals, detail, verify


class FoundationTests(unittest.TestCase):
    def test_contact_settlement_survives_full_foundation_review(self):
        cases = json.loads((Path(__file__).parents[1]/"fixtures/v22_reader_contact.json").read_bytes())
        for data, expected in zip(cases, ("change", "hold", "unknown", "split"), strict=True):
            before = np.asarray(data["frame"])
            domain = data["report"]
            for changed, issued in product((True, False), repeat=2):
                with self.subTest(answer=expected, changed=changed, issued=issued):
                    after = before.copy()
                    if changed:
                        after[2, 3] = 0
                    proposal = ticket(0, 0, 0, 0, 0)
                    proposal["forecast"]["command"] = [6, 4, 2] if issued else [6, 0, 0]
                    counts, _, detail, check = measure(proposal, [after], start=before, domain=domain)
                    tested = issued and expected in ("change", "hold")
                    self.assertEqual(counts["contact_tested"], int(tested))
                    self.assertEqual(counts["contact_correct"], int(tested and (changed == (expected == "change"))))
                    for name in ("queries", "answers", "tested", "correct", "hold", "hold_correct"):
                        wrong = counts.copy()
                        wrong["contact_"+name] += 1
                        with self.assertRaisesRegex(ValueError, "independent foundation count contact_"):
                            check(score=wrong)
                    with self.assertRaisesRegex(ValueError, "foundation count contact_queries"):
                        check(score=dict(counts, contact_queries=True))
                    corrupt = deepcopy(detail)
                    corrupt["contact"]["first"] = None if corrupt["contact"]["first"] else {"slot": 1}
                    with self.assertRaisesRegex(ValueError, "contact outcome"):
                        check(row=corrupt)
                    if not tested:
                        corrupt = deepcopy(detail)
                        corrupt["contact"]["pending"] = {}
                        with self.assertRaisesRegex(ValueError, "contact outcome"):
                            check(row=corrupt)

    def test_contact_aliases_share_one_outcome_and_never_hide_omitted_slots(self):
        data = json.loads((Path(__file__).parents[1]/"fixtures/v22_reader_contact.json").read_bytes())[0]
        before = np.asarray(data["frame"])
        domain = data["report"]
        joint = domain["joint"]
        joint["order"].append(-1)
        joint["rejected"].append(dict(domain["offers"][0], group=98))
        joint["contacts"].append(dict(joint["contacts"][0], slot=2))
        domain["counts"]["contact_uses"] = 2
        proposal = ticket(0, 0, 0, 0, 0)
        proposal["forecast"]["command"] = [6, 4, 2]
        counts, _, detail, check = measure(proposal, [before], start=before, domain=domain)
        self.assertEqual((counts["contact_answers"], counts["contact_tested"], counts["contact_correct"]), (2, 1, 0))
        self.assertEqual(detail["contact"]["first"]["slot"], 1)
        joint["contacts"].reverse()
        with self.assertRaisesRegex(ValueError, "contact scope"):
            check()
        joint["contacts"].pop()
        domain["counts"]["contact_uses"] = 1
        with self.assertRaisesRegex(ValueError, "missing contact query"):
            check()

    def test_all_valid_scalar_stages_and_return_to_error(self):
        tested = 0
        for a, b, c, d, e, actual in product(range(3), repeat=6):
            if b and b != c or d and d != e:
                continue
            counts, signals, report, _ = measure(ticket(a, b, c, d, e), [[actual]])
            errors = [x != actual for x in (a, b, c, d, e)]
            labels = ["local", "generated", "members", "registered", "final"]
            i = len(errors)
            while i and errors[i-1]:
                i -= 1
            self.assertEqual(report["endpoint"]["surviving"], {labels[i]: 1} if errors[-1] else {})
            self.assertEqual(counts["local_fixed"], bool(errors[0] and not all(errors)))
            self.assertEqual(counts["final_defects"], int(errors[-1]))
            self.assertEqual(counts["clean_compositions"], bool(actual and not any(errors)))
            self.assertNotIn("process_and_screen", signals)
            tested += 1
        self.assertEqual(tested, 225)

    def test_tied_members_are_not_extra_independent_confirmations(self):
        a = dict(kind="operational", supplier="a", targets=[[0, 0, 0, 1], [1, 0, 0, 0]])
        b = dict(a, supplier="b", targets=a["targets"][::-1])
        c = dict(kind="adjacent", supplier="c", targets=[[2, 0, 0, 1]])
        proposal = ticket(0, 0, 1, 1, 1, [[[0, 0, 0, 1]]], [a, b, c])
        counts, signals, report, check = measure(proposal, [[1, 2, 1]])
        self.assertEqual((counts["bound_sets"], counts["bound_change"], counts["bound_hold"]), (1, 1, 1))
        self.assertEqual((counts["bound_change_right"], counts["bound_hold_right"]), (1, 0))
        self.assertFalse(signals["object_mixed"])
        self.assertEqual(report["objects"]["first"]["suppliers"], ["a", "b"])
        self.assertEqual(report["objects"]["first"]["x"], 1)
        altered = deepcopy(report)
        altered["objects"]["first"]["x"] = 0
        with self.assertRaisesRegex(ValueError, "group"):
            check(row=altered)
        for name in ("bound_composed", "bound_mixed_right", "phase_right", "new_final_defects", "return_truth"):
            wrong = counts.copy()
            wrong[name] += 1
            with self.assertRaises(ValueError):
                check(score=wrong)

    def test_local_group_can_be_right_while_the_forecast_drops_it(self):
        claim = dict(kind="operational", supplier="a", targets=[[0, 0, 0, 1], [1, 0, 0, 0]])
        counts, signals, detail, _ = measure(ticket(1, 1, 1, 0, 0, [[[0, 0, 0, 1]]], [claim]), [[1, 0]])
        self.assertEqual((counts["bound_intact"], counts["bound_composed"], counts["bound_order_right"]), (1, 0, 0))
        self.assertEqual(detail["endpoint"]["surviving"], {"registered": 1})
        self.assertFalse(signals["object_and_process"])
        self.assertEqual(detail["objects"]["status"], "failed")

    def test_return_is_observed_even_when_endpoint_is_identical(self):
        steps = [[1, 0], [0, 0]]
        good = [[[0, 0, 0, 1]], [[0, 0, 1, 0]]]
        wrong = [[[0, 0, 0, 2]], [[0, 0, 2, 0]]]
        for ordered, status, matches in ((good, "passed", 1), (wrong, "failed", 0), (good+[[]], "failed", 0),
                                         ([], "unknown", None)):
            counts, _, row, _ = measure(ticket(0, 0, 0, 0, 0, ordered), steps)
            rates = live_rates(counts)
            self.assertEqual(rates["return_recall"]["rate"], matches)
            self.assertEqual(rates["phase_change_coverage"]["rate"], int(matches is not None))
            self.assertEqual(rates["phase_all_recall"]["rate"], int(ordered in (good, good+[[]])))
            self.assertEqual(rates["participation_coverage"]["rate"], int(matches is not None))
            self.assertEqual(rates["return_coverage"]["rate"], int(matches is not None))
            self.assertEqual(rates["process_and_screen"]["rate"], matches)
            self.assertEqual(row["order"]["status"], status)
            self.assertIsNone(rates["object_joint"]["rate"])
            self.assertEqual(counts["final_empty_exact"], 1)
        self.assertNotIn("first_phase", row["order"])

    def test_no_opportunity_cannot_repair_a_failure(self):
        monitor = FoundationWindows(5)
        for step in range(1, 31):
            active = step % 2
            action = 6 if active else 1
            group = (step-1)//10
            # Three exact, non-overlapping windows with unequal populations.
            expected = monitor.update(step, action, dict(bound_change=group+1, bound_change_right=1))
            if step in (19, 20, 29, 30):
                key = f"ACTION{action}/object_change"
                trend = "worse" if step <= 20 else "worsening_twice"
                self.assertEqual(expected[key]["trend"], trend)
                alerts = feedback(dict(step=step, signals={}, details=dict(foundation_alerts=expected)))
                self.assertEqual((alerts[0]["trend"], alerts[0]["origin"]), (trend, 11 if active else 12))
            else:
                self.assertEqual(expected, {})
        self.assertEqual(monitor.update(31, 6, {}), {})
        self.assertEqual(monitor.snapshot()["first_failure"]["ACTION6/object_change"], 11)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            monitor.update(31, 6, {})
        monitor.clear()
        self.assertFalse(monitor.snapshot()["first_failure"])
        self.assertFalse(monitor.update(32, 6, dict(bound_change=1, bound_change_right=0)))
        self.assertEqual(monitor.snapshot()["tails"]["ACTION6/object_change"]["hits"], 0)

    def test_corruption_in_early_stage_is_detected_after_complete_repair(self):
        counts, _, report, verify = measure(ticket(2, 1, 1, 1, 1), [[1]])
        self.assertEqual(report["endpoint"]["stages"]["local"]["first"]["kind"], "wrong_value")
        self.assertEqual(counts["local_fixed"], 1)
        self.assertEqual(counts["corrected_frame"], 1)
        self.assertEqual(counts["final_defects"], 0)
        report["endpoint"]["stages"]["local"]["first"]["forecast"] = 1
        with self.assertRaisesRegex(ValueError, "origin"):
            verify()
