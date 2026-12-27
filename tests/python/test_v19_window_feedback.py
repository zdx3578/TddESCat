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
            return dict(id=f"w{i}", start_step=i, end_step=i, source_sequence=i, phase="settled", revision=False,
                        previous_record=f"w{i-1}" if i > 1 else None, proposals=proposed, pending_requests=active,
                        previous_consumptions=due, construction_superseded=[],
                        interventions=[dict(event=f"e{i}", sequence=i, check=f"check-{i}")])

        revision = dict(scope="s", question="q", purpose="prediction", reader="effect",
                        since=1, cause="counterexample", wake="new_before_attribute")
        source = dict(version=3, segment=0, kind="scoped_use_revision", revision=revision, id="s", events=["e1"])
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
        with self.assertRaises(ValueError):
            verify(window(3, [], [], [repeated]), {}, {}, {root}, waiting, {})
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
            for change in (dict(reason="scope_returned"), dict(trigger=["e1"]), dict(trigger=["e2"]),
                           dict(trigger=["e4"]), dict(proposal="unknown"), dict(status="public_scope_changed")):
                docs["w3"]["pending_requests"] = [dict(retry, continuation=continuation | change)]
                with self.assertRaises(ValueError):
                    routes(None, windows)

    def test_retry_does_not_drop_repeated_links_or_residual_class(self):
        from scripts.v14_public_diagnosis_audit import checked_construction_attempts, digest

        for source in (dict(kind="repeated_unexplained_read", links=["link-a", "link-b"]),
                       dict(kind="retained_input_conflict", id="origin", status="blocked_read", language="expr")):
            source.update(version=3, segment=0, events=["a", "b"])
            root = digest(["q", "c", ["g", 0, [2, 3]], source])
            old = dict(question="q", id=root, scope=["g", 0, [2, 3]], window="w1", owner="construction",
                       catalog="c", source=source)
            denied = dict(id=root, window="w1", event="e2", owner="construction", proof="p",
                          status="public_scope_changed")
            support = ["a", "b", "e2", "e3"]
            key = digest(["construction-attempt", root, support])
            retry = dict(old, id=key, window="w3", continuation=dict(root=root, parent=root, proof="p", event="e2",
                         status=denied["status"], reason="scope_returned", trigger=["e3"], proposal=None, support=support))
            read = dict(event="e3", sequence=3, check="ok", public_observation=dict(
                after=dict(state="NOT_FINISHED", levels_completed=0), phases=[dict(shape=[2, 3])]))
            body = dict(id="w3", game="g", phase="settled", start_step=3, end_step=3, source_sequence=3,
                        proposals=[], pending_requests=[retry],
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

    def test_reset_expires_old_queue_and_retry_but_not_public_knowledge(self):
        from scripts.v14_public_diagnosis_audit import (
            checked_construction_attempts, checked_request_routing, digest,
        )

        # Ordinary steps two and three are separated by a reset at sequence
        # three. The surviving task catalog and image size are identical.
        first = dict(window="final", phase=1, old=1, new=2)
        last = dict(window="final", phase=1, old=2, new=3)
        rows = [dict(event=key, sequence=i, check="ok", residuals=[change])
                for i, key, change in [(2, "e2", first), (4, "e4", last)]]
        previous = dict(version=3, kind="scoped_use_revision", segment=0, id="s", events=["e1"],
                        revision=dict(scope="s", question="q", purpose="prediction", reader="effect",
                                      cause="missing_independent_read", wake="new_confirmation_group", since=1))

        def offer(source, window):
            return dict(id=digest(["q", "c", ["g", 1, [2, 3]], source]), owner="construction", source=source,
                        question="q", catalog="c", scope=["g", 1, [2, 3]], window=window)

        old = offer(previous, "w1")
        key = old["id"]
        fresh = offer(dict(previous, segment=1, events=["e1", "e2", "e4"]), "w3")
        current = fresh["id"]
        retirement = dict(prior=key, replacement=None, segment=1)
        body = dict(id="w3", phase="settled", start_step=2, end_step=3, source_sequence=4,
                    proposals=[fresh], interventions=rows, pending_requests=[fresh],
                    construction_superseded=[retirement])
        stopped = dict(id=key, window="w1", owner="construction", status="public_scope_changed", proof="p", event="e2")
        prior = {key: {"e1": [["final", 1, 1, 2]]}}

        def verify(data, due):
            return checked_construction_attempts(
                data, {key: old}, due, set(due), {}, prior, verify_sources=True)

        for due in ({}, {key: stopped}):
            self.assertEqual(verify(body, due), ({}, {}))
            for change in (dict(construction_superseded=[]), dict(pending_requests=[old, fresh]),
                           dict(proposals=[offer(previous, "w3")]),
                           dict(proposals=[offer(dict(previous, segment=1, events=["e2"]), "w3")]),
                           dict(construction_superseded=[dict(retirement, segment=0)])):
                with self.assertRaises(ValueError):
                    verify(dict(body, **change), due)

        # Ranking retains historical facts as evidence, but the e2 residual
        # and its group cannot improve an e4 request across the reset.
        ranking = dict(id=current, origin="w3", events=["e4"], groups=["g4"], missing=[], domains=1)
        routed = dict(body, discovery={"version": 5}, pressure={"cognitive": dict(
            residual_reads=2, residual_phase_color_domains=2, unread_interventions=0)},
            request_routing=dict(version=2, original=[current], moves=[], ordered=[current], evidence=[ranking]))
        groups = {"e2": "g2", "e4": "g4"}
        self.assertEqual(checked_request_routing(routed, groups, previous=prior),
                         {current: {"e4": [["final", 1, 2, 3]]}})
        ranking.update(groups=["g2", "g4"], events=["e2", "e4"], domains=2)
        with self.assertRaises(ValueError):
            checked_request_routing(routed, groups, previous=prior)

        import json
        from unittest.mock import patch
        from scripts.v22_window_effects import routes

        prefix = dict(id="w1", start_step=1, end_step=1, source_sequence=1, phase="settled", revision=False,
                      previous_record=None, pending_requests=[old], previous_consumptions=[],
                      interventions=[dict(event="e1", sequence=1)])
        observed = dict(id=current, owner="construction", window="w3", status="ordinary_slice_already_due",
                        event="e5", proof="actual")
        consumed = dict(id="w4", start_step=4, end_step=4, source_sequence=5, phase="settled", revision=False,
                        previous_record="w3", pending_requests=[], previous_consumptions=[observed],
                        interventions=[dict(event="e5", sequence=5)])
        docs = {"w1": prefix, "w3": dict(body, previous_consumptions=[], previous_record="w1", revision=False),
                "w4": consumed}
        windows = [dict(record=ref, start=record["start_step"], end=record["end_step"])
                   for ref, record in docs.items()]
        with patch("scripts.v22_window_effects.public_blob", side_effect=lambda p, r: json.dumps(docs[r])), \
                patch("scripts.v22_window_effects.confirmed", return_value=dict(effect="unchanged")):
            report = routes(None, windows)
            self.assertEqual(report["counts"]["reset_retirements"], 1)
            self.assertEqual(report["changes"][0]["demand"]["source"]["segment"], 1)
            docs["w3"].update(pending_requests=[old], construction_superseded=[])
            docs["w4"]["previous_consumptions"] = [dict(observed, id=key, window="w1")]
            with self.assertRaisesRegex(ValueError, "crossed a public reset"):
                routes(None, windows)

    def test_restored_manifest_keeps_the_original_construction_segment(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from scripts.v14_public_prefix import committed_action_verdicts

        saved = dict(record="r", request_order_version=1, construction_evidence={}, construction_waiting={},
                     construction_segment=2, pending_requests=[], retired_requests=[])
        data = dict(r=dict(source_sequence=7, end_step=5, pending_requests=[]),
                    first=dict(self_diagnosis=saved.copy(), parent=None),
                    last=dict(self_diagnosis=saved.copy(), parent="first"))
        with TemporaryDirectory() as directory, patch("scripts.v14_public_prefix.public_blob",
                side_effect=lambda p, key: json.dumps(data[key])):
            public = Path(directory)
            (public / "learning").mkdir()
            (public / "learning/session.json").write_text(json.dumps(
                dict(request_order_version=1, window_carry_version=3)))
            self.assertEqual(committed_action_verdicts(public, "last"), {})
            for segment in (None, 1, 3, True, 2.0):
                data["first"]["self_diagnosis"]["construction_segment"] = segment
                with self.assertRaisesRegex(ValueError, "Changed construction segment"):
                    committed_action_verdicts(public, "last")

    def test_scoped_demand_is_rebuilt_before_reading_its_next_receipt(self):
        from scripts.v14_public_diagnosis_audit import ConstructionSources

        facts = ConstructionSources()
        row = dict(id="f1", event="e1", scope="s", sequence=1, proof="p1", question="q", group="g1",
                   purpose="prediction", reader="effect", eligible=False, outcome="supported")
        revision = dict(scope="s", question="q", purpose="prediction", reader="effect",
                        cause="missing_independent_read", since=1, wake="new_confirmation_group")
        source = dict(kind="scoped_use_revision", id="s", events=["e1"], revision=revision)
        request = dict(question="q", source=source)
        with self.assertRaises(ValueError):
            facts.verify(request)
        with self.assertRaises(ValueError):
            facts.observe("foreign", {"facts": [row]})
        facts.observe("e1", {"facts": [row]})
        facts.verify(request)
        for patch in (dict(events=["foreign"]), dict(id="s2"), dict(revision=dict(revision, cause="counterexample"))):
            with self.assertRaises(ValueError):
                facts.verify(dict(request, source=source | patch))
        replacement = dict(row, id="f2", event="e2", proof="p2", group="g2", sequence=2, eligible=True)
        facts.observe("e2", {"facts": [replacement]})
        with self.assertRaises(ValueError):
            facts.verify(request)
        denied = ConstructionSources()
        denied.observe("e1", dict(facts=[row], withdraw="f1"))
        with self.assertRaises(ValueError):
            denied.verify(request)
        negative = dict(replacement, outcome="refuted")
        denied.observe("e2", {"facts": [negative]})
        revised = dict(revision, since=2, cause="counterexample", wake="new_before_attribute")
        denied.verify(dict(request, source=dict(source, revision=revised, events=["e2"])))
        with self.assertRaises(ValueError):
            denied.verify(dict(request, source=dict(source, revision=revised, events=["e1", "e2"])))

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
