"""Adversarial proof checks and optional replay of archived native receipts."""
from collections import defaultdict
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_effect_invention import PORTS
from scripts.v21_generator_lineage import active_material, original
from scripts.v22_proof_effects import (
    TASK_RATES, ProofEffects, binding, new_permission, outcome, phase_result, proof_batch,
    rates, reduce_claims, summarize,
)
from scripts.v22_proof_replay import grounded, independent_sources, proof_change, revision_sources
from tests.bench.v14_computation_process import digest


def fact(key, scope="prediction", **changes):
    sample = dict(scope=scope, purpose=scope, reader="reader", question="same", group="origin",
                  outcome="supported", id=key, sequence=1, event="paid", proof="shared", eligible=True)
    return dict(sample, **changes)


class ScopedProofs(unittest.TestCase):
    def test_two_purposes_late_version_and_replay(self):
        prediction = fact("p")
        shared = fact("c", "control")
        other = fact("other", "control", proof="independent", group="outside", event="second", sequence=2)
        self.assertEqual(reduce_claims([prediction], [], set())["judgment"]["status"], "supported")
        removed = {"shared"}
        self.assertEqual(reduce_claims([prediction], [dict(prediction, id="late")], removed)["judgment"]["status"],
                         "unresolved")
        live = reduce_claims([shared], [other], removed)
        self.assertEqual(live["judgment"]["proofs"], ["independent"])
        self.assertEqual(reduce_claims([other, shared], [other, shared], removed), live)
        with self.assertRaisesRegex(ValueError, "contradictory"):
            reduce_claims([shared], [dict(shared, proof="forged")], removed)
        with self.assertRaisesRegex(ValueError, "crossed scoped audience"):
            reduce_claims([prediction], [shared], set())

    def test_unread_sibling_cannot_hide_negative(self):
        no = fact("negative", outcome="refuted")
        missing = fact("absent", eligible=False)
        live = reduce_claims([no], [missing], set())
        self.assertEqual((live["judgment"]["status"], live["judgment"]["unread"]), ("refuted", ["absent"]))
        self.assertEqual(live["revision"]["cause"], "counterexample")
        again = fact("positive", group="new")
        self.assertEqual(reduce_claims([no, missing], [again], set())["judgment"]["status"], "conflict")
        self.assertEqual(reduce_claims([no], [missing], {"negative"})["judgment"]["status"], "unresolved")

    def test_resolved_obligation_dies_with_its_origin(self):
        pending = fact("prev", "control", outcome="awaiting_successor")
        resolution = fact("now", "control", sequence=2, resolves="prev")
        self.assertEqual(reduce_claims([pending], [resolution], set())["judgment"]["status"], "supported")
        self.assertEqual(reduce_claims([pending], [resolution], {"prev"})["sources"], [])
        with self.assertRaisesRegex(ValueError, "successor"):
            reduce_claims([pending], [dict(resolution, sequence=1)], set())

    def test_independent_fixed_point_and_restart(self):
        graph = {"claim": (["version"], [["left"], ["right"], ["loop"]]),
                 "loop": ([], [["claim"]]), "command": (["claim", "loop"], []),
                 "unrelated": (["other"], []), "unrooted": ([], [])}
        external = {"left", "right", "version", "other"}
        self.assertEqual(grounded(external - {"left"}, graph), set(graph) - {"unrooted"})
        self.assertEqual(grounded(external - {"version"}, graph), {"unrelated"})
        dropped = {"left", "right"}
        restored = json.loads(json.dumps(graph))
        self.assertEqual(grounded(external - dropped, restored), {"unrelated"})
        restored["claim"][1].append(["fresh", "missing"])
        self.assertEqual(grounded({"fresh", "version"}, restored), set())
        self.assertEqual(grounded({"fresh", "version", "missing"}, restored), {"claim", "loop", "command"})
        with self.assertRaisesRegex(ValueError, "external root"):
            grounded({"loop"}, graph)
        with self.assertRaisesRegex(ValueError, "empty proof"):
            grounded({"left"}, {"claim": ([], [[]])})

    def test_classify_missed_and_excessive_retractions(self):
        graph = {"retained": ([], [["a"], ["b"]]), "lost": (["a"], []), "child": (["lost"], [])}
        result = proof_change({"a"}, graph, {"a", "b"}, {"a", "retained", "child"})
        rows = {r["problem"]: dict(r, kind="withdrawal") for r in result}
        self.assertEqual(rows["lost"]["broken"], ["a"])
        self.assertEqual(rows["retained"]["alternative"], ["b"])
        self.assertEqual(outcome("42", rows["retained"])[0]["false_retractions"], 1)
        self.assertEqual(outcome("42", rows["lost"])[0]["missed_retractions"], 1)
        self.assertEqual(outcome("42", dict(kind="cache", reads=2, stale=["old"]))[0]["stale_cache"], 1)

    def test_julia_published_scopes(self):
        fixture = Path(__file__).resolve().parents[1]/"fixtures/v22_scoped_evidence.json"
        evidence = json.loads(Path(os.getenv("TDDE_SCOPED_EXAMPLE", fixture)).read_bytes())
        for names in (("first_read", "second_read"), ("changed",)):
            prior = []
            for name in names:
                payment = evidence[name]
                removed = {payment["withdraw"]} if "withdraw" in payment else set()
                for item in payment["updates"]:
                    scope = item["scope"]
                    reviewed = reduce_claims([r for r in prior if r["scope"] == scope],
                                             [r for r in payment["facts"] if r["scope"] == scope], removed)
                    self.assertEqual(reviewed["judgment"], item["judgment"])
                    self.assertEqual(reviewed["revision"], item["revision"])
                prior.extend(payment["facts"])


