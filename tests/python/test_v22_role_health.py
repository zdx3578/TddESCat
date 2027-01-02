"""Fallback opportunities, actual consumers and subsequent signed responses."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from scripts.v22_health import identity
from scripts.v22_health_catalog import live_rates
from scripts.v22_health_review import Review
from scripts.v22_receipts import position_feedback, position_recovery
from scripts.v22_role_health import RoleHealth


FIXTURES = Path(__file__).parents[1]/"fixtures"


class RoleTests(TestCase):
    def setUp(self):
        self.public = Path(self.enterContext(TemporaryDirectory()))
        self.roles = RoleHealth(self.public)
        self.case = json.loads((FIXTURES/"v22_position_recovery.json").read_bytes())

    def post(self, key, before, action, prior, data, decision=None, status="continuous"):
        event = dict(event_id=key, before_ref=before, completion="confirmed", action=action)
        counts, signals = Counter(), {}
        detail = self.roles.consume(event, decision or {}, prior, data, status, counts, signals)
        return detail, counts, signals

    def positions(self):
        self.roles.clear()
        rows = self.case["sources"]
        first = rows["2"]["prior"]
        self.post("1", "0", dict(id=6, x=1, y=1), first, first)
        for key in sorted(rows, key=int):
            row = rows[key]
            following = rows.get(str(int(key)+1), self.case)["prior"]
            self.post(key, row["before"], row["action"], row["prior"], following)
        decision = deepcopy(self.case["decision"])
        action = decision["task_arbitration"]["candidates"][0]["action"]
        return dict(key="next", before=self.case["before"], action=action, prior=self.case["prior"],
                    data=deepcopy(self.case["prior"]), decision=decision)

    def test_rebuilt_opportunity_is_not_a_control_grant(self):
        for reason in ("changed", "held", "superseded", "not_selected", "level_boundary"):
            packet = self.positions()
            if reason == "changed":
                packet["data"]["frame"][-1][3][4] = 0
            elif reason == "superseded":
                packet["action"] = dict(packet["action"], x=0)
            elif reason == "not_selected":
                packet["decision"]["task_arbitration"]["choice"] = dict(reason="other")
            elif reason == "level_boundary":
                packet["status"] = reason
            detail, counts, signals = self.post(**packet)
            result = detail["position"]
            self.assertEqual(result["state"], reason)
            self.assertFalse(result["control"])
            self.assertEqual(counts["role_position_opportunity"], 1)
            self.assertEqual(counts["role_position_consumed"], 1)
            self.assertEqual(counts["role_position_issued"], int(reason not in ("superseded", "not_selected")))
            self.assertEqual(counts["role_position_answered"], int(reason in ("changed", "held")))
            self.assertEqual("role_position_reviewed" in signals, reason != "level_boundary")
            rates = live_rates(counts)
            self.assertEqual(rates["position_read"]["hits"], 1)
            self.assertEqual(rates["position_offer"]["hits"], 1)
            self.assertEqual(rates["position_chosen"]["rate"], float(reason != "not_selected"))
            self.assertEqual(rates["position_dispatch"]["trials"], int(reason != "not_selected"))
            self.assertEqual(rates["position_feedback"]["hits"], int(reason in ("held", "changed")))
            self.assertEqual(rates["position_feedback"]["trials"], counts["role_position_issued"])
            if reason in ("changed", "held"):
                self.assertEqual(result["feedback"]["changed"], reason == "changed")

    def test_earlier_gate_wins_even_with_unselected_confirmation(self):
        for cause in ("exact_binding", "confirmation", "locked"):
            packet = self.positions()
            decision = packet["decision"]
            domain = decision["operational_domain"]
            if cause == "exact_binding":
                domain["offers"].append(dict(command=[6, 0, 0], admitted=True))
            elif cause == "locked":
                domain["stamp"]["locked"] = True
            else:
                decision["task_arbitration"]["candidates"].append(dict(source="repeat_confirmation"))
            with self.assertRaises(ValueError):
                self.post(**packet)
            del decision["position_recovery"]
            decision["task_arbitration"] = dict(choice=dict(reason="other"),
                candidates=[dict(source="repeat_confirmation")] if cause == "confirmation" else [])
            result, counts, signals = self.post(**packet)
            self.assertEqual(result["position"]["state"], cause)
            self.assertFalse(counts["role_position_opportunity"] or signals)

    def test_position_cache_shares_images_without_sharing_credit(self):
        packet = self.positions()
        args = dict(self.case, sources=self.roles.sources)
        self.assertEqual(position_recovery(**args, project=self.roles.project), position_recovery(**self.case))
        self.assertEqual(position_recovery(**args, project=self.roles.project), position_recovery(**self.case))
        self.assertGreater(self.roles.project.cache_info().hits, 0)
        other = dict(self.roles.sources)
        other["2"] = dict(other["2"], action=dict(id=6, x=9, y=7))
        with self.assertRaises(ValueError):
            position_recovery(**dict(args, sources=other), project=self.roles.project)
        self.roles.clear()
        self.assertEqual(self.roles.project.cache_info().currsize, 0)
        with self.assertRaises(ValueError):
            self.post(**packet)

    def test_next_location_consumes_only_a_previously_selected_answer(self):
        follow = json.loads((FIXTURES/"v22_position_reuse.json").read_bytes())
        for selected in (True, False):
            packet = self.positions()
            packet.update(key=follow["before"], data=follow["prior"])
            if not selected:
                # Same issued coordinates and same observed image, another supplier.
                packet["decision"]["task_arbitration"]["choice"] = dict(reason="other")
            before = self.post(**packet)[0]["position"]
            self.assertFalse(before["reused"])
            self.assertNotEqual(packet["action"], follow["action"])
            target = deepcopy(follow["prior"])
            target["frame"][-1][3][4] = 0
            detail, counts, _ = self.post(key="15", data=target, **follow)
            after = detail["position"]
            self.assertEqual(after["state"], "changed")
            self.assertEqual(counts["role_position_reused"], int(selected))
            self.assertEqual(len(after["reused"]), int(selected))
            if selected:
                use, = after["reused"]
                self.assertEqual((use["event"], use["question"], use["changed"]),
                                 (follow["before"], before["selected"]["question"], False))
                self.assertNotEqual(use["question"], after["selected"]["question"])
                self.assertNotEqual(use["root"], before["prefix"])
                self.assertEqual(use["root"], after["prefix"])

    def test_review_verifies_the_same_question_even_at_a_boundary(self):
        packet = self.positions()
        detail, counts, _ = self.post(**packet, status="level_boundary")
        shared = dict(step=1, event="next", boundary="level_boundary")
        measured = dict(shared, counts=counts,
                        details=dict(role_recovery=detail, decision="sealed", capacity=dict(before_action=None)))
        (self.public/"learning").mkdir()
        (self.public/"learning/session.json").write_text(json.dumps(dict(frozen=True, scoped_use_version=5)))
        review = Review(self.public, 5)
        review.observer = SimpleNamespace(consume=lambda *_: measured)
        independent = position_recovery(**self.case)
        independent["feedback"] = position_feedback(independent, packet["prior"], 6, packet["action"], None)
        actual = dict(shared, decision="sealed", position_recovery=independent)
        ledger = SimpleNamespace(rows=[actual])
        review.check(None, None, None, None, None, ledger)
        for field, alteration in dict(prefix="other", questions=[], chosen=False, feedback=None,
                                       reused=[{}], control=0).items():
            actual["position_recovery"] = dict(independent, **{field: alteration})
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "different position"):
                review.check(None, None, None, None, None, ledger)
        del actual["position_recovery"]
        with self.assertRaisesRegex(ValueError, "different position"):
            review.check(None, None, None, None, None, ledger)

    def test_boundary_preserves_the_observed_port_without_previous_samples(self):
        packet = self.positions()
        self.roles.clear()
        prior = dict(packet["prior"], action_input=dict(id=5))
        self.post("new", "boundary", dict(id=6, x=1, y=2), prior, packet["data"])
        self.assertEqual(list(self.roles.sources), ["new"])
        self.assertEqual(self.roles.sources["new"]["previous"], 5)

    def guard(self, *, changed_shape=False, isolate_first=False, restart_first=False):
        raw = json.loads((FIXTURES/"v22_guard_recovery.json").read_bytes())
        cert = raw["pair"][1]["certificate"]
        # Bind the three public shape witnesses to consecutive events.
        views = [dict(frame=[raw["frames"]["before"+letter]], available_actions=[1, 2], game_id="scene",
                      guid="s", levels_completed=0, state="NOT_FINISHED") for letter in "abc"]
        target = deepcopy(views[-1])
        if changed_shape:
            target["frame"][-1][2][4] = 9
        for i, key in enumerate("abc"):
            before = "0ab"[i]
            if restart_first and key == "b":
                views[i] = self.restart(before, views[i])
                before = "restart"
            if isolate_first and key == "b":
                prior = views[i]
                views[i] = dict(prior, action_input=dict(id=7))
                self.isolate("gap", before, prior, views[i])
                before = "gap"
            for j, row in enumerate(cert["comparison"]):
                if row["event_ref"] == key:
                    row["before_ref"] = before
                    for view in cert["incidence_views"]:
                        view["operands"][j]["before"] = before
            self.post(key, before, dict(id=1), views[i], views[i+1] if i < 2 else target)
        ref = identity(cert)
        path = self.public/"publication/constructed"/(ref+".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(certificate_sha256=ref, certificate=cert)))
        definitions = [row["entry"]["stable_id"] for row in cert["candidates"]]
        reading = dict(certificate_sha256=ref, truth="proven", definition_ids=definitions)
        call = dict(certificate=ref, definition=definitions[0], support=[[3, 2, 9]], truth="proven")
        action = dict(id=1)
        claim = dict(action=action, before_ref="c", query_ref="test", relation_reads=[call])
        decision = dict(candidates=[dict(action=action, relation_reads=[reading])], effect_declarations=[claim])
        return dict(key="next", before="c", action=action, prior=target, data=deepcopy(target), decision=decision)

    def test_guard_recheck_and_same_receipt_deduplication(self):
        packet = self.guard()
        packet["data"]["frame"][-1][2][3] = 0
        detail, counts, signals = self.post(**packet)
        self.assertEqual((counts["role_vector_consumed"], counts["role_vector_issued"],
                          counts["role_vector_observed"]), (1, 1, 1))
        proof, = detail["vector"]["proofs"]
        self.assertEqual(len(proof["consumers"]), 2)
        self.assertEqual(proof["consumers"][-1]["response"]["changed"], 1)
        self.assertIsNone(proof["prior_event"])
        self.assertTrue(signals["role_vector_bound"])
        self.assertFalse(detail["vector"]["control"])
        with self.assertRaises(ValueError):
            self.post(**packet)

    def isolate(self, key, before, prior, after):
        event = dict(event_id=key, before_ref=before, completion="confirmed", action=dict(id=7))
        self.post(key, before, event["action"], prior, after, status="isolated")
        self.roles.clear(isolated=(event, prior, after))

    def isolated_guard(self, **changes):
        packet = self.guard()
        self.post(**packet)
        prior = packet["data"]
        after = dict(prior, action_input=dict(id=7), **changes)
        self.isolate("cut", "next", prior, after)
        packet["decision"]["effect_declarations"][0]["before_ref"] = "cut"
        return dict(packet, key="again", before="cut", prior=after)

    def restart(self, before, prior, **changes):
        terminal = dict(event_id="lost", before_ref=before, action=dict(id=2), completion="confirmed")
        end = dict(prior, state="GAME_OVER", action_input=dict(id=2))
        self.post("lost", before, terminal["action"], prior, end, status="terminal")
        self.roles.clear(terminal=(terminal, prior, end))
        self.assertFalse(self.roles.events or self.roles.reads or self.roles.sources or self.roles.witnesses)
        reset = dict(event_id="restart", before_ref="lost", completion="confirmed", action=dict(id=0))
        data = dict(prior, full_reset=False, action_input=dict(id=0))
        data.update(changes)
        self.roles.clear(restart=(reset, end, data))
        return data

    def test_same_trial_restart_separates_guard_witnesses_from_command_history(self):
        packet = self.guard(restart_first=True)
        self.assertEqual(list(self.roles.events), ["b", "c"])
        self.assertEqual(set(self.roles.witnesses), {"a", "restart"})
        self.assertEqual(self.roles.sources["b"]["previous"], 0)
        detail, counts, signals = self.post(**packet)
        self.assertTrue(signals["role_vector_bound"])
        self.assertEqual((counts["role_vector_observed"], counts["role_vector_reused"]), (1, 0))
        self.assertFalse(detail["vector"]["control"])

    def test_same_session_restart_retains_terminal_input_only_as_comparison(self):
        packet = self.guard()
        after = self.restart("c", packet["prior"])
        self.assertEqual(self.roles.terminal_inputs["lost"], dict(before_ref="c", completion="confirmed", action=dict(id=2)))
        self.assertNotIn("lost", self.roles.observations)
        self.assertNotIn("lost", self.roles.witnesses)
        self.assertFalse(self.roles.sources or self.roles.events or self.roles.reads)
        self.assertEqual(self.roles.previous, 0)
        self.assertEqual(self.roles.witnesses["restart"]["action"], {"id": 0})
        with self.assertRaisesRegex(ValueError, "inconsistent role prefix"):
            self.post("lost", "restart", dict(id=2), after, after)

    def test_explicit_restart_never_resumes_position_or_consumption(self):
        packet = self.guard()
        self.post(**packet)
        data = self.restart("next", packet["data"])
        self.assertFalse(self.roles.sources or self.roles.events or self.roles.reads)
        packet["decision"]["effect_declarations"][0]["before_ref"] = "restart"
        replay = dict(packet, before="restart", key="fresh", prior=data)
        detail, counts, signals = self.post(**replay)
        self.assertIsNone(detail["vector"]["proofs"][0]["prior_event"])
        self.assertEqual((counts["role_vector_reused"], self.roles.sources["fresh"]["previous"]), (0, 0))
        self.assertFalse(detail["vector"]["control"])
        for change in (dict(full_reset=True), dict(full_reset=None), dict(state="WIN"), dict(game_id="other"),
                       dict(guid="another"), dict(levels_completed=1), dict(frame=[[[1]]])):
            self.roles.clear()
            packet = self.guard()
            data = self.restart("c", packet["prior"], **change)
            packet["decision"]["effect_declarations"][0]["before_ref"] = "restart"
            self.assertFalse(self.roles.witnesses or self.roles.events or self.roles.observations or
                             self.roles.terminal_inputs)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "future or withdrawn"):
                self.post(**dict(packet, key="fresh", prior=data, before="restart"))

    def test_restart_requires_the_original_terminal_and_immediate_confirmed_reset(self):
        for change in (dict(before_ref="other"), dict(completion="unknown"), dict(action=dict(id=1)),
                       dict(event_id="a")):
            self.roles.clear()
            prior = self.guard()["prior"]
            terminal = dict(event_id="lost", before_ref="c", action=dict(id=2), completion="confirmed")
            end = dict(prior, state="GAME_OVER", action_input=dict(id=2))
            self.post("lost", "c", terminal["action"], prior, end, status="terminal")
            self.roles.clear(terminal=(terminal, prior, end))
            event = dict(event_id="restart", before_ref="lost", completion="confirmed", action=dict(id=0))
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "restart"):
                self.roles.clear(restart=(dict(event, **change), end, dict(prior, full_reset=False)))

    def test_isolation_retains_guard_witnesses_without_transferring_consumption(self):
        packet = self.isolated_guard()
        self.assertFalse(self.roles.sources or self.roles.events or self.roles.reads)
        detail, counts, signals = self.post(**packet)
        proof, = detail["vector"]["proofs"]
        self.assertIsNone(proof["prior_event"])
        self.assertTrue(signals["role_vector_bound"])
        self.assertEqual((counts["role_vector_observed"], counts["role_vector_reused"]), (1, 0))
        self.assertEqual(self.roles.sources["again"]["previous"], 7)
        with self.assertRaisesRegex(ValueError, "inconsistent role prefix"):
            self.post("a", "again", dict(id=1), packet["data"], packet["data"])

    def test_one_guard_can_compare_samples_on_both_sides_of_an_isolation(self):
        packet = self.guard(isolate_first=True)
        self.assertEqual(list(self.roles.events), ["b", "c"])
        self.assertEqual(self.roles.sources["b"]["previous"], 7)
        detail, counts, signals = self.post(**packet)
        self.assertEqual(counts["role_vector_observed"], 1)
        self.assertTrue(signals["role_vector_bound"])
        self.assertFalse(detail["vector"]["control"])

    def test_isolation_rejects_a_forged_predecessor_or_barrier(self):
        packet = self.isolated_guard()
        packet["prior"]["frame"][-1][1][0] ^= 1
        with self.assertRaisesRegex(ValueError, "inconsistent role prefix"):
            self.post(**packet)
        for event in (dict(event_id="later", before_ref="cut", action=dict(id=1), completion="confirmed"),
                      dict(event_id="later", before_ref="cut", action=dict(id=7), completion="pending"),
                      dict(event_id="later", before_ref="a", action=dict(id=7), completion="confirmed")):
            with self.subTest(event=event), self.assertRaisesRegex(ValueError, "isolated role prefix"):
                self.roles.clear(isolated=(event, packet["prior"], packet["data"]))

    def test_isolation_never_admits_the_barrier_or_a_future_witness(self):
        packet = self.isolated_guard()
        original, = (self.public/"publication/constructed").glob("*.json")
        for source in ("cut", "again", "future"):
            cert = json.loads(original.read_bytes())["certificate"]
            cert["comparison"][0]["event_ref"] = source
            ref = identity(cert)
            (original.parent/(ref+".json")).write_text(json.dumps(dict(certificate_sha256=ref, certificate=cert)))
            decision = packet["decision"]
            decision["candidates"][0]["relation_reads"][0]["certificate_sha256"] = ref
            decision["effect_declarations"][0]["relation_reads"][0]["certificate"] = ref
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "future or withdrawn"):
                self.post(**packet)

    def test_isolation_cannot_hide_a_changed_domain(self):
        for changes in (dict(full_reset=True), dict(guid="other"), dict(levels_completed=1),
                        dict(game_id="new"), dict(state="WIN"), dict(frame=[[[2]]])):
            self.roles.clear()
            packet = self.isolated_guard(**changes)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "future or withdrawn"):
                self.post(**packet)

    def test_partial_second_binding_cannot_borrow_the_first_members(self):
        packet = self.guard()
        claim, = packet["decision"]["effect_declarations"]
        second = deepcopy(claim)
        second["query_ref"] = "another_reader"
        second["relation_reads"][0]["support"] = []
        packet["decision"]["effect_declarations"].append(second)
        detail, counts, signals = self.post(**packet)
        self.assertEqual(counts["role_vector_observed"], 1)
        self.assertFalse(signals["role_vector_bound"])
        rates = live_rates(counts)
        self.assertEqual(rates["vector_dispatch"]["trials"], 1)
        self.assertEqual(rates["vector_members"]["rate"], 0.5)
        self.assertEqual(rates["vector_binding"]["rate"], 0.0)

    def test_guard_rank_is_not_an_issued_query(self):
        packet = self.guard()
        del packet["decision"]["effect_declarations"]
        detail, counts, signals = self.post(**packet)
        self.assertEqual(detail["vector"]["state"], "ranking_only")
        self.assertFalse(counts["role_vector_issued"] or counts["role_vector_observed"] or signals)
        self.assertIsNone(live_rates(counts)["vector_binding"]["rate"])
        self.assertEqual(live_rates(counts)["vector_dispatch"]["rate"], 0.0)
        detail, counts, _ = self.post(**dict(packet, before="next", key="reused"))
        self.assertEqual(detail["vector"]["proofs"][0]["prior_event"], "next")
        self.assertEqual(counts["role_vector_reused"], 1)

    def test_partial_or_unknown_member_receipts_do_not_confirm_rebinding(self):
        packet = self.guard(changed_shape=True)
        detail, counts, signals = self.post(**packet)
        self.assertEqual(detail["vector"]["state"], "partial_binding")
        self.assertFalse(counts["role_vector_observed"])
        self.assertFalse(signals["role_vector_bound"])
        self.roles.clear()
        packet = self.guard()
        reading = packet["decision"]["effect_declarations"][0]["relation_reads"][0]
        reading.update(truth="unknown_truth", support=None)
        detail, counts, signals = self.post(**packet)
        self.assertEqual(detail["vector"]["state"], "unbound")
        self.assertFalse(counts["role_vector_observed"] or signals)

    def test_absent_or_changed_guard_certificate_is_never_credited(self):
        packet = self.guard()
        path, = (self.public/"publication/constructed").glob("*.json")
        body = json.loads(path.read_bytes())
        body["certificate"]["role_recall"]["control"] = True
        path.write_text(json.dumps(body))
        with self.assertRaisesRegex(ValueError, "changed role certificate"):
            self.post(**packet)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.post(**packet)

    def test_guard_loses_eligibility_after_reset_or_mismatched_proof(self):
        packet = self.guard()
        claim = packet["decision"]["effect_declarations"][0]
        claim["relation_reads"][0]["support"][0][2] = 8
        with self.assertRaises(ValueError):
            self.post(**packet)
        claim["relation_reads"][0]["support"][0][2] = 9
        self.roles.clear()
        with self.assertRaises(ValueError):
            self.post(**packet)
