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
    identity, original_check, pending_delivery, populations, port_obligations, question_obligations, raw_journal,
    recovered_questions,
    retry_receipts, revision_evidence, summarize, timing_obligations, verified_build, verify_batch_charges, verify_collection,
    verify_source_tree, withdrawals,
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
    def test_compact_receipts_reopen_every_ordinal_and_keep_all_refutations(self):
        from scripts.v14_public_prefix import VerifiedRevisionHeader, read_public_check
        from scripts.v22_growth_readers import checked_replacement

        terms = [dict(code=str(n), ports=["", "量"], guard=[]) for n in (0, 1)]
        columns = [[1, 2] * 401, [2, 1], []]
        meaning = dict(tag="same", numeric=dict(slots=columns))
        semantic = identity(dict(meaning, numeric=[[terms[i-1] for i in col] for col in columns]))
        row = dict(event_ref="a", parent_meaning=meaning, parent_semantics=semantic, replacement_meaning=meaning,
                   replacement_semantics=semantic, refuted_queries=[])
        check = dict(revisions=[row, dict(row, refuted_queries=["x"]), dict(row, replacement="other")],
                     revision_terms=dict(format="mechanism-numeric-terms/v1", count=804*6, terms=terms))
        raw = json.dumps(check).encode()
        full = read_public_check(None, "unused", raw=raw)
        compact = read_public_check(None, "unused", raw=raw, revision_headers=True)
        for projected in (full, compact):
            self.assertTrue(original_check(None, "unused", raw, projected))
            for r in projected["revisions"]:
                checked_replacement(r, "a", semantic)
            with self.assertRaises(ValueError):
                checked_replacement(projected["revisions"][0], "foreign", semantic)
        header, refutation, last = compact["revisions"]
        self.assertIsInstance(header, VerifiedRevisionHeader)
        self.assertEqual(refutation, full["revisions"][1])
        self.assertNotIn("parent_meaning", header)
        for altered in ([header, refutation, dict(last)], [header, refutation], [last, refutation, header]):
            self.assertFalse(original_check(None, "unused", raw, dict(compact, revisions=altered)))
        for key, value in (("refuted_queries", ["added"]), ("parent_meaning", {}), ("parent_semantics", "0"*64)):
            forged = deepcopy(header)
            forged[key] = value
            with self.assertRaises(ValueError):
                checked_replacement(forged, "a", semantic)
            self.assertFalse(original_check(None, "unused", raw, dict(compact, revisions=[forged, refutation, last])))
        refutation["parent_meaning"]["numeric"][0][0]["code"] = "2"
        self.assertFalse(original_check(None, "unused", raw, compact))
        with self.assertRaises(ValueError):
            checked_replacement(refutation, "a", semantic)
        # The header still has the original hash. Tampering with a slot in the
        # archived receipt must fail before comparing that header to the reader.
        slots = check["revisions"][0]["replacement_meaning"]["numeric"]["slots"]
        slots[0][-1] = 1
        with self.assertRaisesRegex(ValueError, "meaning changed"):
            original_check(None, "unused", json.dumps(check).encode(), compact)

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.public = Path(directory.name)
        self.groups = Confirmations(dict(confirmation_source_version=2, action_object_stability_version=1))

    def test_pending_queue_preserves_exact_membership_and_multiplicity(self):
        queue = pending_delivery(set(), dict(before=[], after=["a", "b"]))
        self.assertEqual(pending_delivery(queue, dict(before=["b", "a"], after=["b"])), {"b"})
        for before, after in (([], []), (["b", "c"], []), (["a", "a", "b"], []), (["b", "a"], ["b", "b"])):
            with self.assertRaisesRegex(ValueError, "pending"):
                pending_delivery(queue, dict(before=before, after=after))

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

    def test_discarded_timeout_does_not_change_action_count_for_reset(self):
        authority = SimpleNamespace(ordinary=0)
        pending = [dict(kind="reset", stage="sent_unconfirmed")]
        record = dict(command_chain="x", unconfirmed=1, charged_actions=0, resets=1)
        module = "scripts.v22_evidence_effects."
        with (patch(module+"AuthorityAudit", return_value=authority),
              patch(module+"ordered_event_paths", return_value=[]),
              patch(module+"raw_journal", return_value=("x", pending))):
            self.assertEqual(retry_receipts(self.public, "g", record), 0)
            pending[0]["kind"] = "action"
            with self.assertRaisesRegex(ValueError, "previous charges"):
                retry_receipts(self.public, "g", record)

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

    def test_combined_readings_keep_all_cross_game_issues_and_prefixes(self):
        from scripts.v22_evidence_effects import _combine_evidence, _evidence_state
        rows = []
        for game, session in (("a", 1), ("b", 2)):
            events = [dict(event="e0", command="c0", action=[0], before=None),
                      dict(verified(1), session=session), dict(verified(2), session=session)]
            receipts = dict(last_prefix=game, actions=2, resets=1)
            report = dict(receipts, version=1, game=game, events=events, width=5, handoffs=[],
                          attempt=dict(game=game), pending=[], duplicates=0, **summarize(events, [], 5, 0, []))
            rows.append(dict(game=game, health=dict(evidence=report), receipts=receipts))
        states = list(map(_evidence_state, rows))
        self.assertEqual(_combine_evidence(rows, states), evidence_batch(rows))
        self.assertEqual(evidence_batch(rows)["evidence"]["rates"]["issue_once"]["hits"], 4)
        self.assertNotIn("events", states[0])
        for wrong in (states[:-1], states[::-1], [*states, states[-1]], [states[0], states[0]]):
            with self.assertRaises(ValueError):
                _combine_evidence(rows, wrong)
        for change in (dict(actions=3), dict(last_prefix="a"), dict(stamps=states[0]["stamps"]), dict(stamps=set())):
            with self.assertRaises(ValueError):
                _combine_evidence(rows, [states[0], dict(states[1], **change)])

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

    def test_consistent_but_foreign_source_or_omitted_verifier(self):
        files = {"gap/ActionCognition/bin/serve.g": b"abc",
                 "scripts/v21_capture_identity.py": b'def verifier_identity(): return ("v22_evidence_effects.py",)',
                 "scripts/v22_evidence_effects.py": b"checker", "tests/bench/v22_source.py": b"benchmark"}
        source = sha256(b"".join(p.encode()+b"\0"+sha256(files[p]).digest() for p in sorted(files))).hexdigest()
        gap = sha256(("bin/serve.g="+sha256(b"abc").hexdigest()+"\n").encode()).hexdigest()
        launch = dict(launch_build=dict(source_sha256=source), native_action_category=dict(program=gap),
                      verifier=dict(scripts={"v22_evidence_effects.py": "x"}, benchmarks={"v22_source.py": "y"}))
        verify_source_tree(files, launch)
        with self.assertRaisesRegex(ValueError, "learning source"):
            verify_source_tree(dict(files, extra=b"drift"), launch)
        with self.assertRaisesRegex(ValueError, "GAP package"):
            verify_source_tree(files, dict(launch, native_action_category=dict(program="0"*64)))
        launch["verifier"]["scripts"].clear()
        with self.assertRaisesRegex(ValueError, "inventory"):
            verify_source_tree(files, launch)

    def test_scope_two_rejects_drift_or_omission_in_each_input_group(self):
        groups = {"scripts": ("scripts", ("v21_capture_identity.py", "v22_role_health.py")),
                  "benchmarks": ("tests/bench", ("v22_phase_consumption.py",)),
                  "observers": ("python/src/tddesc_tools", ("window_observer.py",)),
                  "configuration": ("config", ("v22_health_metrics.json",))}
        files = {"gap/ActionCognition/bin/serve.g": b"abc"}
        verifier = dict(scope_version=2)
        for group, (folder, names) in groups.items():
            verifier[group] = {}
            for name in names:
                data = b"\nVERIFIER_SCOPE = 2\n" if name == "v21_capture_identity.py" else name.encode()
                files[folder+"/"+name] = data
                verifier[group][name] = sha256(data).hexdigest()
        source = sha256(b"".join(p.encode()+b"\0"+sha256(files[p]).digest() for p in sorted(files))).hexdigest()
        gap = sha256(("bin/serve.g="+sha256(b"abc").hexdigest()+"\n").encode()).hexdigest()
        launch = dict(launch_build=dict(source_sha256=source), native_action_category=dict(program=gap), verifier=verifier)
        verify_source_tree(files, launch)
        for group in groups:
            for change in ("tamper", "omit"):
                wrong = deepcopy(launch)
                inventory = wrong["verifier"][group]
                name, _ = inventory.popitem()
                if change == "tamper":
                    inventory[name] = "0"*64
                with self.subTest(group=group, change=change), self.assertRaisesRegex(ValueError, "inventory"):
                    verify_source_tree(files, wrong)

    def test_earlier_charge_cannot_be_silently_refunded(self):
        seal = dict(commit="a", budget=4, games=["g"], verifier={"version": 1})
        attempts = [dict(attempt="initial", charged_actions=1, resets=1),
                    dict(attempt="transport-retry", charged_actions=3, resets=1)]
        row = dict(game="g", stages={}, receipts=dict(actions=3, resets=1),
                   original=dict(selected="transport-retry", attempts=attempts))
        paid = dict(actions=3, resets=1, diagnostic=dict(attempt="transport-retry", earlier_charges=1), win=False)
        batch = dict(complete=True, launch_identity=seal, commit="a", budget=4, verified=1, games=dict(g=paid),
                     actions=3, resets=1, earlier_charges=1, charged_actions=4,
                     collection_sealed=True, collection_rows=dict(g=row), verification=seal["verifier"],
                     original_publications=dict(g=dict(original=row["original"], stages={})))
        verify_batch_charges(batch, seal, [row])
        with self.assertRaisesRegex(ValueError, "displaced batch"):
            verify_batch_charges(dict(batch, verification={}), seal, [row])
        with self.assertRaisesRegex(ValueError, "batch ledger"):
            verify_batch_charges(dict(batch, charged_actions=3), seal, [row])
        paid["diagnostic"]["earlier_charges"] = 0
        with self.assertRaisesRegex(ValueError, "closed charges"):
            verify_batch_charges(batch, seal, [row])

    def test_collection_seal_is_separate_from_attempt_reports(self):
        # Contract fixtures only. The two physical reads have their own raw journal and Git tests.
        games = [f"game{i}" for i in range(25)]
        seal = dict(games=games, commit="a", budget=50, verifier={"v": 1})
        config = dict(stages=dict(public50=50))
        write(self.public/"manifest.json", dict(stage="public50", config=config, launch=seal))
        write(self.public/"captures/collection-start.json", seal)
        write(self.public/"checks/manifest.json", dict(seal, workers=1))
        rows, proofs, summaries = [], {}, {}
        for ordinal, game in enumerate(games, 1):
            events = [dict(event="e0", command="c0", action=[0], before=None), dict(verified(1), session=ordinal)]
            prefix = sha256(game.encode()).hexdigest()
            report = dict(version=1, game=game, actions=1, resets=1, events=events, width=5, handoffs=[],
                          attempt=dict(game=game), last_prefix=prefix, duplicates=0, pending=[],
                          **summarize(events, [], 5, 0, []))
            original = dict(selected="initial", attempts=[dict(attempt="initial", charged_actions=1, resets=1)])
            row = dict(game=game, health=dict(evidence=report), receipts=dict(last_prefix=prefix, actions=1, resets=1),
                       original=original, stages={})
            rows.append(row)
            proofs[game] = [dict(service=[ordinal, 1], charged_actions=1, traced_actions=1, proof=identity(report),
                                 selected=True, unconfirmed=0, complete=True)]
            summaries[game] = dict(actions=1, resets=1, diagnostic=dict(attempt="initial", earlier_charges=0), win=True)
            write(self.public/f"checks/{game}/status.json", row)
            write(self.public/f"checks/{game}/health.json", row["health"])
        write(self.public/"captures/collection-end.json", dict(ending=seal, rows=rows))
        write(self.public/"checks/collection.json", rows)
        batch = dict(complete=True, launch_identity=seal, commit="a", budget=50, verified=25, games=summaries,
                     actions=25, resets=25, earlier_charges=0, charged_actions=25, collection_sealed=True,
                     collection_rows={r["game"]: r for r in rows}, verification=seal["verifier"],
                     original_publications={r["game"]: dict(original=r["original"], stages={}) for r in rows})
        write(self.public/"checks/batch/summary.json", batch)
        module = "scripts.v22_evidence_effects."
        with (patch(module+"verified_build"),
              patch(module+"verify_attempt", side_effect=lambda root, row, launch: proofs[row["game"]])):
            result = verify_collection(self.public, rows)
            self.assertEqual(result["status"], "verified")
            self.assertEqual(result["rates"]["reread_equal"]["hits"], 25)
            self.assertEqual(result, verify_collection(self.public, rows, launch=seal))
            # Repeat the same checks against the four byte-exact documents
            # produced by the native public collector.
            from scripts.v22_collection_io import save_large
            seal.update(scope="bounded_diagnostics", step_health_version=1, window_storage="json-gzip-v2")
            save_large(self.public/"manifest.json", dict(stage="public50", config=config, launch=seal))
            save_large(self.public/"checks/manifest.json", dict(seal, workers=1))
            save_large(self.public/"captures/collection-start.json", seal)
            for row in rows:
                save_large(self.public/f"checks/{row['game']}/status.json", row)
            save_large(self.public/"checks/collection.json", rows)
            save_large(self.public/"captures/collection-end.json", dict(ending=seal, rows=rows))
            save_large(self.public/"checks/batch/summary.json", batch, ascii_only=True)
            self.assertEqual(dict(result, batch=identity(seal)), verify_collection(self.public, rows, launch=seal))
            self.assertEqual(rows[0]["health"]["evidence"]["tasks"]["75"]["state"], "awaiting_batch")
            from scripts.v22_collection_io import publish_rows, save_health
            seal.update(health_reference_version=1, effect_review_version=1)
            save_large(self.public/"manifest.json", dict(stage="public50", config=config, launch=seal))
            save_large(self.public/"checks/manifest.json", dict(seal, workers=1))
            save_large(self.public/"captures/collection-start.json", seal)
            for row in rows:
                game = row["game"]
                row["receipts"].update(game=game)
                row["health"].update(version=1, game=game, actions=1, chain=identity(row))
                row["health_reference"] = save_health(self.public/f"checks/{game}/health.json", row, seal)
                del row["health"]
                save_large(self.public/f"checks/{game}/status.json", row)
            publish_rows(self.public, rows)
            publish_rows(self.public, rows, ending=seal)
            save_large(self.public/"checks/batch/summary.json", batch, ascii_only=True)
            self.assertEqual(dict(result, batch=identity(seal)), verify_collection(self.public, rows, launch=seal))
            self.assertFalse(any("health" in row for row in rows))
            selected = proofs[games[0]][0]
            saved_proof = selected["proof"]
            selected["proof"] = proofs[games[-1]][0]["proof"]
            with self.assertRaisesRegex(ValueError, "changed independent game proof"):
                verify_collection(self.public, rows)
            selected["proof"] = saved_proof
            # A discarded RESET is never a second completed attempt. Its missing
            # receipt must still invalidate the entire batch, even with no action charge.
            retry = dict(service=[26, 1], charged_actions=0, traced_actions=0, proof=None,
                         selected=False, unconfirmed=1, complete=False)
            proofs[games[-1]].insert(0, retry)
            self.assertEqual(verify_collection(self.public, rows)["status"], "incomplete")
            retry["unconfirmed"] = 0
            closed = verify_collection(self.public, rows)
            self.assertEqual(closed["status"], "verified")
            self.assertEqual(closed["rates"]["attempt_complete"]["hits"], 25)
            self.assertEqual(closed["rates"]["reread_equal"]["hits"], 25)
            proofs[games[-1]][0]["service"] = [1, 1]
            with self.assertRaisesRegex(ValueError, "reused native process"):
                verify_collection(self.public, rows)
            write(self.public/f"checks/{games[0]}/health.json", {})
            with self.assertRaisesRegex(ValueError, "replaced game report"):
                verify_collection(self.public, rows)