class Sources(unittest.TestCase):
    def test_training_alias_cycle_and_missing_group(self):
        groups = dict(old="a", alias="a", good="b", newer="c")
        ancestors = dict(parent=["old", "good"], child=["parent", "newer"])
        self.assertEqual(independent_sources(["child"], groups, parents=ancestors)[0], ["a", "b", "c"])
        self.assertEqual(independent_sources(["alias"], groups, excluded={"a"})[1:], ("shared_ancestor", "a"))
        self.assertEqual(independent_sources(["child"], groups, parents=ancestors, invalid={"b"})[1:],
                         ("withdrawn", "b"))
        self.assertEqual(independent_sources(["child"], groups, parents=dict(ancestors, old=["child"]))[1], "cycle")
        self.assertEqual(independent_sources(["missing"], groups)[1], "unconfirmed")
        self.assertEqual(independent_sources([], groups)[1], "no_root")

    def test_fresh_group_only_releases_its_problem(self):
        step = dict(event="use", group="current", before="before")
        image = dict(definition="definition", path=dict(question="x", sources=["old", "alias"]),
                     sources=[dict(event="old"), dict(event="alias")])
        groups = dict(old="a", alias="a", new="b")
        self.assertIsNone(new_permission(image, step, groups, set())[0])
        changed = deepcopy(image)
        changed["sources"][1]["event"] = "new"
        self.assertEqual(new_permission(changed, step, groups, set())[0]["source_groups"], ["a", "b"])
        self.assertIsNone(new_permission(image, step, groups, set())[0])
        self.assertIsNone(new_permission(changed, step, groups, {"b"})[0])
        self.assertEqual(new_permission(changed, dict(step, before="old"), groups, set())[1]["reason"], "training_input")
        self.assertIsNone(new_permission(changed, dict(step, group="a"), groups, set())[0])

    def test_window_recomputes_generator_pair_and_detects_omission(self):
        active = active_material(original())
        parent = active["generator"]["definition"]
        materials = [dict(event=name, family="numeric_guard", reads=[], receipt={},
                          proof=dict(requirements=[dict(columns=[1]), dict(columns=[1, 2])]))
                     for name in ("a", "alias", "b")]
        groups = dict(a="one", alias="one", b="two")
        proposal = dict(scope=dict(game="game", cutoff="b", window="w", revision=False), ancestors=[],
                        parent=parent, roots=[])
        record = dict(game="game", id="w", raw_cutoff="b", revision=False, cognition=dict(open=[]),
                      discovery=dict(generator=dict(version=3, active=active, proposal=proposal),
                                     sources=materials), interventions=[])
        rows = revision_sources(record, groups, {}, set())
        self.assertEqual(sum(r["expected"] and not r["actual"] for r in rows), 2)
        self.assertEqual(next(r for r in rows if r["source"] == digest(materials[1]))["collision"], "one")
        proposal["roots"] = [dict(id="unknown")]
        with self.assertRaisesRegex(ValueError, "foreign"):
            revision_sources(record, groups, {}, set())


