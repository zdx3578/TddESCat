"""Counterexamples for the independent close of the public action ledger."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.v22_evidence_effects import (
    Confirmations, EvidenceEffects, attempt_identity, authority_index, checkpoint, evidence_batch, forecast_obligations,
    identity, populations, port_obligations, question_obligations, raw_journal, recovered_questions,
    revision_evidence, summarize, timing_obligations, verified_build, verify_collection, withdrawals,
)
from scripts.v21_scoped_claims import receipt_root
from scripts.v21_timing_effects import settle
from scripts.v22_commitment import failure_rows


def write(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    data = json.dumps(value).encode()
    path.write_bytes(data)
    return sha256(data).hexdigest()


def observation(value):
    return dict(game_id="game", guid="session", levels_completed=0, state="NOT_FINISHED",
                win_levels=1, available_actions=[1, 6], frame=[[[value]]])


def event(ref="a", prior="reset", seq=2):
    return dict(action=dict(id=1), event_id=ref, before_ref=prior, command_ref=f"c{seq:09d}",
                completion="confirmed", response_blob="reply", sequence=seq)


def verified(step, *, segment=1, state="checked"):
    return dict(event=f"e{step}", before=f"e{step-1}", step=step, action=[1, -1, -1], segment=segment,
                command=f"c{step}", verdict="L", new_support=1, mode="origin", group=f"e{step}",
                withdrawals=[], duties=[dict(key="port", state=state, producer="reader", reason="absent")],
                session=3, issue=step)


def confirmation(origin, receipts=()):
    repeat = dict(origin=origin, group=origin, action=dict(id=1), receipts=list(receipts),
                  last_event=receipts[-1] if receipts else origin, confirmed_repeats=len(receipts))
    return dict(repeat_confirmation=repeat, coverage=dict(confirmation_group=origin),
                source_independence=dict(group=origin))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.public = Path(directory.name)
        self.groups = Confirmations(dict(confirmation_source_version=2, action_object_stability_version=1))

    def test_legacy_does_not_acquire_native_credit(self):
        write(self.public/"learning/session.json", {})
        audit = EvidenceEffects(self.public, 5)
        self.assertEqual(audit.finish({}), {})
        self.assertEqual(evidence_batch([dict(health={})]), {})
        with self.assertRaises(ValueError):
            audit.finish(dict(authority=dict(sessions=1)))

    def test_duplicate_import_and_aliases(self):
        item = event()
        self.assertTrue(self.groups.first(item, "a"))
        for _ in range(2):
            self.assertFalse(self.groups.first(item, "a"))
        self.assertEqual((len(self.groups.seen), self.groups.duplicates), (1, 2))
        with self.assertRaisesRegex(ValueError, "conflicting"):
            self.groups.first(item, "b")
        c = confirmation("a")
        c["public_relation_feedback"] = dict(confirmation_group="a")
        self.assertTrue(self.groups.consume(item, {}, c, observation(0), observation(1))["new_support"])
        self.assertEqual(len(self.groups.roots), 1)

    def test_grouped_repeat_and_revisit_cannot_mint_independence(self):
        self.groups.consume(event(), {}, confirmation("a"), observation(0), observation(1))
        request = dict(action=dict(id=1), before_ref="a", group="a", origin="a", ordinal=1)
        result = self.groups.consume(event("b", "a", 3), dict(repeat_confirmation=request),
                                     confirmation("a", ["b"]), observation(1), observation(2))
        self.assertEqual(result["new_support"], 0)
        revised = dict(repeat_confirmation=dict(request, before_ref="reset2", mode="revisit"))
        with self.assertRaisesRegex(ValueError, "foreign revisit"):
            self.groups.consume(event("c", "reset2", 5), revised, confirmation("a", ["b"]),
                                observation(3), observation(2))
        self.groups.consume(event("c", "reset2", 5), revised, confirmation("a", ["b"]),
                            observation(0), observation(2))
        self.assertEqual((len(self.groups.roots), len(self.groups.expected)), (1, 3))

    def test_no_change_and_false_group(self):
        with self.assertRaisesRegex(ValueError, "independent support"):
            self.groups.consume(event(), {}, confirmation("a"), observation(0), observation(0))
        foreign = dict(repeat_confirmation=None, coverage=dict(confirmation_group=None),
                       source_independence=dict(group=None))
        with self.assertRaisesRegex(ValueError, "independent support"):
            self.groups.consume(event("b"), {}, foreign, observation(0), observation(1))

    def test_rejected_supplier_and_same_command(self):
        claim = dict(kind="operational", supplier="old", question="q", targets=[[0, 0, 1, 2]])
        decision = dict(action=dict(id=1))
        trial = dict(claims=[claim], endpoint=[], blocked=[], decision=decision,
                     failures=list(failure_rows([claim], [], [])))
        proof = dict(attempts=[trial], claims=[dict(claim, supplier="new")])
        choice = dict(adjacent_effect=dict(operational=proof))
        row = verified(1)
        row["withdrawals"] = withdrawals(choice, event(), None)
        self.assertEqual(populations(row)["02"], dict(matched=1, sent=1, invalid=0, withdrawn=0,
                                                       proposal_retries=1, same_command=1))
        proof["claims"] = [claim]
        with self.assertRaisesRegex(ValueError, "reused"):
            withdrawals(choice, event(), None)
        trial["failures"] = []
        with self.assertRaisesRegex(ValueError, "absent withdrawal"):
            withdrawals(choice, event(), None)

    def test_frozen_click_coordinates_and_prediction(self):
        command = dict(id=6, x=0, y=0)
        ticket = dict(before="reset", forecast=dict(command=[6, 1, 0], edits=[], expects_empty=True))
        e = dict(event(), action=command, dispatch=dict(decision_sha256="seal"))
        args = (dict(adjacent_effect=ticket), {}, e, observation(0), observation(1), True)
        with self.assertRaisesRegex(ValueError, "frozen command"):
            list(forecast_obligations(*args))
        ticket["forecast"]["command"][1] = 0
        self.assertEqual(next(forecast_obligations(*args))["state"], "missing")
        self.assertEqual(next(forecast_obligations(*args[:-1], False))["state"], "truncated")

    def test_deleted_registration_and_unread_port(self):
        q = dict(definition="law", definition_version="v1", port=1, semantic_digest="semantic",
                 qualification="permit", value=[1], channel="x", operand=[[0, 0, 1]], reads=["reset"],
                 holds=True, action=dict(id=1), before_ref="reset", context="c", window="final", phase=-1)
        key = q["query_ref"] = identity(dict(definition_version="v1", obligation=dict(definition="law", port=1),
                                          binding=q["operand"], before_ref="reset", action=q["action"],
                                          context="c", window="final", phase=-1))
        d, p = dict(effect_declarations=[q]), dict(predicted_values={"claim-"+key: q})
        check = dict(coverage={})
        result = next(port_obligations(d, p, check, event()))
        self.assertEqual((result["state"], result["reason"]), ("missing", "result"))
        answer = dict(q, event="a", status="supported", observation_reason="measured", observable=True)
        check["effect_query_checks"] = [answer]
        self.assertEqual(next(port_obligations(d, p, check, event()))["reason"], "coverage.queries")
        check["coverage"]["queries"] = [dict(query_ref=key, role=q["operand"], expected=q["value"],
                                              pre_action_references=q["reads"], asserted=True, verdict="supported")]
        self.assertEqual(next(port_obligations(d, p, check, event()))["state"], "checked")
        for field, value in (("phase", 0), ("event", "b"), ("observable", False), ("definition_version", "v2")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                next(port_obligations(d, p, dict(check, effect_query_checks=[dict(answer, **{field: value})]), event()))

    def test_queue_or_shared_call_is_not_a_settlement(self):
        q = dict(question="q", action=dict(id=1), before_ref="reset", source="base", queries=[])
        d = dict(question_contracts=[q], task_arbitration=dict(served=["q"], choice=dict(question="q")),
                 pending_before=[], scoped_uses=dict(services=[dict(reader="q", queries=0, roles=["service"])]))
        p = dict(predicted_values={"question-q": q})
        c = dict(coverage=dict(served_questions=["q"]), duties=9999)
        self.assertEqual(next(question_obligations(d, p, c, event()))["state"], "missing")
        a = dict(q, attempted=True, status="pending", event="a", reason="awaiting_next_input")
        c["question_settlement"] = dict(event="a", before=[], questions=[a])
        self.assertEqual(next(question_obligations(d, p, c, event()))["reason"], "scoped_settlement")
        c["scoped_settlement"] = dict(root=receipt_root(event()),
                                      services=[dict(reader="q", roles=[dict(purpose="service", outcome="pending")])])
        self.assertEqual(next(question_obligations(d, p, c, event()))["state"], "not_due")
        a["attempted"] = False
        with self.assertRaisesRegex(ValueError, "false consumption"):
            next(question_obligations(d, p, c, event()))

    def test_delayed_result_requires_original_group_and_payment(self):
        lag = dict(sources=["reset"], endpoint=1, phases=[1])
        other = dict(sources=[], endpoint=None, phases=None)
        ticket = dict(command=[1, -1, -1], before="reset", lag=lag, cadence=other, direct=other, pool=["00000001"])
        d, c = dict(timing_effects=ticket), {}
        args = (d, c, event(), observation(0), observation(1), {})
        self.assertEqual(next(timing_obligations(*args))["state"], "missing")
        c["timing_effects"] = settle(ticket, *args[2:])
        self.assertEqual(next(timing_obligations(*args))["verdict"], "supported")
        c["timing_effects"]["event"] = "another"
        with self.assertRaisesRegex(ValueError, "delayed measurements"):
            next(timing_obligations(*args))

    def test_late_once_and_never_in_a_new_segment(self):
        history = {(1, "original", "q"): 2}
        late = dict(before=["q"], recovered=[dict(event="original", question="q", observed_at="now", confirmation="c")])
        with self.assertRaises(ValueError):
            recovered_questions(history, late, "now", 8, 2)
        with self.assertRaises(ValueError):
            recovered_questions(history, late, "now", 2, 1)
        result, = recovered_questions(history, late, "now", 8, 1)
        self.assertEqual(result["age"], 6)
        with self.assertRaises(ValueError):
            recovered_questions(history, late, "now", 8, 1)

    def test_dangling_authorization_and_missing_closure(self):
        rows = [dict(command="boot"), dict(command="cmd")]
        write(self.public/"learning/authority/issued/cmd.json", {})
        with self.assertRaises(ValueError):
            authority_index(self.public, rows, [])
        write(self.public/"learning/authority/closed/cmd.json", {})
        authority_index(self.public, rows, [])
        write(self.public/"learning/authority/issued/other.json", {})
        with self.assertRaises(ValueError):
            authority_index(self.public, rows, [])
        authority_index(self.public, rows, [dict(command="other", stage="sent_unconfirmed")])

    def test_journal_timeout_resend_and_gap(self):
        def command(i, status="sent"):
            slot = f"c{i:09d}"
            write(self.public/"commands"/(slot+".json"), dict(command_id=slot, sequence=i, completion=status,
                  kind="action", before_ref=None, request_body="{}", request_sha256=sha256(b"{}").hexdigest()))
        command(1)
        _, pending = raw_journal(self.public, [], partial=True)
        self.assertEqual(pending[0]["stage"], "sent_unconfirmed")
        with self.assertRaises(ValueError):
            raw_journal(self.public, [], partial=False)
        command(2, "outcome_unknown")
        with self.assertRaisesRegex(ValueError, "resend"):
            raw_journal(self.public, [], partial=True)

    def test_checkpoint_same_length_different_predecessor(self):
        e = event()
        manifest = dict(changes=dict(phase="settled"), sequence=2, event="foreign", response=e["response_blob"])
        raw = json.dumps(manifest).encode()
        key = sha256(raw).hexdigest()
        write(self.public/"blobs"/key, manifest)
        write(self.public/"learning/cognitive-journal/a-settled.json", dict(manifest=key))
        with self.assertRaisesRegex(ValueError, "wrong settled"):
            checkpoint(self.public, e, "settled")

    def test_window_denominator_tail_and_first_gap(self):
        events = [verified(i, state="incomplete" if i in (1, 6, 7, 11, 12, 13) else "checked")
                  for i in range(1, 16)]+[verified(16, segment=2, state="missing")]
        report = summarize(events, [], 5, 2, [])
        self.assertEqual(report["rates"]["duty_checked"]["hits"], 9)
        self.assertEqual(report["tasks"]["03"]["counts"]["duplicate_increment"], 0)
        self.assertEqual(report["tasks"]["05"]["first_gap"]["step"], 1)
        self.assertEqual(report["tasks"]["05"]["history"]["1/ACTION1"]["trend"], "worsening_twice")
        self.assertEqual(report["blocked"][0]["event"], "e16")
        self.assertTrue(report["windows"][-1]["tail"])
        self.assertIsNone(report["rates"]["handoff_exact"]["rate"])
        self.assertIsNone(report["rates"]["withdraw_invalid"]["rate"])

    def test_revision_grant_and_independence(self):
        events = [dict(verified(i), sequence=i, root=str(i)) for i in range(1, 6)]
        link = dict(parent=dict(definition="parent"), child=dict(definition="child", event="e2"),
                    failure=dict(event="e1", use="u"), reuses=[], witnesses=[1])
        lineage = SimpleNamespace(links=[link])
        self.assertEqual(revision_evidence(lineage, events)["events"], 0)
        link["validation"] = dict(event="e3")
        self.assertEqual(revision_evidence(lineage, events)["events"], 0)
        events[3]["group"] = "e1"
        link["reuses"] = [dict(event="e4", group="e1", emitted=1, independent=True, use="training")]
        self.assertEqual(revision_evidence(lineage, events)["events"], 0)
        link["reuses"].append(dict(event="e5", group="e5", emitted=1, independent=True, use="verified"))
        changes = revision_evidence(lineage, events)
        self.assertEqual(list(changes["independent"]), ["verified"])
        task = summarize(events, [], 5, 0, [], changes)["tasks"]["05"]
        self.assertEqual(task["revision"]["approvals"], 1)
        self.assertEqual(task["independent_reuse"]["distinct_events"], 1)
        self.assertIsNone(task["independent_reuse"]["rate"])

    def test_duplicate_physical_issue_and_changed_rollup(self):
        events = [dict(event="e0", command="c0", action=[0], before=None), verified(1), verified(2)]
        report = dict(version=1, game="g", actions=2, resets=1, events=events, width=5, handoffs=[],
                      attempt=dict(game="g"), last_prefix="x", pending=[], duplicates=0, **summarize(events, [], 5, 0, []))
        row = dict(game="g", health=dict(evidence=report), receipts=dict(last_prefix="x", actions=2, resets=1))
        self.assertEqual(evidence_batch([row])["evidence"]["rates"]["issue_once"]["hits"], 2)
        original = deepcopy(row)
        events[-1]["issue"] = 1
        with self.assertRaisesRegex(ValueError, "physical issue"):
            evidence_batch([row])
        original["health"]["evidence"]["rates"]["record_once"]["hits"] = 1
        with self.assertRaisesRegex(ValueError, "changed audit"):
            evidence_batch([original])

    def test_replaced_same_name_file(self):
        s = dict(execution_mode="native_host", implementation_status="verified", implementation_commit="a"*40,
                 solver_source_sha256="s", policy_sha256="p", engine_identity=dict(binary_sha256="b"), binary_sha256="b",
                 supervisor_pid=1, launcher_pid=2)
        s["learning_build"] = dict(source_sha256="s", policy_sha256="p", worker=s["engine_identity"])
        s["arc_source_sha256"] = write(self.public/"arc-source.json", dict(game_id="g"))
        s["native_access_sha256"] = write(self.public/"native-access.json", {})
        s["config_sha256"] = write(self.public/"agent.toml", {})
        write(self.public/"learning/session.json", {})
        write(self.public/"supervision.json", s)
        self.assertEqual(attempt_identity(self.public, s, "g")["game"], "g")
        for name in ("arc-source.json", "agent.toml"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "changed"):
                write(self.public/name, {"replacement": True})
                attempt_identity(self.public, s, "g")
            write(self.public/name, dict(game_id="g") if name.startswith("arc") else {})

    def test_open_collection_and_unbound_verifier(self):
        launch = dict(commit="a"*40, verifier=dict(dirty=True, commit="a"*40))
        write(self.public/"manifest.json", dict(launch=launch))
        write(self.public/"captures/collection-start.json", {})
        with self.assertRaisesRegex(ValueError, "opening seal"):
            verify_collection(self.public, [])
        with self.assertRaisesRegex(ValueError, "different collector"):
            verified_build({}, launch)
        with patch("scripts.v22_capabilities.git", return_value=b"tree"):
            clean = dict(launch["verifier"], dirty=False, benchmarks={}, scripts={})
            launch.update(verifier=clean, native_action_category={}, launch_build=dict(source_sha256="s",
                          runtime_config=dict(sha256="r")), games=[], profile="p", agent="a", suite="s", build_root="/")
            manifest = dict(launch, backend={}, source_sha256="s", runtime="r", source_tree="tree")
            with self.assertRaisesRegex(ValueError, "verifier registration"):
                verified_build(manifest, launch)
