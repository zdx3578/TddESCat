"""Reductions across real on-disk receipt shapes, never a simulated game."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_prefix import EFFECT_QUESTION_LIST_CODEC
from scripts.v14_public_validation import semantic_digest
from scripts.v21_dispatch_contract import ASSUMPTION, UNREAD
from scripts.v21_operator_monitor import request_comparisons
from scripts.v21_scoped_claims import digest as dispatch_digest
from scripts.v22_feedback_effects import (
    _Pending, _Projections, _construction_gate, _difference, _dispatch_inventory, _maximal, _task, _workers,
    feedback_effects,
)
from scripts.v22_health import identity
from tddesc_tools.window_observer import window_identity
from tests.bench.v14_computation_process import digest


def stamp(step):
    return dict(step=step, event=f"e{step}", command=f"c{step}", before=f"e{step-1}", segment=1, action=[1, -1, -1])


class Archive:
    """A five-step request, scope loss, return at ten, then a separate retry and publication."""
    def __init__(self, root, n, *, foreign=False, remove_gate=False, failure=None, withdraw=None):
        self.root = root
        self.windows = []
        self.put("learning/session.json", dict(window_carry_version=2))
        guid, game = "launch-a", "public-game"
        prefix = "e-" + sha256(guid.encode()).hexdigest()[:16] + "-"
        scope = [game, 0, [1, 1]]

        def event(step):
            return prefix + f"c{step+1:09d}"

        def wid(start, end):
            return window_identity(game, event(start), event(end))

        source = dict(kind="retained_input_conflict", id="conflict", events=[event(3), event(4)])
        request = dict(id=digest(["q", "c", scope, source]), owner="construction", source=source, question="q",
                       scope=scope, catalog="c", window=wid(1, 5))
        samples = [dict(event=event(3)), dict(event=event(4))]
        pk = dict(question="q", definition="child", proof=semantic_digest(samples))
        proof = dict(question="q", evidence_ref=pk["proof"], catalog="c", samples=samples,
                     structure=dict(row_program="read", definition=dict(stable_id="child")))
        lib = dict(evidence=[dict(stable_id="child", typed_evidence=proof, events=source["events"])])
        ref = self.blob(lib)
        self.put(f"publication/construction-{ref}.json", lib)
        previous, active, rows, paid = None, None, [], []
        for i in range(n+1):
            name = f"c{i+1:09d}"
            action = {"id": int(i > 0)}
            self.put("commands/" + name + ".json", dict(expected_guid=guid))
            level = int(6 <= i < 10)
            response = self.blob(dict(game_id=game, guid=guid, state="NOT_FINISHED", frame=[[[0]]],
                                      levels_completed=level, win_levels=2, available_actions=[1], action_input=action))
            e = dict(event_id=event(i), before_ref=event(i-1) if i else None, command_ref=name, sequence=i+1,
                     completion="confirmed", action=action, intervention_group=guid, response_blob=response,
                     frame_count=1, frame_shapes=[[1, 1]], version_refs=dict(game=game))
            if not i:
                self.put("events/" + event(i) + ".json", e)
                continue
            d = dict(command_id=name, before_ref=e["before_ref"], action=action, pending_before=[], question_contracts=[],
                     task_arbitration=dict(candidates=[], ready=[], served=[]))
            c = dict(event_ref=event(i), action=action, question_settlement=dict(event=event(i), before=[], after=[], questions=[]))
            if i in (6, 11):
                d["window_construction_request"] = active
                if not remove_gate:
                    cell = dict(id=active["id"], live=True, current=True, present=dict(catalog="c", scope=scope), queued=True)
                    d["window_construction_gate"] = dict(version=1, selected=active["id"], evidence=[cell])
                reply = dict(id=active["id"], window=active["window"], question="q", catalog="c", status="public_scope_changed")
                if i == 11:
                    reply.update(status="construction_slice_reordered", candidates=["other", "q"], original="other",
                                 selected="q", program="read", constructed_in_intervention=1, publication=dict(pk, catalog="c"))
                    self.journal(event(10), "dispatch", 11, None)
                    self.journal(event(11), "event_fit", 12, ref)
                c.update(window_construction_feedback=reply, operator_judgment=dict(event=event(i), before=event(i-1)))
                c["window_comparisons"] = request_comparisons(d, c, c["operator_judgment"])
            if i >= 12:
                self.journal(event(i-1), "dispatch", i, ref)
                link = dict(pk, problem="other" if foreign else "conflict", query="target")
                d["construction_use_lineage"] = [link]
                edge = dict(pk, query="target", id="edge", purpose="prediction", scope="local", reader="effect")
                d["scoped_uses"] = dict(constructed=[edge])
                status = "refuted" if i == failure else "supported"
                use = dict(link, event=event(i), cutoff=i+1, action=action, before=event(i-1), response=response,
                           group=event(i), purpose="prediction", status=status, independent=True,
                           training=[dict(event=event(3), before=event(2), cutoff=4, group=event(3))], applications=["edge"])
                c["public_relation_feedback"] = dict(construction_uses=[use])
                fact = dict(edge, id="scoped-fact/" + identity([event(i), "edge"]), event=event(i), group=event(i),
                            eligible=True, outcome=status)
                c["scoped_settlement"] = dict(facts=[fact])
                if i == withdraw:
                    c["scoped_settlement"]["withdraw"] = fact["id"]
            e["dispatch"] = dict(decision_sha256=self.put("decisions/" + name + ".json", d))
            self.put("events/" + event(i) + ".json", e)
            seal = self.put("checks/" + name + ".json", c)
            if i in (6, 11):
                verdict = self.blob(dict(event=event(i), stage="event_fit", necessary_complete=True, check=seal))
                paid.append(dict(id=active["id"], window=active["window"], owner="construction", event=event(i),
                                 verdict="L", status=reply["status"], proof=verdict, comparison=c["window_comparisons"]["construction"]))
                active = None
            view = dict(after=dict(levels_completed=level, state="NOT_FINISHED"), phases=[dict(shape=[1, 1])])
            rows.append(dict(event=event(i), before=event(i-1), action=action, sequence=i+1, check=seal, command=name,
                             response=response, verdict="L", residuals=[], public_observation=view,
                             construction_feedback=c.get("window_construction_feedback"), scoped_settlement=c.get("scoped_settlement"),
                             construction_uses=c.get("public_relation_feedback", {}).get("construction_uses", [])))
            if i % 5 and i != n:
                continue
            start = i-len(rows)+1
            if i == 5:
                active = request
            if i == 10:
                support = [event(3), event(4), event(6), event(10)]
                follow = dict(root=request["id"], parent=request["id"], support=support, proof=paid[0]["proof"],
                              event=event(6), status="public_scope_changed", reason="scope_returned",
                              trigger=[event(10)], proposal=None)
                active = dict(request, id=digest(["construction-attempt", request["id"], support]),
                              window=wid(6, 10), continuation=follow)
            keys = [active["id"]] if active else []
            evidence = [dict(id=active["id"], events=[], groups=[], missing=[], domains=0, origin=active["window"])] if active else []
            data = dict(id=wid(start, i), game=game, first_event=event(start), last_event=event(i), phase="settled",
                        revision=False, previous_record=previous, start_step=start, end_step=i, interventions=rows,
                        previous_consumptions=paid, pending_requests=[active] if active else [], construction_superseded=[],
                        proposals=[request] if i == 5 else [], discovery=dict(version=4), source_sequence=i+1,
                        request_routing=dict(version=2, original=keys, evidence=evidence, moves=[], ordered=keys),
                        pressure=dict(computation=None, cognitive=dict(residual_reads=0, residual_phase_color_domains=0, unread_interventions=0)))
            previous = self.blob(data)
            self.windows.append(dict(start=start, end=i, tail=len(rows) != 5, record=previous, pending_requests=len(keys)))
            rows, paid = [], []

    def put(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps(value).encode()
        path.write_bytes(data)
        return sha256(data).hexdigest()

    def blob(self, value):
        key = sha256(json.dumps(value).encode()).hexdigest()
        self.put("blobs/" + key, value)
        return key

    def journal(self, ref, phase, seq, lib):
        item = dict(event=ref, sequence=seq, changes=dict(phase=phase), knowledge_release=dict(library=dict(construction=lib)))
        self.put(f"learning/cognitive-journal/{ref}-{phase}.json", dict(manifest=self.blob(item)))

    def replay(self, **kw):
        return feedback_effects(self.root, self.windows, ordinary=self.windows[-1]["end"], **kw)


class FeedbackEffects(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_packed_queries_must_match_the_complete_paid_order_after_signature_check(self):
        archive = Archive(self.root, 1)

        def get(name):
            return json.loads((self.root / name).read_bytes())

        window = get("blobs/" + archive.windows[0]["record"])
        row, = window["interventions"]
        slot = row["command"] + ".json"
        event = get("events/" + row["event"] + ".json")
        decision, check = get("decisions/" + slot), get("checks/" + slot)
        binary = bytes(range(64))
        digest = sha256(binary).hexdigest()
        blob = self.root / "blobs" / digest
        blob.write_bytes(binary)
        names = [binary[:32].hex(), binary[32:].hex()]
        ticket = dict(question="q", source="effect_discrimination", before_ref=row["before"], action=row["action"])
        pointer = dict(effect_question_list=digest)
        decision["effect_question_storage"] = dict(codec=EFFECT_QUESTION_LIST_CODEC, entries={digest: 2})
        decision["task_arbitration"]["served"] = ["q"]
        decision["question_contracts"] = [dict(ticket, reason="distinguish_effect_definitions",
                                               subject=pointer, queries=pointer)]
        event["dispatch"]["decision_sha256"] = archive.put("decisions/" + slot, decision)
        archive.put("events/" + row["event"] + ".json", event)

        def replay(queries):
            check["question_settlement"]["questions"] = [
                dict(ticket, queries=queries, attempted=True, status="resolved", event=row["event"],
                     reason="distinguished_predictions")]
            row["check"] = archive.put("checks/" + slot, check)
            archive.windows[0]["record"] = archive.blob(window)
            archive.replay()

        replay(names)
        for bad in (names[::-1], names[:1], names[:1] * 2):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "switched the original reader"):
                replay(bad)
        blob.write_bytes(binary[::-1])
        with self.assertRaisesRegex(ValueError, "blob changed"):
            replay(names)
        archive.put("decisions/" + slot, dict(decision, effect_question_storage={}))
        with self.assertRaisesRegex(ValueError, "changed original decision"):
            replay(names)

    def test_dispatch_uses_registered_measurement_not_action_number(self):
        session = dict(dispatch_registration_version=1, frozen=True)
        path = self.root / "predictions/c1.json"
        path.parent.mkdir()
        for action, isolated in ((dict(id=7), False), (dict(id=6, x=3, y=6), True)):
            offer = dict(source="base", question="q", action=action, reason="control", ready=True)
            arb = dict(candidates=[offer], choice=offer, ready=["q"], served=["q"])
            inventory = dict(before="e0", primary=1, mode="isolated" if isolated else "ordinary",
                             decisions=["selected"], companion=None, early=[],
                             root=dispatch_digest(["e0", [["base", "q", action, "control", True]], None, []]))
            decision = dict(command_id="c1", before_ref="e0", action=action, dispatch_registration_version=1,
                            task_arbitration=arb, dispatch_inventory=inventory,
                            question_contracts=[dict(question="q", action=action, before_ref="e0")])
            prediction = dict(action=action, assumptions=[], event_reads=["e0"], model_version="public-question",
                              guard_truth="unknown", enumeration_complete=False, binding=[])
            if isolated:
                decision["isolated_probe"] = dict(version=1, before="e0", unfinished=["job"], unread=list(UNREAD),
                    input="public_legal_actions_and_binding", reason="unfinished_endpoint_fit")
                prediction["assumptions"] = [ASSUMPTION]
            raw = json.dumps(prediction).encode()
            path.write_bytes(raw)
            event = dict(before_ref="e0", action=action, command_ref="c1",
                         dispatch=dict(prediction_sha256=sha256(raw).hexdigest()))
            args = (self.root, session, decision, event, dict(available_actions=[6, 7]))
            self.assertEqual(_dispatch_inventory(*args), inventory)
            inventory["mode"] = "ordinary" if isolated else "isolated"
            with self.assertRaisesRegex(ValueError, "Changed service"):
                _dispatch_inventory(*args)
            path.write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "changed feedback prediction"):
                _dispatch_inventory(*args)
            path.write_bytes(raw)
            if isolated:
                decision["isolated_probe"]["before"] = "foreign"
                with self.assertRaisesRegex(ValueError, "public prefix"):
                    _dispatch_inventory(*args)

    def test_reset_cuts_attempt_credit_but_cannot_drop_or_invent_pending_work(self):
        domain = dict(frame=[[[0]]], game_id="g", levels_completed=1, available_actions=[1])
        decision = dict(task_arbitration=dict(candidates=[], ready=[]))
        for before in ([], ["other"], ["q"]):
            problems = []
            pending = _Pending({"30": Counter(), "67": Counter()}, {"30": [], "67": []}, problems)
            pending.step(stamp(1), domain, decision, dict(question_settlement=dict(before=[], after=["q"])),
                         dict(q=dict(source="base", status="pending", reason="waiting")), None)
            args = (dict(stamp(2), segment=2), domain, decision,
                    dict(question_settlement=dict(before=before, after=before)), {}, None)
            if before == ["q"]:
                pending.step(*args)
                self.assertEqual(problems[0]["state"], "reset")
                self.assertEqual(pending.after, {"q"})
                self.assertFalse(pending.open)
            else:
                with self.assertRaisesRegex(ValueError, "pending work lost"):
                    pending.step(*args)

    def test_originals_reopen_at_scope_return_and_require_a_later_independent_payment(self):
        archive = Archive(self.root, 12)
        report = archive.replay(require_gate=True)
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(report, archive.replay())
        counts = report["counts"]
        self.assertEqual((counts["67"]["top_served"], counts["67"]["eligible_rounds"]), (1, 2))
        self.assertEqual(counts["67"]["blocked_after_dispatch"], 1)
        self.assertEqual((counts["77"]["reviewed"], counts["77"]["tails"]), (3, 1))
        self.assertEqual((counts["77"]["submitted"], counts["77"]["handled"], counts["77"]["resolved"]), (2, 2, 0))
        self.assertEqual((counts["68"]["queue_changed"], counts["68"]["command_changed"]), (1, 0))
        change = report["tasks"]["68"]["events"][-1]
        self.assertEqual((change["original"], change["selected"], change["command_changed"]), ("other", "q", False))
        self.assertEqual((counts["68"]["first_publications"], counts["68"]["publication_used"]), (1, 1))
        problem, = report["problems"]
        self.assertEqual((problem["start"], len(problem["attempts"])), (5, 2))
        self.assertEqual([a["first_opportunity"] for a in problem["attempts"]], [6, 11])
        from scripts.v22_review_timing import linked_dispositions
        anchors = sorted((row["step"], row["event"]) for row in report["tasks"]["77"]["events"]
                         if row["kind"] == "first_opportunity")
        self.assertEqual([(a["first_disposition"]["step"], a["first_disposition"]["event"])
                          for a in problem["attempts"]], anchors)
        actions = {step: event for step, event in anchors}
        actions[problem["start"]] = problem["origin"]
        rows = [dict(event=actions.get(i, str(i)), step=i) for i in range(1, 13)]
        self.assertEqual([r["first"]["step"] for r in linked_dispositions(dict(problems=[problem]), rows)], [6, 11])
        self.assertIsNone(report["tasks"]["77"]["rates"]["gap_resolved"]["rate"])
        self.assertEqual(Archive(self.root, 13).replay()["counts"]["77"]["resolved"], 0)
        self.assertEqual(Archive(self.root, 15).replay()["counts"]["77"]["resolved"], 1)
        self.assertEqual(Archive(self.root, 13, foreign=True).replay()["counts"]["77"]["independent"], 0)
        failed = Archive(self.root, 17, failure=16).replay()
        self.assertEqual(failed["counts"]["77"]["resolved"], 0)
        self.assertEqual(failed["tasks"]["77"]["first_failure"]["step"], 16)
        self.assertEqual([e["hit"] for e in failed["problems"][0]["attempts"][-1]["independent_reuses"]], [True, False])
        self.assertEqual(failed["counts"]["77"]["inactive_version"], 1)

    def test_withdrawn_admission_cannot_authorize_an_independent_reuse(self):
        report = Archive(self.root, 15, withdraw=13).replay(require_gate=True)
        self.assertEqual(report["counts"]["77"]["withdrawn_uses"], 1)
        self.assertEqual(report["counts"]["77"]["resolved"], 0)
        attempt = report["problems"][0]["attempts"][-1]
        self.assertEqual(attempt["admission"]["event"], report["tasks"]["77"]["events"][-1]["before"])
        self.assertEqual(attempt["independent_reuses"], [])

    def test_missing_witness_tampering_terminal_and_replay(self):
        tail = Archive(self.root, 5).replay()
        self.assertEqual(tail["counts"]["77"]["truncated"], 1)
        self.assertIsNone(tail["tasks"]["77"]["rates"]["independent_replies"]["rate"])
        legacy = Archive(self.root, 12, remove_gate=True)
        self.assertEqual(legacy.replay()["counts"]["67"]["missing_gate"], 2)
        with self.assertRaisesRegex(ValueError, "missing pre-dispatch"):
            legacy.replay(require_gate=True)
        with self.assertRaisesRegex(ValueError, "terminal tail"):
            feedback_effects(self.root, legacy.windows[:-1], ordinary=12)
        with self.assertRaisesRegex(ValueError, "changed after"):
            legacy.replay(controls={})
        path = self.root / "checks/c000000013.json"
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            legacy.replay()

    def test_attention_reduction_does_not_reuse_a_rank_after_withdrawal(self):
        req = {k: dict(id=k, scope=["g"], source=dict(kind="conflict"), catalog="c", question=k) for k in ("a", "b")}
        basis = {"a": {"e": [["final", 1]]}, "b": {"f": [["final", 1]], "g": [["indexed", 2]]}}
        self.assertEqual(_maximal(["a","b"], req, basis, dict(e=1, f=2, g=3)), ["b"])
        self.assertEqual(_maximal(["a","b"], req, basis, dict(e=1, f=2, g=2)), ["a","b"])
        self.assertEqual(_maximal(["a","b"], req, basis, dict(e=1, f=2)), ["a","b"])
        cell = dict(live=True, current=True, present=dict(catalog="c", scope=["g"]), queued=True)
        gate = dict(version=1, selected="b", evidence=[dict(cell, id="a", queued=False), dict(cell, id="b")])
        self.assertEqual(_construction_gate(list(req.values()), gate, ["g"], req["b"]), (["b"], {"a": "not_queued"}))
        gate["evidence"][0]["queued"] = True
        with self.assertRaisesRegex(ValueError, "unserved"):
            _construction_gate(list(req.values()), gate, ["g"], req["b"])

    def test_history_reply_is_not_a_control_advantage(self):
        r = dict(id="r", owner="history")
        review = dict(request=r, original=dict(question="q"), selected=dict(question="other", action=dict(id=2)))
        ballot = dict(window_history_review=review, history_starts=["q"], ready=["q", "other"])
        change = _difference(dict(effect="command"), r, dict(action=dict(id=2), task_arbitration=ballot))
        self.assertTrue(change["candidate_changed"])
        self.assertTrue(change["command_changed"] and change["question_changed"])
        self.assertIsNone(change["alternative_gain"])

    def test_missing_reviewer_confirmation_does_not_count_as_a_reply(self):
        target = dict(selected="settlement/e4", window="window/1/5", status="rechecked", manifest="m", attempt=2)
        with self.assertRaisesRegex(ValueError, "missing worker"):
            _workers(dict(triggered=[], followups=[target]), {"window/1/5": stamp(5)}, Counter(), [])

    def test_same_endpoint_with_restoration_has_no_process_permission(self):
        counter, items = Counter(), []
        p = _Projections({"69": counter}, {"69": items})
        data = dict(state="NOT_FINISHED", levels_completed=1, win_levels=3, available_actions=[1])
        slot = ("game", 1, 1, b"x", (1,), (1, -1, -1))
        for frames, ref in [((b"x",), "e1"), ((b"y", b"x"), "e2")]:
            p.audit.observe(slot, data, data, 1, frames, ref)
        p.compare(stamp(3), slot, data, data, (b"x",), dict(resolved=[]))
        self.assertEqual((counter["endpoint_only"], counter["authorized"], counter["checked"]), (1, 0, 0))
        with self.assertRaisesRegex(ValueError, "permission"):
            p.compare(stamp(3), slot, data, data, (b"x",), dict(resolved=[[1,-1,-1]]))

    def test_three_complete_windows_of_comparable_opportunities(self):
        events = []
        for i in range(15):
            events.append(dict(stamp(2*i+1), scope="q", kind="reuse", hit=i%5 > i//5))
        aliases = deepcopy(events)
        result = _task("77", Counter(), events + aliases)
        self.assertEqual(result["first_failure"]["step"], 1)
        self.assertEqual(result["history"][0]["failures_latest_first"], [3, 2, 1])
        self.assertEqual(result["history"][0]["trend"], "worsening_twice")

    def test_unrelated_success_and_duplicate_offers_do_not_close_waiting_ticket(self):
        counts = {"30": Counter(), "67": Counter()}
        problems = []
        pending = _Pending(counts, {"30": [], "67": []}, problems)
        domain = dict(frame=[[[0]]], game_id="g", levels_completed=1, available_actions=[1])
        q = dict(question="q", action=dict(id=1), source="relation", ready=True)
        history = dict(ticket="t", question="q", expected_steps=[1, 2])
        for step in range(5, 13):
            offers = [q, q] if step >= 11 else []
            d = dict(task_arbitration=dict(candidates=offers, ready=["q"] if offers else []))
            values = dict(q=dict(q, status="pending", reason="awaiting_next_input")) if step == 5 else {}
            if step == 11:
                values["other"] = dict(question="other", status="resolved", reason="other")
            if step == 12:
                values["q"] = dict(q, status="resolved", reason="future_test_observed")
                history.update(confirmed=["e5", "e12"], status="mismatched")
            paid = dict(before=["q"] if step > 5 else [], after=["q"] if step < 12 else [])
            prior = dict(domain, levels_completed=2 if 6 < step <= 10 else 1)
            pending.step(stamp(step), prior, d, {"question_settlement": paid}, values, history)
        self.assertEqual((counts["30"]["wake_due"], counts["30"]["awakened"]), (1, 1))
        self.assertEqual((counts["30"]["reissued"], counts["30"]["closed"]), (1, 0))
        self.assertEqual((problems[0]["start"], problems[0]["waiting_opportunities"]), (5, 1))
        self.assertEqual(problems[0]["first_failure"], "e12")
        self.assertEqual((counts["30"]["service_ended"], counts["30"]["unresolved_after_service"]), (1, 1))

    def test_matching_history_closes_only_the_same_ticket(self):
        for ticket in ("original", "foreign"):
            counts = {"30": Counter(), "67": Counter()}
            pending = _Pending(counts, {"30": [], "67": []}, [])
            domain = dict(frame=[[[0]]], game_id="g", levels_completed=1, available_actions=[1])
            offer = dict(question="q", action=dict(id=1), source="history", ready=True)
            d = dict(task_arbitration=dict(candidates=[offer], ready=["q"]))
            history = dict(ticket="original", question="q", expected_steps=[1, 2])
            pending.step(stamp(5), domain, d, dict(question_settlement=dict(before=[], after=["q"])),
                         dict(q=dict(offer, status="pending", reason="waiting")), history)
            history.update(ticket=ticket, confirmed=["e5", "e6"], status="matched")
            args = (stamp(6), domain, d, dict(question_settlement=dict(before=["q"], after=[])),
                    dict(q=dict(offer, status="resolved", reason="future_test_observed")), history)
            if ticket == "original":
                pending.step(*args)
                self.assertEqual((counts["30"]["service_ended"], counts["30"]["closed"]), (1, 1))
                self.assertFalse(pending.open)
            else:
                with self.assertRaisesRegex(ValueError, "changed original ticket"):
                    pending.step(*args)
