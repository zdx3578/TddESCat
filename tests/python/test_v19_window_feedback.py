import copy
import unittest

from scripts.v14_public_diagnosis_audit import checked_window_consumer
from scripts.v19_recursive_review import window_request_report


class FeedbackTest(unittest.TestCase):
    def test_frozen_construction_needs_its_own_answer(self):
        offer = dict(owner="construction", id="r", window="w", question="q", catalog="c")
        answer = dict(id="r", window="w", question="q", catalog="c", constructed_in_intervention=2,
                      status="construction_slice_reordered", original="p", selected="q", candidates=["p", "q"])
        audit = dict(window_construction_request=offer)
        action = dict(audit=audit, event="e", step=6)
        requests = {"r": offer}
        self.assertIsNone(checked_window_consumer(action, requests))
        for bad in (None, dict(answer, status="not_bound"), dict(answer, status="stale_construction_scope"),
                    dict(answer, status="no_construction_work"), dict(answer, candidates=[]),
                    dict(answer, constructed_in_intervention=True), dict(answer, question="other")):
            audit["window_construction_feedback"] = bad
            with self.assertRaises(ValueError):
                checked_window_consumer(action, requests, require_feedback=True)
        audit["window_construction_feedback"] = answer
        self.assertEqual(checked_window_consumer(action, requests, require_feedback=True)["selected"], "q")

    def test_distinguish_moves_reads_and_normal_selection(self):
        def window(step, identity, moves, pending, promoted, settled):
            schedule = dict(pending=pending, promoted=promoted, settled=settled, moves=moves)
            return dict(start=step, end=step+4, runtime_diagnosis=dict(
                id=identity, revisions=[dict(record="record"+identity, scheduling=schedule)]))

        self.assertIsNone(window_request_report([{}]))
        one, two, three = [dict(id=k, owner="construction", window="w") for k in "abc"]
        first = window(1, "w", 4, [one, two, three], list("abc"), [])
        a = dict(one, status="construction_slice_reordered", event="e6")
        b = dict(two, status="ordinary_slice_already_due", event="e7")
        c = dict(three, status="stale_construction_scope", event="e8")
        second = window(6, "v", 0, [], [], [a, b, c])
        pending = window_request_report([first])
        self.assertEqual(pending["reported_back"], 0)
        both = window_request_report([first, second])
        self.assertEqual([both[k] for k in ("unique_promoted", "reported_back", "selected_slices", "changed_slices")],
                         [3, 3, 2, 1])
        self.assertIsNone(both["promotion_completion"])
        complete = copy.deepcopy(second)
        observations = [dict(item, candidates=["q"], selected="q") for item in (a, b)]
        complete["runtime_diagnosis"]["consumers"] = observations
        verified = window_request_report([first, complete])
        self.assertEqual(verified["promotion_completion"], 1)
        self.assertEqual(verified["due_with_opportunity"], 2)
        self.assertEqual(verified["awaiting_matched_comparison"], 1)
        self.assertIsNone(verified["improvement_rate"])
        complete["runtime_diagnosis"]["revisions"][0]["scheduling"]["settled"] = [a]
        self.assertEqual(window_request_report([first, complete])["promotion_completion"], 0.5)
        observations.append(observations[0])
        with self.assertRaises(ValueError):
            window_request_report([first, complete])
        for broken in (dict(a, window="other"), dict(a, owner="history"), dict(a, event=None)):
            other = copy.deepcopy(second)
            other["runtime_diagnosis"]["revisions"][0]["scheduling"]["settled"][0] = broken
            with self.assertRaises(ValueError):
                window_request_report([first, other])
        with self.assertRaises(ValueError):
            window_request_report([first, second, second])
