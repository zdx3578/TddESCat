"""Use real reviewer messages to separate advancement from execution and uptake."""
from copy import deepcopy
import unittest

from scripts.v22_reflection import aggregate, outcome_summary
from tests.python import test_v21_review_delivery as fixture


class ReviewSummary(unittest.TestCase):
    def test_bound_slice_from_publication_to_the_first_later_frozen_read(self):
        import json
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v14_public_validation import semantic_digest
        from scripts.v22_window_effects import publication_change, first_publication_use

        with TemporaryDirectory() as tmp:
            pub = Path(tmp)

            def put(name, value):
                target = pub / name
                target.parent.mkdir(exist_ok=True, parents=True)
                data = json.dumps(value).encode()
                target.write_bytes(data)
                return sha256(data).hexdigest()

            def commit(event, phase, sequence, edition):
                manifest = dict(event=event, changes=dict(phase=phase), sequence=sequence,
                                knowledge_release=dict(library=dict(construction=edition)))
                key = sha256(json.dumps(manifest).encode()).hexdigest()
                put("blobs/" + key, manifest)
                put(f"learning/cognitive-journal/{event}-{phase}.json", dict(manifest=key))

            samples = [dict(event="training")]
            definition = dict(stable_id="d")
            structure = dict(row_program="read-a", definition=definition)
            proof = dict(question="q", evidence_ref=semantic_digest(samples), catalog="c", structure=structure, samples=samples)
            entry = dict(stable_id="d", typed_evidence=proof, events=["training"])
            library = dict(evidence=[entry])
            ref = sha256(json.dumps(library).encode()).hexdigest()
            put(f"publication/construction-{ref}.json", library)
            commit("e5", "dispatch", 5, None)
            commit("e6", "event_fit", 6, ref)
            witness = dict(question="q", definition="d", proof=proof["evidence_ref"], catalog="c")
            answer = dict(publication=witness, selected="q", catalog="c", constructed_in_intervention=7,
                          program="read-a", status="construction_slice_reordered")
            origin = dict(event="e6", before="e5", sequence=6)
            request = dict(question="q", catalog="c")
            fresh = publication_change(pub, request, origin, answer)
            self.assertEqual(fresh["status"], "first_publication")
            self.assertIsNone(fresh["command_increment"])
            self.assertIsNone(fresh["first_use"])
            commit("e5", "dispatch", 5, ref)
            self.assertEqual(publication_change(pub, request, origin, answer)["status"], "existing")
            for changed in (dict(program="other"), dict(publication=dict(witness, proof="wrong"))):
                self.assertEqual(publication_change(pub, request, origin, dict(answer, **changed))["status"], "not_visible")
            for changed in (dict(selected="other"), dict(status="no_construction_work"), dict(constructed_in_intervention=0)):
                with self.assertRaises(ValueError):
                    publication_change(pub, request, origin, dict(answer, **changed))
            commit("e7", "dispatch", 7, ref)
            link = dict(question="q", proof=witness["proof"], problem="p", definition="d", query="query")
            action = dict(id=2)
            row = dict(event="e8", sequence=8, action=action, before="e7", response="blob", command="c8")
            use = dict(link, event="e8", cutoff=8, before="e7", action=action, response="blob",
                       purpose="prediction", status="supported", independent=True)
            decision = dict(action=action, construction_use_lineage=[link])
            ledger = dict(event_ref="e8", public_relation_feedback=dict(construction_uses=[use]))
            row["check"] = put("checks/c8.json", ledger)

            def freeze(decision):
                seal = put("decisions/c8.json", decision)
                put("events/e8.json", dict(event_id="e8", completion="confirmed", command_ref="c8", response_blob="blob",
                                           before_ref="e7", sequence=8, action=action, dispatch=dict(decision_sha256=seal)))

            freeze(decision)
            result = first_publication_use(pub, row, use, fresh)
            self.assertEqual(result["event"], "e8")
            self.assertEqual(result["reads"][0]["query"], "query")
            freeze(dict(decision, construction_use_lineage=[dict(link, proof="different")]))
            with self.assertRaises(ValueError):
                first_publication_use(pub, row, use, fresh)
            freeze(decision)
            commit("e7", "dispatch", 7, None)
            with self.assertRaises(ValueError):
                first_publication_use(pub, row, use, fresh)

    def test_blocked_then_reopened_and_consumed_in_a_later_window(self):
        import json
        from unittest.mock import patch
        from scripts.v22_window_effects import routes

        docs, windows = {}, []
        prior = dict(id="old", window="r1", owner="construction", question="q")
        failed = dict(prior, event="e2", proof="stopped", status="public_scope_changed")
        resume = dict(parent="old", event="e2", proof="stopped", status="public_scope_changed")
        fresh = dict(prior, id="new", window="r2", continuation=resume)
        used = dict(fresh, event="e3", proof="issued", status="construction_slice_reordered")
        proof = dict(question="q", definition="d", proof="matches")
        publication = dict(proof, first_use=None, status="first_publication")
        for i, (pending, result) in enumerate((([prior], []), ([fresh], [failed]), ([], [used]),
                                                ([], []), ([], []), ([], [])), 1):
            ref = "r" + str(i)
            windows.append(dict(record=ref, start=i, end=i))
            # A read during production and a later foreign proof must both be skipped.
            reads = [dict(proof, proof="other")] if i == 4 else [proof]
            docs[ref] = dict(start_step=i, end_step=i, id=ref, phase="settled", revision=False,
                             previous_record="r"+str(i-1) if i > 1 else None,
                             pending_requests=pending, previous_consumptions=result,
                             interventions=[dict(event="e"+str(i), sequence=i, construction_uses=reads)])

        def confirmed(public, request, response, row):
            return dict(effect="unchanged") if request == prior else dict(effect="computation", publication=publication.copy())

        def actual(public, row, use, witness):
            return {"event": row["event"]}

        with patch("scripts.v22_window_effects.public_blob", side_effect=lambda p, r: json.dumps(docs[r])), \
                patch("scripts.v22_window_effects.confirmed", side_effect=confirmed), \
                patch("scripts.v22_window_effects.first_publication_use", side_effect=actual) as first:
            pending = routes(None, windows[:4])
            self.assertEqual(pending["counts"]["awaiting_first_use"], 1)
            self.assertEqual(first.call_count, 0)
            done = routes(None, windows)
            self.assertEqual(first.call_count, 1)
            self.assertEqual(done["changes"][1]["publication"]["first_use"], {"event": "e5"})
            for name in ("blocked_attempts", "reopened", "retried_slices", "computation", "first_publication_uses"):
                self.assertEqual(done["counts"][name], 1)
            resume["proof"] = "stolen"
            with self.assertRaisesRegex(ValueError, "different attempt"):
                routes(None, windows)

    def audit(self, close=False):
        driver = fixture.ReviewDelivery()
        driver.setUp()
        if close:
            for k in (driver.dispatch, driver.key, driver.settle):
                driver.finish(driver.start(k))
            rows = driver.close()
        else:
            rows = driver.late()
        delivery = driver.followups(rows)
        delivery["unread_reset_dispatches"] = []
        return dict(ordinary=1, windows=[dict(start=1, end=1, tail=True, terminal_residuals=dict(
                        due=3, verified=2, violated=0, inconclusive=1))], review_delivery=delivery,
                    computation_windows=[dict(window=driver.key, selected=driver.settle, subsequent_recheck=not close)],
                    status="inconclusive", sampling=dict(reliable=True), service=dict(on_duty=True),
                    continuous=dict(delivered=1, executed=1, independent_model=0),
                    structural={"verified": 3}, rechecked={"verified": 3},
                    backlog=dict(peak_outstanding=3, pending=[]))

    def test_duplicate_reply_is_execution_without_a_second_first_read(self):
        item = outcome_summary(self.audit())
        self.assertEqual((item["advanced_rechecks"], item["physical_rechecks"], item["replies"]), (1, 1, 4))
        self.assertEqual((item["effective"], item["first_reads"], item["active_unread"]), (3, 3, 0))
        self.assertEqual(item["disposition"], {"duplicate": 1})
        later = outcome_summary(self.audit(close=True))
        self.assertEqual(later["physical_rechecks"], 0)
        self.assertEqual(later["reasons"], {"advanced": 1})
        result = aggregate([item, later])
        self.assertEqual(result["counts"]["recommendations"], 2)
        self.assertEqual(result["counts"]["advanced_rechecks"], 1)
        self.assertEqual(result["counts"]["tails"], 2)
        self.assertEqual(result["statuses"], {"inconclusive": 2})
        self.assertEqual(result["outcomes"], {"rechecked": 1, "closed_before_rotation": 1})

    def test_unrequested_is_neither_unexecuted_nor_a_physical_recheck(self):
        driver = fixture.ReviewDelivery()
        driver.setUp()
        for k in (driver.dispatch, driver.settle, driver.key):
            driver.finish(driver.start(k))
        driver.review.submit(driver.key, dict(driver.window, manifest="m2"))
        driver.finish(driver.start(driver.key))
        ledger = driver.followups(driver.close())
        ledger["unread_reset_dispatches"] = []
        audit = self.audit()
        audit["review_delivery"] = ledger
        w, = audit["computation_windows"]
        w.update(selected=None, subsequent_recheck=None)
        item = outcome_summary(audit)
        self.assertEqual(item["reasons"], {"unchanged_focus": 1})
        self.assertEqual(item["outcomes"], {"window_superseded": 1, "not_requested": 1})
        self.assertEqual((item["recommendations"], item["physical_rechecks"], item["advanced_rechecks"]), (0, 0, 0))
        ledger["followups"][-1]["reason"] = "no_rotating_target"
        self.assertEqual(outcome_summary(audit)["reasons"], {"no_rotating_target": 1})
        for key, value in (("reason", "advanced"), ("disposition", "effective"), ("attempt", 3),
                           ("status", "worker_gap")):
            altered = deepcopy(audit)
            altered["review_delivery"]["followups"][-1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                outcome_summary(altered)
        for flag in (False, True, 0):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                outcome_summary(dict(audit, computation_windows=[dict(w, subsequent_recheck=flag)]))
        del w["subsequent_recheck"]
        with self.assertRaises(ValueError):
            outcome_summary(audit)

    def test_reject_rewritten_admission_completion_or_window(self):
        audit = self.audit()
        for key, value in (("manifest", "alien"), ("window", "window/1/5"), ("status", "queued_without_completion"),
                           ("reason", "already_next"), ("selected", None), ("attempt", 5), ("disposition", "effective")):
            altered = deepcopy(audit)
            altered["review_delivery"]["followups"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                outcome_summary(altered)
        for altered in (dict(audit, windows=[]), dict(audit, ordinary=2), dict(audit, computation_windows=[])):
            with self.assertRaises(ValueError):
                outcome_summary(altered)
        with self.assertRaises(ValueError):
            outcome_summary(audit, outcomes=False)
        audit["windows"][0]["terminal_residuals"]["verified"] = 3
        with self.assertRaises(ValueError):
            outcome_summary(audit)

    def test_waiting_only_counts_after_a_later_command(self):
        import json
        from unittest.mock import patch
        from scripts.v22_window_effects import routes
        request = dict(id="a", owner="history", window="r1")
        wait = dict(id="a", window="r1", reason="previously_confirmed")
        reply = dict(id="a", owner="history", event="e3")
        docs, windows = {}, []
        for i in (1, 2, 3):
            record = "r"+str(i)
            windows.append(dict(start=i, end=i, record=record))
            docs[record] = dict(start_step=i, end_step=i, id=record, phase="settled", revision=False,
                                previous_record=None if i == 1 else "r"+str(i-1),
                                pending_requests=[request] if i < 3 else [],
                                interventions=[dict(event="e"+str(i), sequence=i, history_wait=wait if i==2 else None)],
                                previous_consumptions=[reply] if i==3 else [])
        with patch("scripts.v22_window_effects.public_blob", side_effect=lambda p, r: json.dumps(docs[r])), \
                patch("scripts.v22_window_effects.confirmed", side_effect=lambda *args: dict(effect="command")):
            partial = routes(None, windows[:2])
            self.assertEqual(partial["unconfirmed"], ["a"])
            self.assertEqual(partial["changes"], [])
            final = routes(None, windows)
            self.assertEqual(final["counts"]["resumed"], 1)
            self.assertEqual(final["counts"]["first_followup_changes"], 0)
            self.assertEqual(final["changes"][0]["waits"][0]["event"], "e2")
            docs["r3"]["previous_consumptions"].append(reply)
            with self.assertRaises(ValueError):
                routes(None, windows)
            docs["r3"]["previous_consumptions"].pop()
            docs["r2"]["pending_requests"] = [dict(request, window="r2")]
            with self.assertRaises(ValueError):
                routes(None, windows)
            docs["r2"]["pending_requests"] = [request]
            docs["r2"]["previous_record"] = "r3"
            with self.assertRaises(ValueError):
                routes(None, windows)
