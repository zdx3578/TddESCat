"""A paid repair concerns one previous failure and only its witnessed members."""
from copy import deepcopy
from collections import Counter
import unittest

from scripts.v22_live_health import revisit_failures
from scripts.v22_repair_review import repair_review


def example():
    steps = [dict(step=i, event=f"e{i}", before=f"p{i}", attempt="run", segment=1, action=[1, -1, -1],
                  group=f"g{i}", root=f"r{i}") for i in range(1, 7)]
    old = dict(kind="grounding", use="failed", version="v1", step=1, event="e1", first_wrong=[5, 4],
               wrong=[[5, 4]], stage="refuted", verdict="refuted", admission=None, binding="first", birth="prior",
               problem="parent-path", purpose="same-read", phase={"index": 0})
    revision = dict(kind="revision", step=2, event="e2", version="v2", parent="v1", problem=old["problem"],
                    failure="failed", approval="grant", validation="admit", reuses=["later"], offers=[],
                    training_groups=["history", "g1"], training_inputs=["p0", "p1", "e1"],
                    witnesses=[dict(removed=3, earlier=[1, 2, 4], counterexample=[2, 5, 4])])
    approve = dict(old, step=3, event="e3", version="v2", problem="child-path", first_wrong=None, wrong=[],
                   stage="admitted", verdict="supported", use="admit", birth="e2", binding="second")
    paid = dict(approve, stage="used", step=4, event="e4", use="later", admission="grant", binding="third")
    result = dict(kind="reuse", step=4, event="e4", use="later", version="v2", problem="child-path",
                  approval="grant", verdict="supported")
    return [old, revision, approve, paid, result], steps


class RevisionProblems(unittest.TestCase):
    def test_same_name_and_retest_are_not_revision_evidence(self):
        pending, counts = {}, Counter()
        for i, (name, hit) in enumerate((("v1", False), ("v2", True), ("v1", True)), 1):
            given = dict(claims=[], programs=[dict(definitions=[name], question="q", hit=hit)])
            revisit_failures(pending, given, counts, i)
            self.assertEqual(len(pending), int(i < 3))
        self.assertEqual(counts["program_retested_hit"], 1)
        rows, steps = example()
        total, pending, _ = repair_review([rows[0], rows[2], rows[3]], steps)
        self.assertEqual((total["closed_problems"], pending), (0, {"failed": 1}))

    def test_signed_child_verifies_only_the_witnessed_members(self):
        rows, steps = example()
        counts, pending, cases = repair_review(rows, steps)
        self.assertEqual((cases[0]["state"], pending, counts["closed_problems"]), ("verified", {}, 1))
        rows[0]["wrong"].extend([[5, 5], [5, 6]])
        counts, pending, cases = repair_review(rows, steps)
        self.assertEqual((counts["verified_members"], counts["failed_members"]), (1, 3))
        self.assertEqual((cases[0]["state"], pending), ("partial", {"failed": 1}))
        rows[1]["witnesses"] += [dict(rows[1]["witnesses"][0], counterexample=[2, 5, y]) for y in (5, 6)]
        self.assertEqual(repair_review(rows, steps)[0]["closed_problems"], 1)

    def test_one_physical_use_and_one_problem_with_three_programs(self):
        rows, steps = example()
        for n in ("a", "b"):
            rev, validation, paid, reuse = deepcopy(rows[1:5])
            for row in (rev, validation, paid, reuse):
                row["version"] += n
            validation["use"] += n
            rev.update(validation=validation["use"], approval="grant"+n, reuses=["later"+n])
            paid.update(use="later"+n, admission=rev["approval"])
            reuse.update(use=paid["use"], approval=rev["approval"])
            rows.extend([rev, validation, paid, reuse])
        counts, pending, cases = repair_review(rows, steps)
        self.assertEqual((counts["reused_versions"], counts["reuse_events"], counts["closed_problems"]), (3, 1, 1))
        self.assertEqual((pending, len(cases[0]["transitions"])), ({}, 1))
        rows[-2].update(stage="refuted", verdict="refuted", first_wrong=[2, 4], wrong=[[2, 4]])
        rows[-1].update(verdict="refuted")
        counts, pending, cases = repair_review(rows, steps)
        self.assertEqual((counts["closed_problems"], pending["failed"]), (0, 1))

    def test_independent_input_offer_without_payment_is_not_a_success(self):
        rows, steps = example()
        rows[1].update(reuses=[], offers=[dict(step=4, event="e4", command=[2, -1, -1], slot=2,
                                                seal="sealed", approval="grant", before="p4", prior_group="new")])
        counts, pending, _ = repair_review(rows[:3], steps)
        self.assertEqual((counts["eligible_versions"], counts["reused_versions"], pending), (1, 0, {"failed": 1}))
        rows[1]["offers"][0]["prior_group"] = "history"
        self.assertEqual(repair_review(rows[:3], steps)[0]["eligible_versions"], 0)

    def test_later_failure_reopens_the_original_and_creates_its_own_trace(self):
        rows, steps = example()
        rows[1]["reuses"].append("new-fault")
        rows += [dict(rows[3], step=5, event="e5", stage="refuted", verdict="refuted", use="new-fault",
                      first_wrong=[9, 4], wrong=[[9, 4]]),
                 dict(rows[4], step=5, event="e5", verdict="refuted", use="new-fault")]
        counts, pending, cases = repair_review(rows, steps)
        self.assertEqual((counts["reopened"], counts["closed_problems"]), (1, 0))
        self.assertEqual((cases[0]["first_reopened"], cases[0]["state"]), (5, "reopened"))
        self.assertEqual(pending, {"failed": 5, "new-fault": 5})
        self.assertNotEqual(cases[0]["id"], cases[1]["id"])

    def test_reject_spliced_attempt_member_group_reader_or_source(self):
        for change in (lambda r, s: s[3].update(attempt="x"), lambda r, s: s[3].update(segment=2),
                       lambda r, s: s[3].update(group="g3"), lambda r, s: s[3].update(group="history"),
                       lambda r, s: s[3].update(before="p1"), lambda r, s: s[2].update(before="p1"),
                       lambda r, s: r[1].update(validation="later"), lambda r, s: r[3].update(purpose="other"),
                       lambda r, s: r[3].update(admission="other"), lambda r, s: r[3].update(phase={"index": 1}),
                       lambda r, s: r[1]["witnesses"][0].update(counterexample=[2, 1, 4]),
                       lambda r, s: r[1].update(reuses=[]), lambda r, s: r[1].update(parent="other"),
                       lambda r, s: r[0].update(first_wrong=[1, 3]), lambda r, s: r[4].update(event="e3")):
            rows, steps = example()
            change(rows, steps)
            with self.assertRaises(ValueError):
                repair_review(rows, steps)
