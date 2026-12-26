from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path
import unittest

import numpy as np

from scripts.v22_object_history import (compare, deletion_evidence, link_uses, refusal_rows, history_report,
                                        classify_law)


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

    def test_no_credit_after_final_refusal(self):
        attempts = [dict(decision=dict(action=dict(id=6, x=3, y=1)), failures=[dict(supplier="lost")])]
        with self.assertRaises(ValueError):
            refusal_rows(attempts, {"lost"}, [6, 3, 1], "abc")
        row, = refusal_rows(attempts, {"kept"}, [6, 3, 1], "abc")
        self.assertEqual(row["issued_supplier"], ["kept"])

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
