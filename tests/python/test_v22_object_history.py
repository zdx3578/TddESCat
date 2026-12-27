from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from scripts.v22_object_history import (compare, deletion_evidence, link_uses, refusal_rows, history_report,
                                        classify_law, law_stability)


def fixture():
    original = json.loads((Path(__file__).parents[1]/"fixtures/v22_admission.json").read_bytes())
    for r in original["history"]:
        for frame in ("prior", "after"):
            r[frame] = np.asarray(r[frame])
    return original["report"], original["history"]


def use():
    return dict(event="a", step=1, supplier="s", primary=True, changed=True, hit=True, level=0, segment=1,
                program="first", goals=[[2, 1, 1, 0], [2, 2, 1, 0]], action=[6, 3, 1],
                origin=[2, 1], readings=["radius"], members=[[0, 0, 1], [0, 1, 1]],
                pairs=["f"], next_consumption=None)


class ObjectHistory(unittest.TestCase):
    def test_common_answer_retains_every_projection(self):
        first = use()
        a = dict(first, axis_agreement=1, alternatives=[["radius"], ["preceding", "offsets"]])
        b = dict(first, axis_agreement=1, alternatives=[["radius"], ["offsets"]])
        self.assertEqual(classify_law(first, 0), classify_law(dict(first, alternatives=b["alternatives"]), 0))
        self.assertEqual(len({classify_law(first, 0), classify_law(a, 0), classify_law(a, 1),
                              classify_law(b, 1)}), 4)
        shifted = dict(a, action=[6, 4, 2], origin=[3, 2], goals=[[3, 2, 1, 0], [3, 3, 1, 0]])
        self.assertEqual(classify_law(shifted, 0), classify_law(a, 0))
        for alt in ([], [["radius"]], [["radius"], ["radius"]], [["command"], ["radius"]]):
            with self.assertRaises(ValueError):
                classify_law(dict(a, alternatives=alt), 0)
        with self.assertRaises(ValueError):
            classify_law(dict(a, axis_agreement=True), 0)

    def test_generated_reading_needed_only_by_secondary_projection(self):
        sample = json.loads((Path(__file__).parents[1]/"fixtures/v22_reader_runtime.json").read_bytes())
        program, = sample["report"]["programs"]
        codes = [item["code"] for item in program["reader"]["policies"]]
        row = dict(use(), axis_agreement=1, alternatives=[["radius"], ["generated"]])
        with self.assertRaises(ValueError):
            classify_law(row, 0)
        self.assertNotEqual(classify_law(dict(row, reader_codes=codes), 0),
                            classify_law(dict(row, reader_codes=codes[:1]), 0))
        with self.assertRaises(ValueError):
            classify_law(dict(row, reader_codes=codes, action=[1, -1, -1]), 0)

    def test_reader_cut_and_classification(self):
        sample = json.loads((Path(__file__).parents[1]/"fixtures/v22_reader_runtime.json").read_bytes())
        for row in sample["history"]:
            for name in ("prior", "after"):
                row[name] = np.asarray(row[name])
        program, = sample["report"]["programs"]
        rows = deletion_evidence(program, sample["history"])["readings"]
        self.assertEqual(rows["generated"]["status"], "separated")
        self.assertEqual(rows["click_x"]["status"], "separated")
        self.assertEqual(rows["click_y"]["status"], "equivalent_here")
        first, second = program["reader"]["policies"][:2]
        example = dict(use(), readings=["generated"], reader_code=first["code"])
        self.assertNotEqual(classify_law(example, 0), classify_law(dict(example, reader_code=second["code"]), 0))
        translated = dict(example, action=[6, 4, 2], origin=[3, 2], goals=[[3, 2, 1, 0], [3, 3, 1, 0]])
        self.assertEqual(classify_law(translated, 0), classify_law(example, 0))
        with self.assertRaisesRegex(ValueError, "reader code"):
            classify_law(dict(use(), readings=["generated"]), 0)

    def test_fixed_claim_removal(self):
        report, history = fixture()
        p = report["programs"][0]
        more = deepcopy(history[-1])
        more.update(event="c", before="b")
        more["prior"][1, 2] = 9
        more["after"] = more["prior"].copy()
        data = deletion_evidence(p, history+[more])
        self.assertFalse(data["causal_authority"])
        self.assertEqual(data["goal_size"], 2)
        self.assertEqual(data["indistinguishable_bindings"], 1)
        witness, = data["binding_witnesses"]
        self.assertEqual((witness["member"], witness["actual"], witness["atom"]), (1, 9, ["c", [2, 1]]))
        self.assertEqual(data["readings"]["radius"]["witness"]["left"], ["a", [2, 1]])
        self.assertEqual(data["readings"]["click_x"]["status"], "separated")
        self.assertEqual(data["readings"]["click_y"]["status"], "equivalent_here")
        result = compare([1, 2], [None, "moved"], ["x", "y"], lambda _: 1)
        self.assertEqual((result["status"], result["unknown"]), ("unresolved", 1))

    def test_link_requires_entire_bound_group(self):
        report, _ = fixture()
        a = use()
        b = use()
        b["goals"][1][0] = 3
        records = defaultdict(list, a=[a, b])
        offer = report["offers"][0]
        link_uses(records, report, 8, "z", 1, {offer["supplier"]})
        self.assertEqual(a["next_consumption"]["served"], 1)
        self.assertTrue(a["next_consumption"]["shifted"])
        self.assertEqual(b["related_revision"]["overlap"], 1)
        self.assertIsNone(b["next_consumption"])
        a["law"] = classify_law(a, 0)
        with self.assertRaises(ValueError):
            classify_law(b, 0)
        next_use = dict(a, event="r", level=1, segment=2, hit=None, step=15,
                        next_consumption=None, origin=[3, 2], goals=[[3, 2, 1, 0], [3, 3, 1, 0]], action=[6, 4, 2])
        self.assertEqual(classify_law(next_use, 0), a["law"])
        s = history_report([a, dict(a, supplier="duplicate"), next_use])
        self.assertEqual((s["suppliers"], s["unique"], s["complete"], s["reissued"]), (3, 2, 1, 1))
        self.assertEqual(s["laws"][a["law"]]["counts"]["new_position"]["unknown"], 1)

    def test_alias_cannot_hide_or_borrow_the_primary_payment(self):
        primary = use()
        primary.update(law=classify_law(primary, 0), next_consumption=dict(served=1, ready=1, shifted=True))
        alias = dict(primary, supplier="alias", primary=False, pairs=[], next_consumption=None)
        for entries in ([alias, primary], [primary, alias]):
            report = history_report(entries)
            self.assertEqual((report["unique"], report["complete"], report["reissued"]), (1, 1, 1))
            chains = {row["supplier"]: row for row in report["chains"]}
            self.assertEqual(set(chains), {"s", "alias"})
            self.assertTrue(chains["s"]["complete"])
            self.assertFalse(chains["alias"]["complete"])
            self.assertEqual(chains["alias"]["paired"], [])
            self.assertEqual(chains["alias"]["strata"], chains["s"]["strata"])
            self.assertEqual(report["laws"][primary["law"]]["counts"]["all"]["opportunities"], 1)
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            history_report([primary, dict(alias, hit=False)])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            history_report([primary, primary])

    def test_new_game_support_requires_the_same_law_and_observed_target(self):
        first = use()
        first["law"] = classify_law(first, 0)
        a = history_report([first, dict(first, supplier="other", primary=False)])
        b = history_report([dict(first, hit=None)])
        report = law_stability([("g", a), ("h", b)])
        self.assertEqual((report["shared"], report["opportunities"]), (1, 2))
        self.assertFalse(report["transfer_credit"])
        self.assertEqual(report["repeated"][first["law"]]["counts"]["unknown"], 1)
        with self.assertRaisesRegex(ValueError, "repeated"):
            law_stability([("g", a), ("g", b)])
        self.assertEqual(law_stability([("g", a), ("h", history_report([]))])["shared"], 0)
        b["unique"] += 1
        with self.assertRaisesRegex(ValueError, "detached"):
            law_stability([("g", a), ("h", b)])

    def test_no_credit_after_final_refusal(self):
        attempts = [dict(decision=dict(action=dict(id=6, x=3, y=1)), failures=[dict(supplier="lost")])]
        with self.assertRaises(ValueError):
            refusal_rows(attempts, {"lost"}, [6, 3, 1], "abc")
        row, = refusal_rows(attempts, {"kept"}, [6, 3, 1], "abc")
        self.assertEqual(row["issued_supplier"], ["kept"])

    def test_domain_separation_needs_a_genuine_conflicting_pair(self):
        from scripts.v22_operational import scope_deletions
        inputs = [dict(command=x, binding=y) for x,y in [(1,1),(2,1),(1,2),(1,2),(2,2),(1,3)]]
        raw = [(1,), (4,), (1,), (4,), (4,), (4,)]
        labels = [*raw[:2], None, None, *raw[4:]]
        family = [["command","binding"], ["binding","command"]]
        evidence = scope_deletions(inputs, labels, raw, family)
        self.assertEqual(evidence[0], [[1,2,5,3,4], [1,6,1,3,4]])
        self.assertEqual(evidence[1], evidence[0][::-1])
        limited = scope_deletions(inputs[:-1], labels[:-1], raw[:-1], family)
        self.assertEqual(limited[0][1], [0,0,1,3,4])
        with self.assertRaises(ValueError):
            scope_deletions(inputs, labels, [*raw[:3], raw[2], *raw[4:]], family)
        with self.assertRaises(ValueError):
            scope_deletions(inputs, [*labels[:2], (1,), *labels[3:]], raw, family)
        self.assertEqual(scope_deletions(inputs[:2], labels[:2], raw[:2], [["command"]]), [])

    def test_observed_guards_never_replace_response_differences(self):
        from scripts.v22_object_history import pair_chains, scope_guards
        entry = use()
        entry.update(law=classify_law(entry, 0), next_consumption=dict(served=1, ready=1, shifted=False),
                     source_atoms=[["a", [0,0]], ["b", [0,0]], ["c", [0,0]]])
        proof = dict(scope_deletions=[[[0,0,1,2,3]]],
                     readings=dict(radius=dict(status="unresolved", witness=None, unknown=2)))
        entry["scope_guards"] = scope_guards(entry, proof)
        self.assertEqual(entry["scope_guards"], [dict(axes=["radius"], name="radius", rows=[1,2,3])])
        history = history_report([entry])
        plan = dict(id="f", step=1, suppliers=["s"], reasons=["early"])
        trials = dict(game="g", arms=[dict(index=0, selected_reproduced=True)], excluded=[],
                      cases=[dict(game="g", step=1, plan=plan, verdict="selected_only")])
        summary = pair_chains(history, trials, [dict(game="g",tasks=[plan])])
        link, = summary["chains"]
        self.assertTrue(link["discriminated"] and link["complete"] and link["reissued"])
        self.assertFalse(link["connected"])
        self.assertEqual(summary["verified"], 0)
        for invalid in ([0,0,0,0,0], [0,0,1,2,2], [0,0,1,2,4], [1,3,1,2,3]):
            with self.assertRaises(ValueError):
                scope_guards(entry, dict(proof, scope_deletions=[[invalid]]))

    def test_counterfactual_cannot_replace_consumption(self):
        from scripts.v22_object_history import pair_chains
        record = use()
        record["law"] = classify_law(record, 0)
        plan = dict(id="f", step=1, suppliers=["s"], reasons=["early", "witness"])
        schedule = [dict(game="g", tasks=[plan])]
        result = dict(game="g", arms=[dict(index=0, selected_reproduced=True)], excluded=[],
                      cases=[dict(game="g", step=1, plan=plan, verdict="selected_only")])
        def check():
            return pair_chains(history_report([record]), result, schedule)
        self.assertEqual(check()["verified"], 0)
        record["next_consumption"] = dict(served=1, ready=1, shifted=False)
        self.assertEqual(check()["reissued"], 1)
        result["arms"][0]["selected_reproduced"] = False
        self.assertEqual(check()["verified"], 0)
        result["arms"][0]["selected_reproduced"] = True
        result["cases"][0]["verdict"] = "both"
        self.assertEqual(check()["verified"], 0)
        result["cases"].clear()
        with self.assertRaises(ValueError):
            check()
