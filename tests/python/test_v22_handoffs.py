"""Semantic revisions need a paid dependency on the same received members."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from scripts.v22_operational import digest
from tests.bench.v22_object_closure import handoffs, payment_key


def fixture():
    steps = [dict(step=i, event=str(i), before=str(i-1), action=[1, -1, -1], command="c"+str(i),
                  decision="d"+str(i), prefix="p"+str(i), segment=0, refused=[], payments=[], pairs=[],
                  opportunities={}, trials=0, admitted=0, comparisons={}, source="other") for i in range(1, 7)]

    def payment(i, origin, source, binding, expected, actual):
        r = steps[i-1]
        version = "program"+str(i)
        q = digest(["operational", [version, [origin, 0], 1]])
        k = digest(["operational", [q, r["action"]]])
        goals = [[origin, 0, 1, expected[0]], [origin+1, 0, 1, expected[1]]]
        paid = dict(step=i, event=r["event"], program=version, origin=[origin, 0], group=1, segment=0,
                    supplier=k, action=r["action"], question=q, goals=goals, primary=True,
                    changed=False, hit=actual == expected, observed=actual, next_consumption=None,
                    positive=[1], negative=[2], members=[[0, 0, 1], [1, 0, 1]],
                    source_atoms=[[source, [binding, 0]], ["2", [7, 0]]], pairs=[])
        r.update(trials=1, admitted=1, source="operational", opportunities={"signed": 1})
        r["payments"].append(payment_key(r, paid))
        return paid
    a = payment(3, 2, "1", 2, [2, 1], [2, 3])
    b = payment(6, 8, "3", 2, [2, 3], [2, 3])
    a["next_consumption"] = dict(step=6, event="6", program=b["program"], binding=[2, 0], served=1, ready=1)
    return SimpleNamespace(rows=steps, uses=[a, b])


class ResponseHandoff(unittest.TestCase):
    def test_linked_correction_needs_its_own_reproduced_comparison(self):
        from scripts.v22_capabilities import index_followups
        from tests.bench.v22_object_closure import followup_paths, issued_reference

        report = handoffs("game", fixture())
        original, later = report["paths"]
        original["changed"] = later["changed"] = True

        def trial(row, verdict, key):
            return dict(issued=issued_reference(row, row), alternative=[2, -1, -1], id=key,
                        status=verdict, reproduced=True, arm=0, responses={"selected": "one", "alternative": "two"},
                        goals=[g for g in row["goals"] if g[2] != g[3]],
                        holds=[g[:3] for g in row["goals"] if g[2] == g[3]])

        original["control"] = trial(original, "alternative_only", "old")
        initial = followup_paths(report)
        self.assertEqual(initial["counts"]["corrected_hit"], 1)
        self.assertEqual(initial["counts"]["compared"], 0)
        self.assertIsNone(initial["paths"][0]["comparison"])
        later["control"] = trial(later, "selected_only", "new")
        items = []
        index = index_followups(report, "game", lambda tasks, facets, **r: items.append((tasks, facets, r)))
        self.assertEqual(index["followups"]["counts"]["unique_corrected_selected_pairs"], 1)
        self.assertEqual(len(items), 1)
        tasks, facets, link = items[0]
        self.assertEqual(tasks, [20, 23, 27, 32, 78])
        self.assertEqual(facets, [])
        self.assertEqual(link["followup"]["comparison"]["id"], "new")
        self.assertEqual(link["followup"]["correction"], [[3, 0, 1, 3]])
        for field in ("supplier", "program", "question", "decision", "prefix", "event", "command", "before"):
            for ref in (original["reuse"], later["control"]["issued"]):
                previous = ref[field]
                ref[field] = "foreign"
                with self.assertRaises(ValueError):
                    followup_paths(report)
                ref[field] = previous
        for key, value in (("reproduced", False), ("status", "incomparable"), ("status", "excluded")):
            bad = deepcopy(report)
            bad["paths"][1]["control"][key] = value
            self.assertEqual(followup_paths(bad)["counts"]["corrected_selected_only"], 0)
        for key, value in (("difference", []), ("origin", [9, 0]), ("moved", False),
                           ("hit", False), ("source", ["5", [2, 0]])):
            bad = deepcopy(report)
            bad["paths"][0]["reuse"][key] = value
            with self.assertRaises(ValueError):
                followup_paths(bad)
        bad = deepcopy(report)
        bad["paths"][1]["control"] = original["control"]
        with self.assertRaises(ValueError):
            followup_paths(bad)

    def test_exact_counterexample_and_later_rebinding(self):
        sample = fixture()
        result = handoffs("game", sample)
        self.assertEqual(result["counts"]["refutation_reused"], 1)
        self.assertEqual(result["counts"]["corrected_hit"], 1)
        self.assertEqual(result["counts"]["unique_later_events"], 1)
        self.assertEqual(result["windows"][0]["outcomes"]["awaiting_reuse"], 1)
        self.assertTrue(result["windows"][-1]["tail"])
        first = result["paths"][0]
        self.assertEqual(first["reuse"]["difference"], [[3, 0, 1, 3]])
        self.assertTrue(first["reuse"]["moved"])
        self.assertEqual(first["reuse"]["supplier"], sample.uses[1]["supplier"])
        self.assertIsNone(first["control"])
        self.assertFalse(result["causal_authority"])

    def test_confirmation_and_new_hash_never_count_as_revision(self):
        sample = fixture()
        first = sample.uses[0]
        first["goals"][1][3] = 3
        first["hit"] = True
        sample.rows[2]["payments"] = [payment_key(sample.rows[2], first)]
        result = handoffs("game", sample)
        self.assertEqual(result["counts"].get("refutation_reused", 0), 0)
        self.assertEqual(result["paths"][0]["reuse"]["difference"], [])
        self.assertEqual(result["counts"]["confirmed_reused"], 1)

    def test_negative_support_is_a_contrast_not_a_repaired_prediction(self):
        sample = fixture()
        a, b = sample.uses
        a["observed"] = [1, 1]
        b.update(positive=[2], negative=[1])
        for row, use in ((sample.rows[2], a), (sample.rows[5], b)):
            row["payments"] = [payment_key(row, use)]
        result = handoffs("game", sample)
        self.assertEqual(result["paths"][0]["reuse"]["role"], "hold_contrast")
        self.assertEqual(result["counts"]["refutation_as_contrast"], 1)
        self.assertEqual(result["counts"]["unique_corrected_events"], 0)
        self.assertNotIn("corrected_hit", result["counts"])

    def test_duplicate_hypotheses_never_double_count_a_question(self):
        from tests.bench.v22_object_closure import question_outcomes
        offers = [dict(question="q", supplier=s, admitted=s != "a") for s in "abcd"]
        rejected = [dict(kind="operational", supplier="c")]
        self.assertEqual(question_outcomes(offers, rejected, {"d"}), {"signed": 1})
        self.assertEqual(question_outcomes(list(reversed(offers)), rejected, set()), {"withdrawn": 1})

    def test_separate_receipt_and_foreign_source(self):
        for mutation in ("prefix", "decision", "question", "unpaid", "previous", "future",
                         "result", "mismatch", "duplication", "lost_hold"):
            sample = fixture()
            a, b = sample.uses
            row = sample.rows[-1]
            if mutation in ("prefix", "decision"):
                row[mutation] += "x"
            if mutation == "unpaid":
                row["payments"] = []
            if mutation == "question":
                b["question"] = a["question"]
            if mutation == "previous":
                a["next_consumption"]["event"] = "5"
            if mutation == "future":
                b["source_atoms"][0][0] = "6"
            if mutation == "result":
                a["observed"] = [2, 1]
            if mutation == "mismatch":
                b["goals"][1][3] = 4
                b["hit"] = False
            if mutation == "duplication":
                sample.uses.append(deepcopy(b))
            if mutation == "lost_hold":
                b["members"].pop()
            if mutation in ("question", "future", "mismatch", "lost_hold"):
                row["payments"] = [payment_key(row, b)]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                handoffs("game", sample)

    def test_split_uses_two_roles_at_the_same_later_event(self):
        from tests.bench.v22_object_closure import split_sources

        source = dict(event="refuted", step=3, supplier="whole", hit=False, origin=[0, 0],
                      goals=[[i, 0, 1, 2] for i in range(4)], observed=[1, 1, 2, 2], positive=[], negative=[])
        hold = dict(event="next", step=6, question="q1", supplier="contrast", primary=True, hit=True, program="h",
                    goals=[[5, 0, 1, 2], [6, 0, 1, 2]], origin=[5, 0], negative=[1], positive=[],
                    source_atoms=[["refuted", [0, 0]]])
        positive = dict(hold, supplier="known", program="p", primary=False, question="q2",
                        source_atoms=[["refuted", [2, 0]]], positive=[1], negative=[])
        key = ("refuted", "whole")
        split = split_sources([source, hold, positive])[key]
        self.assertEqual(split["outcome"], "hit")
        self.assertEqual([r["refuted_members"] for r in split["sources"]], [[1, 2], []])
        for bad in (dict(event="other"), dict(supplier="contrast"), dict(source_atoms=[["alien", [2, 0]]])):
            self.assertFalse(split_sources([source, hold, dict(positive, **bad)]))
        self.assertEqual(split_sources([source, hold, dict(positive, hit=None)])[key]["outcome"], "unknown")
        with self.assertRaises(ValueError):
            split_sources([source, hold, dict(positive, source_atoms=[["refuted", [1, 0]]])])

    def test_receipt_from_another_event_never_proves_control(self):
        from scripts.v22_capabilities import handoff_index
        from tests.bench.v22_object_closure import verified_handoffs

        ledger = fixture()
        rows, (a, b) = ledger.rows, ledger.uses
        for item in (a, b):
            item.update(law="fixed", early=[])
        a.update(changed=True, pairs=["p"], early=[dict(id="p", verdict="alternative_only", arm=0, reproduced=True)])
        r = rows[2]
        r.update(comparisons=dict(early=[2, -1, -1]), pairs=["p"], payments=[payment_key(r, a)])
        timeline = [dict(row, response=[row["event"]]) for row in rows]
        plan = dict(prefix=r["prefix"], command=r["command"], step=3, decision_sha256=r["decision"],
                    selected=a["action"], alternative=r["comparisons"]["early"], suppliers=[a["supplier"]],
                    reasons=["early"], id="p", goals=[a["goals"][0]], holds=[a["goals"][1][:3]])
        effects = dict(selected=dict(hit=False, changes=[True], holds=[False]),
                       alternative=dict(hit=True, changes=[True], holds=[True]))
        arm = dict(index=0, selected_reproduced=True, evidence={
            side: dict(status="aligned", receipt=digest(timeline[2]["response"]), sha256=side)
            for side in ("selected", "alternative")})
        case = dict(plan=plan, verdict="alternative_only", effects=effects)
        report = dict(game="game", cases=[case], arms=[arm])
        linked = dict(game="game", chains=ledger.uses)
        paired = verified_handoffs("game", ledger, report, linked, timeline)
        self.assertEqual(paired["paths"][0]["control"]["status"], "alternative_only")
        from tests.bench.v22_object_closure import followup_paths
        self.assertEqual(followup_paths(paired)["counts"]["compared"], 0)
        baseline = handoff_index(handoffs("game", ledger), "game")
        self.assertEqual(handoff_index(paired, "game")["commitment"], baseline["commitment"])
        self.assertNotEqual(handoff_index(paired, "game")["file"], baseline["file"])
        disconnected = deepcopy(paired)
        disconnected["paths"][0]["event"] = "unrelated"
        self.assertEqual(disconnected["counts"], paired["counts"])
        self.assertNotEqual(handoff_index(disconnected, "game")["commitment"], baseline["commitment"])
        for field in ("decision", "prefix", "event", "command"):
            wrong = deepcopy(timeline)
            wrong[2][field] = timeline[1][field]
            with self.assertRaises(ValueError):
                verified_handoffs("game", ledger, report, linked, wrong)
        arm["evidence"]["selected"]["receipt"] = digest(timeline[1]["response"])
        with self.assertRaises(ValueError):
            verified_handoffs("game", ledger, report, linked, timeline)

    def test_support_for_other_answer_is_not_a_reissue(self):
        sample = fixture()
        row, b = sample.rows[-1], sample.uses[-1]
        b["source_atoms"].append(["4", [8, 0]])
        b["positive"] = [3]
        row["payments"] = [payment_key(row, b)]
        result = handoffs("game", sample)
        self.assertIsNone(result["paths"][0]["reuse"])
        self.assertEqual(result["counts"]["other_dependency"], 1)
        self.assertFalse(result["counts"].get("corrected_hit"))
