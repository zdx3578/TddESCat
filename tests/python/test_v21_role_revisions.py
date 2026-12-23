from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v21_role_revisions import comparison, score_comparison, settle, training, verify


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.packet = dict(action={"id": 1}, before="p", views=["screen"], ancestry=["turn"], parents=["p"],
                           root="issued", binding=[dict(key="key", site=[1, 2], columns=[1, 2, 3, 1, 1, 0])])
        self.source = {i: dict(game=g, root=g+"r", parents=[g+"p"], ancestry=[g+"a"], views=[g+"view"],
                               point=False, event=g+"e", value="partial", columns=[1, 2, 3, 1, 1, 0])
                       for i, g in enumerate(("first", "second"), 1)}
        self.vote = dict(expected="partial", proofs=[dict(value="partial", removed=[], mask=3)])

    def test_two_sufficient_families_for_the_same_discrepancy(self):
        def check():
            return comparison(self.source, self.packet, self.packet["binding"][0], [], self.vote)

        answer = check()
        self.assertEqual(answer["combined"], "partial")
        self.assertEqual(answer["correction"]["families"], ["first", "second"])
        second = self.source[2]
        for update in (dict(game="first-1"), dict(views=["screen"]), dict(parents=["p"]), dict(ancestry=["turn"]),
                       dict(root="issued"), dict(point=True), dict(columns=[1, 2, 3, 1, 2, 0])):
            self.source[2] = dict(second, **update)
            self.assertEqual(check()["status"], "unsupported_binding")
        self.source[2] = dict(second, value="retained")
        with self.assertRaises(ValueError):
            check()

    def test_changed_or_conflicting_observations_survive_prior(self):
        b = self.packet["binding"][0]
        retained = dict(expected="retained")
        b["columns"][4] = 3
        self.assertEqual(comparison({}, self.packet, b, [], retained)["combined"], "replaced")
        b["columns"][4] = 1
        w = [dict(value="partial")]
        self.assertEqual(comparison({}, self.packet, b, w, retained)["combined"], "partial")
        w.append(dict(value="retained"))
        self.assertEqual(comparison({}, self.packet, b, w, self.vote)["status"], "local_conflict")
        memory = {}
        for event in ("one", "two"):
            self.assertTrue(settle(memory, self.packet, dict(event=event, group=event, values=["partial"])))
        self.assertEqual(next(iter(memory.values()))["partial"]["event"], "one")
        self.assertFalse(settle(memory, self.packet, dict(event="third", group="one", values=["partial"])))
        self.assertFalse(memory)

    def test_one_action_with_contradicting_members(self):
        a = comparison(self.source, self.packet, self.packet["binding"][0], [], self.vote)
        totals, scores = Counter(), defaultdict(Counter)
        paid = dict(bound=True, receipt=dict(values=["partial", "retained"]))
        score_comparison([a, a], paid, scores, totals)
        self.assertEqual(totals["combined_vs_local_only_gain"], 1)
        self.assertEqual(totals["combined_vs_local_only_loss"], 1)
        self.assertEqual(scores["combined"]["actions_any_conflict"], 1)
        self.assertEqual(scores["combined"]["false_change"], 1)
        self.assertEqual(scores["combined"]["correct_change"], 1)
        self.assertEqual(totals["interaction"], 0)
        self.assertEqual(totals["interaction_changed"], 0)

    @unittest.skipUnless(os.getenv("TDDE_ROLE_REVISIONS"), "needs archived action records")
    def test_reader_and_independent_repayment(self):
        spec, capture = map(Path, os.environ["TDDE_ROLE_REVISIONS"].split(os.pathsep))
        plan = json.loads(spec.read_bytes())
        material = training([Path(p) for p in plan["training"]], plan["fit_until"])
        lines = capture.read_text().splitlines()
        with patch("scripts.v21_role_revisions.training", return_value=material):
            audit = verify(spec, iter(lines))
            self.assertEqual(len(audit["folds"]), len(plan["targets"]))
            s = audit["summary"]["later"]
            self.assertEqual(s["recent"]["answered"], s["combined"]["answered"])
            self.assertEqual(s["totals"]["interaction"],
                             s["combined"]["correct"] - s["local_only"]["correct"]
                             - s["prior"]["correct"] + s["recent"]["correct"])
            self.assertEqual(s["totals"]["combined_vs_recent_change_loss"], 0)
            for i, line in enumerate(lines):
                r = json.loads(line)
                if r["kind"] != "before":
                    continue
                result = next((a for a in r["value"]["answers"] if a["correction"]), None)
                if result:
                    result["correction"]["families"].pop()
                    with self.assertRaisesRegex(ValueError, "altered role comparison"):
                        verify(spec, iter(lines[:i]+[json.dumps(r)]))
                    receipt = json.loads(lines[i+1])
                    receipt["value"]["live"] = False
                    with self.assertRaisesRegex(ValueError, "altered role settlement"):
                        verify(spec, iter(lines[:i+1]+[json.dumps(receipt)]))
                    break
            else:
                self.fail("no external change proposal")
