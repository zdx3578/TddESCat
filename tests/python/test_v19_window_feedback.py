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

    def test_retried_slice_carries_the_entire_receipt_chain(self):
        from scripts.v14_public_diagnosis_audit import (
            check_window_comparison, checked_construction_attempts as verify, digest,
        )
        from scripts.v21_operator_monitor import request_comparisons

        # A later scope return reopens the wait twice. Neither interrupted
        # attempt is a discovery row and neither may be erased at settlement.
        first = dict(id="old", owner="construction", window="w1", question="q", catalog="c",
                     scope=["game", 0, [2, 3]], source=dict(kind="repeated_unexplained_read", events=["a", "b"]))
        request, refs = first, ["a", "b"]
        answer = None
        for i in (2, 3):
            fail, new = f"e{i}", f"u{i}"
            stopped = dict(id=request["id"], window=request["window"], owner="construction",
                           event=fail, status="public_scope_changed", proof=f"p{i}")
            refs = sorted([*refs, fail, new])
            attempt = digest(["construction-attempt", "old", refs])
            continuation = dict(parent=request["id"], root="old", event=fail, proof=stopped["proof"],
                                support=refs, reason="scope_returned", trigger=[new], proposal=None,
                                status=stopped["status"])
            retry = dict(first, id=attempt, window=f"w{i}", continuation=continuation)
            wake = dict(event=new, check="read", public_observation=dict(
                after=dict(state="NOT_FINISHED", levels_completed=0), phases=[dict(shape=[2, 3])]))
            body = dict(id=retry["window"], game="game", phase="settled", proposals=[], interventions=[
                dict(event=fail), wake], pending_requests=[retry], construction_superseded=[])
            key = request["id"]
            self.assertEqual(verify(body, {key: request}, {key: stopped}, {key}, {}, {key: {}}),
                             ({}, {attempt: {}}))
            request = retry
            event = f"e{i+1}"
            reply = dict(id=attempt, window=request["window"], catalog="c", question="q",
                         status="construction_slice_reordered", original="base", selected="q",
                         candidates=["base", "q"], constructed_in_intervention=0)
            action = dict(event=event, before=new)
            comparison = request_comparisons(
                dict(window_construction_request=request),
                dict(window_construction_feedback=reply, event_ref=event), action)["construction"]
            answer = dict(reply, comparison=comparison)
            self.assertFalse(comparison["before_outside"])
            self.assertEqual(comparison["sources"], refs)
            check_window_comparison(request, action, answer)

        for change in (dict(sources=["a", "b"]), dict(sources=refs[1:]),
                       dict(sources=refs + ["extra"]), dict(sources=list(reversed(refs))),
                       dict(before="unrelated", before_outside=True), dict(event="u3"), dict(id="elsewhere"),
                       dict(window="w1"), dict(status="ordinary_slice_already_due")):
            with self.assertRaises(ValueError):
                check_window_comparison(request, action, dict(answer, comparison=dict(comparison, **change)))
        for patch in (dict(support=refs[:-1]), dict(root="foreign"), dict(trigger=["e3"]), dict(trigger=["x"])):
            with self.assertRaises(ValueError):
                check_window_comparison(dict(request, continuation=dict(continuation, **patch)), action, answer)
        with self.assertRaises(ValueError):
            check_window_comparison(request, dict(action, event="e2"),
                                    dict(answer, comparison=dict(comparison, event="e2")))

    def test_finished_slice_still_requires_a_fresh_source_of_the_same_kind(self):
        import json
        from unittest.mock import patch
        from scripts.v14_public_diagnosis_audit import checked_construction_attempts, digest
        from scripts.v22_window_effects import routes

        def verify(*args):
            return checked_construction_attempts(*args, verify_sources=True)

        def proposal(source, window):
            scope = ["g", 0, [3, 4]]
            return dict(id=digest(["q", "c", scope, source]), question="q", catalog="c",
                        scope=scope, source=source, owner="construction", window=window)

        def window(i, active, due, proposed):
            return dict(id=f"w{i}", start_step=i, end_step=i, phase="settled", revision=False,
                        previous_record=f"w{i-1}" if i > 1 else None, proposals=proposed, pending_requests=active,
                        previous_consumptions=due, construction_superseded=[],
                        interventions=[dict(event=f"e{i}", sequence=i, check=f"check-{i}")])

        revision = dict(scope="s", question="q", purpose="prediction", reader="effect",
                        since=1, cause="counterexample", wake="new_before_attribute")
        source = dict(version=3, kind="scoped_use_revision", revision=revision, id="s", events=["e1"])
        first = proposal(source, "w1")
        root = first["id"]
        start = window(1, [first], [], [first])
        self.assertEqual(verify(start, {}, {}, set(), {}, {}), ({}, {}))
        with self.assertRaises(ValueError):
            checked_construction_attempts(start, {}, {}, set(), {}, {})
        for change in (dict(version=2), dict(version=True), dict(revision=None),
                       dict(revision=dict(revision, question="other")), dict(revision=dict(revision, scope="x"))):
            broken = proposal(dict(source, **change), "w1")
            with self.assertRaises(ValueError):
                verify(window(1, [broken], [], [broken]), {}, {}, set(), {}, {})
        basis = {"e1": [["final", 1, 2, 3]]}
        seen = dict(id=root, window="w1", owner="construction", proof="p", event="e2",
                    status="construction_slice_reordered")
        second = window(2, [], [seen], [])
        waiting, inherited = verify(second, {root: first}, {root: seen}, {root}, {}, {root: basis})
        self.assertEqual(inherited, {})
        self.assertEqual(list(waiting.values())[0]["status"], seen["status"])
        self.assertEqual(verify(window(3, [], [], []), {}, {}, {root}, waiting, {}), (waiting, {}))
        # A new clock tick or repeating the same publication cannot wake it.
        repeated = proposal(source, "w3")
        self.assertEqual(verify(window(3, [], [], [repeated]), {}, {}, {root}, waiting, {}), (waiting, {}))
        fresh = proposal(dict(source, events=["e1", "e3"]), "w3")
        support = ["e1", "e2", "e3"]
        retry_id = digest(["construction-attempt", root, support])
        continuation = dict(parent=root, root=root, status=seen["status"], proof="p", event="e2",
                            reason="new_source", trigger=["e3"], proposal=fresh["id"], support=support)
        retry = dict(fresh, id=retry_id, continuation=continuation)
        third = window(3, [retry], [], [fresh])
        self.assertEqual(verify(third, {}, {}, {root}, waiting, {}), ({}, {retry_id: basis}))
        for change in (dict(source=source), dict(source=dict(fresh["source"], revision=revision | {"since": 3})),
                       dict(continuation=dict(continuation, status="no_construction_work"))):
            with self.assertRaises(ValueError):
                verify(dict(third, pending_requests=[dict(retry, **change)]), {}, {}, {root}, waiting, {})
        old = copy.deepcopy(first)
        old["source"].pop("version")
        with self.assertRaises(ValueError):
            verify(second, {root: old}, {root: seen}, {root}, {}, {root: basis})
        amended = proposal(dict(source, events=["e3"], revision=dict(revision, since=3)), "w3")
        replacement = window(3, [amended], [], [amended])
        with self.assertRaises(ValueError):
            verify(replacement, {}, {}, {root}, waiting, {})
        replacement["construction_superseded"] = [dict(prior=root, replacement=amended["id"])]
        self.assertEqual(verify(replacement, {}, {}, {root}, waiting, {}), ({}, {}))

        follow = dict(seen, id=retry_id, window="w3", event="e4", proof="p4", status="ordinary_slice_already_due")
        docs = {r["id"]: r for r in [start, second, third, window(4, [], [follow], [])]}
        windows = [dict(record=key, start=i, end=i) for i, key in enumerate(docs, 1)]
        with patch("scripts.v22_window_effects.public_blob", side_effect=lambda p, r: json.dumps(docs[r])), \
                patch("scripts.v22_window_effects.confirmed", side_effect=lambda *args: dict(effect="unchanged")):
            checked = routes(None, windows)
            self.assertEqual(checked["counts"]["reopened_after_slice"], 1)
            self.assertEqual(checked["counts"]["retried_slices"], 1)
            self.assertNotIn("blocked_attempts", checked["counts"])
            self.assertEqual(checked["changes"][-1]["demand"]["source"], fresh["source"])
            for patch in (dict(reason="scope_returned"), dict(trigger=["e1"]), dict(trigger=["e2"]),
                          dict(trigger=["e4"]), dict(proposal="unknown"), dict(status="public_scope_changed")):
                docs["w3"]["pending_requests"] = [dict(retry, continuation=continuation | patch)]
                with self.assertRaises(ValueError):
                    routes(None, windows)

    def test_retry_does_not_drop_repeated_links_or_residual_class(self):
        from scripts.v14_public_diagnosis_audit import checked_construction_attempts, digest

        for source in (dict(kind="repeated_unexplained_read", links=["link-a", "link-b"]),
                       dict(kind="retained_input_conflict", id="origin", status="blocked_read", language="expr")):
            source.update(version=3, events=["a", "b"])
            root = digest(["q", "c", ["g", 0, [2, 3]], source])
            old = dict(question="q", id=root, scope=["g", 0, [2, 3]], window="w1", owner="construction",
                       catalog="c", source=source)
            denied = dict(id=root, window="w1", event="e2", owner="construction", proof="p",
                          status="public_scope_changed")
            support = ["a", "b", "e2", "e3"]
            key = digest(["construction-attempt", root, support])
            retry = dict(old, id=key, window="w3", continuation=dict(root=root, parent=root, proof="p", event="e2",
                         status=denied["status"], reason="scope_returned", trigger=["e3"], proposal=None, support=support))
            read = dict(event="e3", check="ok", public_observation=dict(
                after=dict(state="NOT_FINISHED", levels_completed=0), phases=[dict(shape=[2, 3])]))
            body = dict(id="w3", game="g", phase="settled", proposals=[], pending_requests=[retry],
                        construction_superseded=[], interventions=[read])

            def recover(payload):
                return checked_construction_attempts(payload, {root: old}, {root: denied},
                                                     {root}, {}, {root: {}}, verify_sources=True)

            self.assertEqual(recover(body), ({}, {key: {}}))
            wrong = dict(source)
            if "links" in source:
                wrong["links"] = list(reversed(source["links"]))
            else:
                wrong["status"] = "needs_before_attribute"
            with self.assertRaises(ValueError):
                recover(dict(body, pending_requests=[dict(retry, source=wrong)]))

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
