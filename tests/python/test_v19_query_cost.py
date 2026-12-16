import copy
from collections import Counter
import unittest

from scripts.v19_meter_roles import partition_inputs
from scripts.v19_query_cost import (GroupEvidence, PortExpansion, check_query_composition, checkpoint_profile,
                                    action_frame_cost, declaration_pressure, diagnose_expansion,
                                    motion_evidence, query_counts, wire)
from tests.bench.v14_computation_process import canonical


class QueryCostTests(unittest.TestCase):
    def setUp(self):
        self.action = dict(id=1)
        self.rows = []
        self.check = dict(event_ref="receipt", effect_query_checks=[],
                          coverage=dict(action=self.action, before="before", queries=[]))
        for i, verdict in enumerate(("supported", "refuted")):
            binding = dict(action=self.action, before_ref="before", binding=[4, 5], context="a",
                           definition_version="v", phase=-1, window="final",
                           obligation=dict(definition=str(i), port=1))
            common = dict(query_ref=canonical(binding), definition=str(i), definition_version="v",
                          channel="count-a", context="a")
            details = dict(common, phase=-1, window="final", semantic_digest="digest", qualification=str(i))
            self.rows.append(dict(details, operand=[4, 5], before_ref="before", action=self.action, binding=None,
                                  expression=dict(code=str(i)), predicate="p", semantics="total", holds=True,
                                  value=4, reads=["a", "b"] if i == 0 else ["b", "a"], source_slice=None, port=1))
            self.check["coverage"]["queries"].append(dict(common, role=[4, 5], guard="p",
                semantics="total", expected=4, asserted=True, pre_action_references=self.rows[-1]["reads"],
                verdict=verdict))
            self.check["effect_query_checks"].append(dict(details, event="receipt", status=verdict))

    def test_sealed_coverage_view_recovers_all_queries_and_rejects_substitution(self):
        from scripts.v14_public_prefix import coverage_triples

        sha = "a" * 64
        original = query_counts(self.rows, self.check, "before", self.action, "receipt")
        units = self.check["coverage"]["queries"]
        self.check["coverage"]["queries"] = dict(format="sealed-effect-coverage/v1",
                                                  decision_sha256=sha, count=len(self.rows))
        self.assertEqual(units, [u for _, _, u in coverage_triples(self.rows, self.check, sha)])
        self.assertEqual(original, query_counts(iter(self.rows), self.check, "before", self.action, "receipt",
                                                 decision_sha256=sha))
        for rows, decision in ((self.rows, None), (self.rows, "f" * 64), (self.rows[::-1], sha),
                               (self.rows[:-1], sha), ([self.rows[0]] * 2, sha)):
            with self.assertRaises(ValueError):
                list(coverage_triples(rows, self.check, decision))
        self.check["coverage"]["queries"]["count"] += 1
        with self.assertRaises(ValueError):
            list(coverage_triples(self.rows, self.check, sha))

    def test_shared_inputs_keep_conflicting_verdicts_and_separate_obligations(self):
        result = query_counts(iter(self.rows), self.check, "before", self.action, "receipt")
        self.assertEqual(result["families"], {"count": 2})
        self.assertEqual(result["family_statuses"]["count"], {"supported": 1, "refuted": 1})
        self.assertEqual((result["queries"], result["distinct"]["reads"], result["receipt_sets"]), (2, 2, 1))
        self.assertEqual((result["channel_operands"], result["channel_operand_binding_values"]), (1, 1))

    def test_grouping_keeps_mixed_unread_and_cross_group_disagreement(self):
        evidence = GroupEvidence()
        row = self.rows[0]
        for event, group in [("a", "g"), ("b", "g"), ("c", "h"), ("d", "g"), ("e", "g")]:
            evidence.register(event, group)
        for event, status in [("a", "supported"), ("b", "refuted"), ("c", "unknown"),
                              ("d", "supported"), ("e", "inapplicable")]:
            evidence.observe(event, row, status)
        evidence.observe("a", self.rows[1], "supported")
        evidence.observe("c", self.rows[1], "refuted")
        result = evidence.report()
        self.assertEqual(result["claims"], 2)
        self.assertEqual(result["groups_per_claim"], {"2": 2})
        self.assertEqual(result["claim_groups"], 4)
        self.assertEqual(result["claims_with_both_answers"], 2)
        self.assertEqual(result["verdict_sets"],
                         {"supported+refuted+inapplicable": 1, "supported": 1, "refuted": 1, "unknown": 1})
        self.assertEqual(result["query_read_overlap"], {"overlap": 5, "disjoint_recorded_reads": 2})

    def test_cartesian_expansion_distinguishes_missing_and_repeated_cells(self):
        expansion = PortExpansion()
        for predicate, code in [("a", "1"), ("b", "2"), ("b", "2"), ("a", "2")]:
            expression = dict(code=code, ports=["definition-role/a"], guard=[["definition-role/b", 1]])
            q = dict(self.rows[0], predicate=predicate, expression=expression)
            expansion.observe(q, wire(expression), wire(q["operand"]))
        row, = expansion.report()["ports"]
        self.assertEqual((row["guards"], row["expressions"], row["semantics"]), (2, 2, 1))
        self.assertEqual((row["grid"], row["occupied"], row["queries"]), (4, 3, 4))
        self.assertEqual((row["role_inputs"], row["role_guards"]), (2, 2))
        self.assertEqual(row["role_input_queries"], 4)
        self.assertTrue(row["single_prediction"])
        expansion.observe(dict(q, value=None, phase=2), wire(expression), wire(q["operand"]))
        self.assertEqual(expansion.report()["scoped_ports"], 2)
        self.assertEqual(expansion.report()["single_prediction_queries"], 4)

    def test_single_action_uses_last_predecessor_and_all_reply_phases(self):
        base = [[2, 0, 2], [0, 0, 0]]
        flash = [[0, 0, 2], [0, 0, 0]]
        before = dict(game_id="g", guid="a", state="NOT_FINISHED", available_actions=[1],
                      levels_completed=2, frame=[flash, base])
        event = dict(action=self.action, before_ref="a", event_id="b", response_blob="r",
                     frame_shapes=[[2, 3], [2, 3]])
        reply = dict(before, frame=[flash, base])
        row = action_frame_cost(event, before, reply)
        self.assertEqual(row["changed_from_before"], [1, 0])
        self.assertEqual(row["restoration"]["status"], "full")
        partial = action_frame_cost(dict(event, frame_shapes=[[2, 3]]*3), before,
                                    dict(reply, frame=[flash, flash, [[2, 0, 1], [0, 0, 0]]]))["restoration"]
        self.assertEqual((partial["status"], partial["returned"]), ("partial", 1))
        self.assertEqual([p["returned"] for p in partial["phases"]], [1, 1, 0])
        self.assertEqual(partial["regions"][0]["correspondence"], "same_footprint")
        merged = action_frame_cost(event, before, dict(reply, frame=[flash, [[2, 2, 2], [0, 0, 0]]]))
        self.assertEqual(merged["restoration"]["regions"][0]["correspondence"], "unresolved")
        self.assertEqual((row["before_regions"], row["before_shapes"]), (3, 2))
        self.assertEqual((row["final_changed_pixels"], row["max_changed_over_predecessor"]), (0, 1))
        single = action_frame_cost(dict(event, frame_shapes=[[2, 3]]), before, dict(reply, frame=[flash]))
        self.assertEqual(single["changed_from_before"], [1])
        self.assertEqual(single["restoration"]["status"], "none")
        for changed, status in [(dict(full_reset=True), "reset"), (dict(guid="b"), "different_session"),
                                (dict(levels_completed=3), "level_boundary"), (dict(state="WIN"), "terminal"),
                                (dict(game_id="c"), "different_game")]:
            row = action_frame_cost(event, before, dict(reply, **changed))
            self.assertEqual(row["status"], status)
            self.assertEqual(row["restoration"]["status"], "incomparable")
            self.assertEqual(row["changed_from_before"], [None, None])
            self.assertIsNone(row["max_changed_over_predecessor"])
        row = action_frame_cost(dict(event, frame_shapes=[[1, 1], [2, 3]]), before,
                                dict(reply, frame=[[[1]], base]))
        self.assertEqual(row["status"], "unaligned")
        self.assertIsNone(row["final_changed_pixels"])

    def test_spatial_evidence_keeps_missing_and_companion_offers_separate(self):
        decision = dict(action=self.action, spatial_experiment=dict(id=1, destination=[5, 0]))
        check = dict(coverage=dict(decision_source="relation"))
        self.assertIsNone(motion_evidence(decision, check, "e")["matched"])
        check["spatial_feedback"] = dict(event="e", after=[5, 0])
        fact = motion_evidence(decision, check, "e")
        self.assertTrue(fact["matched"])
        self.assertFalse(fact["spatial_primary"])
        self.assertIsNone(motion_evidence(dict(decision, action=dict(id=2)), check, "e")["matched"])
        self.assertIsNone(motion_evidence(dict(action=self.action), check, "e")["matched"])
        with self.assertRaises(ValueError):
            motion_evidence(decision, check, "other")

    def test_dispatch_summary_must_match_actual_role_inputs_with_multiplicity(self):
        self.rows[0]["expression"] = dict(ports=["definition-role/a", "definition-role/b"])
        usage = Counter()
        counts = query_counts(self.rows, self.check, "before", self.action, "receipt", role_sets=usage)
        self.assertEqual(usage, {("definition-role/a", "definition-role/b"): 1})
        summary = dict(queries=2, count_queries=2, translations=0, role_count_queries=1)
        check_query_composition({}, counts)
        check_query_composition(dict(query_composition=summary), counts)
        for error in (True, 2, 0):
            with self.assertRaises(ValueError):
                check_query_composition(dict(query_composition=dict(summary, role_count_queries=error)), counts)

    def test_count_sources_require_a_unique_observed_template_and_a_readable_meter(self):
        frame = [[0] * 9 for _ in range(6)]
        frame[1][1:7] = [3, 3, 7, 7, 7, 7]
        frame[3][2] = 5
        binding = dict(face=dict(box=dict(x=1, y=1, width=6, height=1), fill=7, rim=0,
                                 source="before"), blank=3, from_end=True)
        catalog = {}

        def role(port, shape):
            name = "definition-role/producer/" + canonical([port, shape])
            catalog[name] = dict(parent="producer", port=port, template=shape, observed_at="event")
            return name

        a, b = (role(i, [[0, 0, 3], [1, 0, 3]]) for i in [1, 2])
        c = role(3, [[0, 0, 5]])
        usage = {(a,): 18, (b,): 11, (c,): 4, (b, c): 2, ("absent",): 1}

        def report(current=frame):
            return partition_inputs(usage, catalog, [binding], {"event": "before"}, lambda key: frame, current)

        r = report()
        self.assertEqual(r["queries"], dict(display=29, outside=4, mixed=2, unknown=1))
        self.assertEqual(r["roles"]["display"], 2)
        self.assertEqual(r["distinct_templates"]["display"], 1)
        self.assertEqual(r["absent_display_queries"], 0)
        shorter = copy.deepcopy(frame)
        shorter[1][3] = 3
        self.assertEqual(report(shorter)["absent_display_queries"], 29)
        self.assertEqual(report(shorter)["absent_display_roles"], 2)
        frame[4][4:6] = [3, 3]
        self.assertEqual(report()["queries"], dict(outside=4, unknown=32))
        frame[4][4:6] = [0, 0]
        frame[1][4] = 3
        self.assertEqual(report()["queries"], dict(outside=4, unknown=32))
        frame[1][4] = 7
        catalog[a]["observed_at"] = "future"
        self.assertEqual(report()["queries"]["unknown"], 19)
        catalog[b]["port"] = 7
        with self.assertRaises(ValueError):
            report()

    def test_expansion_review_counts_actual_role_queries_and_keeps_motion_independent(self):
        expansion = PortExpansion()
        def add(role, guard, semantic, value):
            expr = dict(ports=["definition-role/x"] if role else [])
            q = dict(self.rows[0], predicate=guard, expression=expr, semantics=semantic, value=value)
            expansion.observe(q, wire(expr), wire(q["operand"]))

        def report(event, n, landing):
            return dict(event=event, queries=n, expansion=expansion.report(), families={"count": n},
                        motion=dict(destination=[0, 0], landing=landing,
                                    matched=None if landing is None else landing == [0, 0]))

        add(False, "a", "total", 1)
        add(True, "b", "sufficient", 1)
        a = report("a", 2, [4, 5])
        add(True, "a", "total", 1)
        b = report("b", 3, [0, 0])
        add(True, "b", "total", 2)
        c = report("c", 4, None)
        high, middle, low = diagnose_expansion([a, b, c])
        self.assertEqual((high["step"], high["change"], high["role_grid_queries"]), (3, 1, 3))
        self.assertEqual(high["review"], ["role_input_guard_semantics_product",
                                          "retain_distinct_or_unread_predictions", "inspect_missing_spatial_feedback"])
        self.assertEqual(middle["review"], ["role_input_guard_semantics_product",
                                            "check_exact_frozen_inputs_before_sharing"])
        self.assertEqual(low["review"], ["check_exact_frozen_inputs_before_sharing",
                                         "check_role_binding_and_motion_conditions"])
        b["count_role_sources"] = dict(queries=dict(display=2, mixed=1))
        self.assertIn("review_meter_and_discrete_count_overlap", diagnose_expansion([b])[0]["review"])
        b["count_role_sources"].update(absent_display_queries=2)
        a["frame_evidence"] = dict(status="readable", before_regions=4, response="a", final_changed_pixels=1)
        b["frame_evidence"] = dict(status="readable", before_regions=5, before_response="a", response="b",
                                   final_changed_pixels=0, max_changed_over_predecessor=2)
        review = diagnose_expansion([a, b])[0]["review"]
        self.assertIn("verify_transient_return", review)
        self.assertIn("trace_absent_inputs_growing_faster_than_regions", review)
        b["frame_evidence"]["before_response"] = "reset"
        self.assertNotIn("trace_absent_inputs_growing_faster_than_regions", diagnose_expansion([a, b])[0]["review"])

    def test_count_factors_require_the_entire_product_and_match_the_selected_command(self):
        grid = dict(channel="count-key", queries=8, guards=2, expressions=2,
                    semantics=2, occupied=8, grid=8)
        forecast = dict(action=[1, -1, -1], total=8, expanded=2, deferred=6,
                        projection=dict(bodies=2, aliases=6))
        row = dict(queries=8, action=dict(id=1), expansion=dict(ports=[grid]),
                   scalar_ranking=dict(competition=[forecast]), families={"count": 8})
        report = declaration_pressure(row)
        self.assertEqual(report["count_products"], [dict(guards=2, semantics=2, scoped_expressions=2, queries=8)])
        self.assertEqual(report["non_product_count_queries"], 0)
        self.assertTrue(report["ranking_total_matches"])
        self.assertEqual(report["ranking"]["projection"], forecast["projection"])
        other = dict(action=[2, -1, -1], total=90, expanded=12, deferred=78)
        row["scalar_ranking"]["competition"].append(other)
        all_votes = declaration_pressure(row)["all_candidates"]
        self.assertEqual((all_votes["selected"], all_votes["other_candidates"], all_votes["total"]), (8, 90, 98))
        self.assertEqual((all_votes["bodies"], all_votes["aliases"]), (92, 6))
        self.assertEqual(all_votes["largest"]["action"], other["action"])
        self.assertEqual((all_votes["expanded"], all_votes["deferred"]), (14, 84))
        row["scalar_ranking"]["competition"].pop()
        grid["occupied"] = 7
        self.assertEqual(declaration_pressure(row)["count_products"], [])
        self.assertEqual(declaration_pressure(row)["non_product_count_queries"], 8)
        forecast["total"] = 9
        self.assertFalse(declaration_pressure(row)["ranking_total_matches"])
        row["action"]["id"] = 2
        self.assertNotIn("ranking", declaration_pressure(row))
        self.assertIsNone(declaration_pressure(row)["all_candidates"]["other_candidates"])

    def test_checkpoint_traversal_is_bound_to_digest_phase_and_watermark(self):
        import hashlib
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as folder:
            public = Path(folder)
            path = public / "learning/cognitive-journal/e-test-source_semantics.json"
            path.parent.mkdir(parents=True)
            (public / "blobs").mkdir()
            self.assertEqual(checkpoint_profile(public, "e-test"), {})

            def write(phase="source_semantics", event="e-test", examined=9):
                change = dict(phase=phase, examined=examined, reachable=12)
                raw = json.dumps(dict(event=event, changes=change, graph=dict(nodes=20))).encode()
                ref = hashlib.sha256(raw).hexdigest()
                blob = public / "blobs" / ref
                blob.write_bytes(raw)
                path.write_text(json.dumps(dict(manifest=ref, timing=dict(total_before_publication_ns=33))))
                return blob

            blob = write()
            self.assertEqual(checkpoint_profile(public, "e-test")["source_semantics"]["examined"], 9)
            blob.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                checkpoint_profile(public, "e-test")
            for changes in (dict(phase="settled"), dict(event="e-another"), dict(examined=13), dict(examined=True)):
                write(**changes)
                with self.assertRaises(ValueError):
                    checkpoint_profile(public, "e-test")

    def test_unknown_ancestors_and_scope_changes_do_not_inflate_support(self):
        evidence = GroupEvidence()
        self.check["coverage"]["confirmation_group"] = "g"
        query_counts(self.rows, self.check, "before", self.action, "receipt", evidence=evidence)
        for field, other in [("phase", 2), ("definition_version", "v2"), ("operand", [4, 3]),
                             ("action", {"id": 2}), ("context", "other"), ("window", "initial")]:
            evidence.observe("receipt", dict(self.rows[0], **{field: other}), "supported")
        result = evidence.report()
        self.assertEqual(result["groups_per_claim"], {"1": 8})
        self.assertEqual(result["query_read_overlap"], {"unresolved": 8})
        with self.assertRaises(ValueError):
            evidence.register("receipt", "another_group")

    def test_resets_explain_missing_ancestry_without_becoming_confirmation_groups(self):
        evidence = GroupEvidence()
        evidence.register_reset("base", "initial_reset")
        for ref, group in (("origin", "a"), ("unknown", None), ("trial", "b"), ("alias", "b")):
            evidence.register(ref, group)
        for refs in (["base", "base", "origin"], ["base"], ["base", "unknown"],
                     ["base", "other"], ["origin"], [], ["base", "alias"]):
            evidence.observe("trial", dict(self.rows[0], reads=refs), "supported")
        result = evidence.report()
        self.assertEqual(result["query_read_overlap"], dict(overlap=1, unresolved=5, disjoint_recorded_reads=1))
        self.assertEqual(result["direct_read_reasons"], dict(same_group=1, reset_only=1,
                         reset_and_separate_actions=1, ungrouped_action=1,
                         unregistered_read=1, separate_actions=1, empty_reads=1))
        self.assertEqual(result["reasons_by_family"]["count"], result["direct_read_reasons"])
        self.assertEqual(result["reasons_by_event"]["trial"], result["direct_read_reasons"])
        self.assertEqual(result["reset_reads"], {"base": dict(kind="initial_reset", queries=5)})
        self.assertEqual(result["missing_action_reads"], {"unknown": 1, "other": 1})
        self.assertNotIn("base", evidence.receipts)
        with self.assertRaises(ValueError):
            evidence.register("base", "wrong")
        with self.assertRaises(ValueError):
            evidence.register_reset("origin", "reset")

    def test_missing_confirmation_group_never_counts_as_a_shared_source(self):
        evidence = GroupEvidence()
        self.check["coverage"]["confirmation_group"] = None
        result = query_counts(self.rows, self.check, "before", self.action, "receipt", evidence=evidence)
        self.assertEqual(result["queries"], 2)
        self.assertEqual(evidence.report()["claims"], 0)
        self.assertEqual(evidence.report()["query_read_overlap"], {"ungrouped": 2})

    def test_missing_extra_duplicate_or_tampered_results_are_rejected(self):
        for mutate in (lambda q, c, u: c.pop(), lambda q, c, u: u.clear(), lambda q, c, u: q.pop(),
                       lambda q, c, u: [a.append(a[0]) for a in (q, c, u)],
                       lambda q, c, u: q[0].update(port=2), lambda q, c, u: u[0].update(asserted=1),
                       lambda q, c, u: c[0].update(status="unknown"),
                       lambda q, c, u: c[1].update(event="other"),
                       lambda q, c, u: q[1].update(before_ref="other")):
            rows, check = copy.deepcopy((self.rows, self.check))
            mutate(rows, check["effect_query_checks"], check["coverage"]["queries"])
            with self.assertRaises(ValueError):
                query_counts(rows, check, "before", self.action, "receipt")