class Grounding(unittest.TestCase):
    def test_missing_or_same_named_port_wrong_phase_and_stale_grant(self):
        command, extent = [1, -1, -1], [4, 4]
        contract = dict(command=command, extent=extent, purpose="public_phase")
        part = dict(definition="v", admission="grant", phase=dict(index=0), old=1, value=2)
        p = dict(phase=part["phase"], old=1, value=2, readers=[PORTS[0]["p"]])
        image = dict(binding=contract, definition="v", program=p, ports=[1], role="binding",
                     path=dict(sources=["source"]))
        def check(candidate, actual=part, invalid=()):
            return binding(candidate, actual, command, extent, dict(id="grant"), set(invalid))
        self.assertEqual(check(image), "binding")
        for readers in ([], [dict(PORTS[0]["p"], port=2)]):
            with self.assertRaisesRegex(ValueError, "required role"):
                check(dict(image, program=dict(p, readers=readers)))
        with self.assertRaisesRegex(ValueError, "phase"):
            check(image, dict(part, phase=dict(index=1)))
        for name in ("grant", "source", "v"):
            with self.assertRaisesRegex(ValueError, "permission"):
                check(image, invalid=[name])
        # A genuinely unconditional definition needs no role.
        self.assertEqual(check(dict(image, ports=[], program=dict(p, readers=[]))), "binding")

    def test_mixed_menu_retires_only_the_issued_commands_indexed_phase(self):
        # g50t, actions 8..10: ACTION4 took seven frames then one.
        # All 130 indexed ACTION2 definitions must survive in the same menu.
        for a, b in (([2, -1, -1], [4, -1, -1]), ([6, 4, 3], [6, 4, 2])):
            reader = ProofEffects.__new__(ProofEffects)
            reader.lengths = defaultdict(set)
            reader.images, reader.grants = {}, {}
            self.assertTrue(reader.observe_length(a, 7))
            self.assertTrue(reader.observe_length(b, 7))
            for key, command, index in (("a", a, 6), ("b", b, 0)):
                reader.images[key] = dict(binding=dict(command=command), program=dict(phase=dict(index=index)))
                reader.grants[key] = {"id": key}
            self.assertFalse(reader.observe_length(b, 1))
            self.assertEqual(set(reader.images), {"a"})
            self.assertEqual(set(reader.grants), {"a"})
            reader.images["terminal"] = dict(binding=dict(command=b), program=dict(phase=dict(index=None)))
            self.assertFalse(reader.observe_length(b, 7))
            self.assertTrue(reader.observe_length(a, 7))
            self.assertEqual(set(reader.images), {"terminal", "a"})
            self.assertFalse(reader.observe_length(a, 2))
            self.assertEqual(set(reader.images), {"terminal"})
            self.assertEqual(reader.grants, {})

    def test_rebind_stage_and_public_receipt(self):
        receipt = dict(frame=[[[2]], [[1]]])
        part = dict(phase=dict(index=0), cells=[[0, 0, 1]], value=2)
        self.assertEqual(phase_result(part, receipt)[0], "supported")
        stale = dict(part, phase=dict(index=1))
        self.assertEqual(phase_result(stale, receipt)[:2], ("refuted", [[0, 0]]))
        self.assertEqual(phase_result(dict(stale, value=1), receipt)[0], "supported")
        self.assertEqual(phase_result(dict(stale, phase=dict(index=3)), receipt)[2], "missing_phase")
        self.assertEqual(phase_result(dict(stale, cells=[]), receipt)[0], "no_targets")
        self.assertEqual(phase_result(dict(part, release=dict(fit=dict(status="competing"))), receipt)[0], "unresolved")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            phase_result(dict(part, cells=part["cells"]*2), receipt)

    def test_multiple_purposes_do_not_compete_for_a_denominator(self):
        self.assertTrue(all(value["rate"] is None for key in TASK_RATES for value in rates(key, {}).values()))
        c, ok = outcome("60", dict(kind="generator_root", reason="shared_ancestor", expected=False, actual=True))
        self.assertFalse(ok)
        self.assertEqual(rates("60", c)["source_false_admission"]["rate"], 1)
        self.assertIsNone(rates("60", c)["phase_source_false_admission"]["rate"])
        with self.assertRaisesRegex(ValueError, "signed"):
            outcome("61", dict(kind="grounding", selected=True, valid=True, bound=True, use=None))

    def test_three_windows_duplicates_and_reset(self):
        steps, rows = [], []
        for i in range(1, 16):
            step = dict(attempt="a", segment=1, action=[2, -1, -1], event=str(i), step=i)
            steps.append(step)
            bad = (i-1) % 5 <= (i-1) // 5
            rows.append(dict(step=i, event=str(i), kind="history", problem="q", stale=bad))
        review = summarize("04", rows, steps, 5)
        self.assertEqual(review["first_error"]["step"], 1)
        self.assertEqual(next(iter(review["history"].values()))["trend"], "worsening_twice")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            summarize("04", [*rows, rows[0]], steps, 5)
        steps[10]["segment"] = 2
        self.assertTrue(all(h["trend"] != "worsening_twice"
                            for h in summarize("04", rows, steps, 5)["history"].values()))


@unittest.skipUnless(os.getenv("TDDE_V22_PROOF_CAPTURES"), "provide original integrated pilot directory")
class NativeProofReplay(unittest.TestCase):
    def test_sealed_actions_and_independent_reuse(self):
        from scripts.v22_receipts import Receipts, audit
        from scripts.v22_phase_contract import public_reader_contracts
        from scripts.v22_relation_review import RelationReview

        root = Path(os.environ["TDDE_V22_PROOF_CAPTURES"])
        for run, name, count, cuts, retired, admitted, reused in (
            (13, "r11l", 16, 0, 0, 5, 0), (13, "cn04", 16, 21, 0, 0, 0),
            (14, "cn04", 50, 21, 0, 0, 3),
            (14, "re86", 50, 36, 17, 14, 0), (16, "s5i5", 100, 1, 0, 0, 0),
        ):
            with self.subTest(game=name):
                path, = root.glob(f"integrated-pilot{run}/captures/{name}-*/*/public")
                strict, projected, available = public_reader_contracts(path)
                ledger = Receipts(strict_regions=strict, strict_projection=projected, strict_availability=available)
                review, relations = ProofEffects(path, 5), RelationReview(path, 5)
                review.sources = relations.sources

                def inspect(event, decision, check, prior, response):
                    ledger(event, decision, check, prior, response)
                    relations.check(event, decision, check, prior, response, ledger.rows[-1] if decision else None)
                    review.check(event, decision, check, prior, response, ledger)

                audited = audit(path, on_receipt=inspect)
                summary = dict(game=audited["game"], actions=count, last_prefix=ledger.prefix)
                result = review.finish(summary)
                self.assertEqual(result, review.finish(summary))
                health = dict(**result, actions=count, **relations.finish(summary))
                row = json.loads(json.dumps(dict(game=summary["game"], receipts=summary, health=health), allow_nan=False))
                self.assertEqual(row["health"]["proof_effects"], result["proof_effects"])
                tasks = proof_batch([row])["proof_effects"]["tasks"]
                self.assertEqual(tasks["42"]["counts"].get("confirmed_withdrawals", 0), cuts)
                self.assertEqual(tasks["42"]["counts"].get("should_close", 0), retired)
                self.assertEqual(tasks["60"]["counts"].get("eligible", 0), admitted)
                self.assertEqual(tasks["61"]["counts"].get("independent_reuses", 0), reused)
                if name == "cn04" and run == 14:
                    readers = result["proof_effects"]["tasks"]["61"]["rows"]
                    self.assertEqual(len({r["event"] for r in readers if r["kind"] == "reuse"}), 1)
                if name == "re86":
                    self.assertEqual(tasks["60"]["counts"]["generator_readers"], 35)
                    self.assertEqual(tasks["60"]["counts"]["phase_ineligible"], 4)
                changed = deepcopy(row)
                changed["health"]["proof_effects"]["steps"][0]["decision"] = "another"
                with self.assertRaisesRegex(ValueError, "foreign proof reader"):
                    proof_batch([changed])
                row["health"]["proof_effects"]["tasks"]["61"]["counts"]["realized"] = 999
                with self.assertRaisesRegex(ValueError, "changed proof population"):
                    proof_batch([row])
