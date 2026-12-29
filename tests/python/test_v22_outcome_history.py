"""History-only review of later outcomes and the scope of apparent shifts."""
from copy import deepcopy
from fractions import Fraction
from unittest import TestCase

from scripts.v22_object_history import classify_law
from scripts.v22_outcome_history import review


def fixture(values, *, break_at=3):
    rows, uses = [], []
    for i, hit in enumerate(values, 1):
        segment = int(i >= break_at)
        event = f"e{i}"
        action = [6, 4, 0]
        row = dict(event=event, before=f"e{i-1}", step=i, segment=segment, prefix=f"p{i}", source="s",
                   progress=[0, 0], action=action)
        rows.append(row)
        use = dict(step=i, event=event, action=action, segment=segment, level=0, program="x", fixed_target="f",
                   origin=[0, 0], readings=["command"], members=[[0, 0, 1]], goals=[[0, 0, 1, 2]],
                   supplier="a", hit=hit)
        use["law"] = classify_law(use, 0)
        uses.append(use)
    return rows, uses, {"f": dict(support=[], version="x")}


def elsewhere(use):
    return dict(use, origin=[1, 0], supplier="another", goals=[[1, 0, 1, 2]])


class ReceiptRisk(TestCase):
    def test_forecasts_do_not_read_the_current_receipt_or_treat_unknown_as_failure(self):
        base = fixture([True, None, False, False, True])
        result = review(*base)
        self.assertEqual(result["counts"]["priced"], 4)
        self.assertEqual(result["counts"]["unknown"], 1)
        forecasts = result["forecasts"]
        self.assertEqual(forecasts[0]["plan"]["prior"], ["1", "0", "0"])
        self.assertEqual(forecasts[1]["plan"]["prior"], ["1/2", "0", "1/2"])
        self.assertEqual(forecasts[1]["loss"], "3/2")
        for i in range(4):
            short = review(base[0][:i+2], base[1][:i+2], base[2])
            self.assertEqual(short["forecasts"], forecasts[:i+1])
            changed = deepcopy(base)
            changed[1][i+1]["hit"] = not changed[1][i+1]["hit"]
            self.assertEqual(review(*changed)["forecasts"][i]["plan"], forecasts[i]["plan"])
        self.assertFalse(result["causal_authority"])
        self.assertFalse(result["control_authority"])

    def test_keep_one_mass_per_prefix_within_a_law(self):
        rows, uses, proof = fixture([True, False, True])
        more = [*uses, dict(uses[0], supplier="b"), dict(elsewhere(uses[0]), hit=False)]
        base = review(rows, more, proof)
        self.assertEqual(base, review(rows, list(reversed(more)), proof))
        self.assertEqual(base["counts"]["aliases"], 1)
        self.assertEqual(base["counts"]["positions"], 4)
        self.assertEqual(base["counts"]["priced"], 2)
        first, second = base["forecasts"]
        self.assertEqual(first["plan"]["prior"], ["1/2", "1/2", "0"])
        self.assertEqual(second["plan"]["prior"], ["1/4", "3/4", "0"])
        self.assertEqual(sum(map(Fraction, second["plan"]["prior"])), 1)
        self.assertEqual(second["plan"]["sources"], 2)

    def test_remove_law_condition_and_compare_frozen_masses(self):
        rows, uses, proof = fixture([True, True, True])
        other = dict(elsewhere(uses[0]), goals=[[1, 0, 1, 3]], hit=False)
        other["law"] = classify_law(other, 0)
        result = review(rows, [*uses, other], proof)
        self.assertEqual(result["counts"]["different_pooled"], 2)
        first = result["forecasts"][0]
        self.assertEqual(first["plan"]["pooled"], ["1/2", "1/2", "0"])
        self.assertEqual(first["loss"], "0")
        self.assertEqual(first["pooled_loss"], "1/2")

    def test_no_regime_credit_for_a_changed_command_position_supplier_or_policy(self):
        rows, uses, proof = fixture([True, True, False, False])
        result = review(rows, uses, proof)
        self.assertEqual([t["status"] for t in result["contrasts"]], ["counterexample", "counterexample"])
        self.assertEqual(result["contrasts"][1]["before"], [2, 0, 0])
        self.assertEqual(result["contrasts"][1]["recent"], [0, 1, 0])
        self.assertEqual(result["contrasts"][1]["prior_event"], "e2")
        for kind in ("action", "origin", "program", "source", "level"):
            r, u, p = deepcopy((rows, uses, proof))
            if kind == "action":
                r[2]["action"] = u[2]["action"] = [6, 5, 0]
            elif kind == "origin":
                u[2] = elsewhere(u[2])
            elif kind == "level":
                u[2]["level"] = r[2]["progress"][0] = 1
            elif kind == "source":
                r[2]["source"] = "another"
            else:
                u[2].update(program="y", fixed_target="g")
                p["g"] = dict(support=[], version="y")
            self.assertEqual(review(r, u, p)["contrasts"][0]["status"], "changed_design")
        result = review(*fixture([True, False, False, None]))
        self.assertEqual([t["status"] for t in result["contrasts"]], ["in_support", "unknown"])

    def test_unpaid_substituted_or_repeated_source_fails(self):
        for change in ("prefix", "law", "target", "unknown", "late", "action", "level", "segment", "event", "alias"):
            rows, uses, proof = fixture([True, False, None])
            if change == "prefix":
                rows[2]["prefix"] = rows[1]["prefix"]
            elif change == "law":
                uses[1]["law"] = "different"
            elif change == "target":
                uses[1]["goals"][0][-1] += 1
            elif change == "unknown":
                uses[1]["hit"] = 0
            elif change == "late":
                proof["f"]["support"] = ["e2"]
            elif change == "action":
                uses[1]["action"] = [1, -1, -1]
            elif change == "level":
                uses[1]["level"] = 7
            elif change == "segment":
                rows[1]["segment"] = -1
            elif change == "event":
                rows[2]["event"] = rows[1]["event"]
            else:
                uses.append(dict(uses[0], hit=False, supplier="other"))
            with self.assertRaises(ValueError, msg=change):
                review(rows, uses, proof)

    def test_repeated_new_design_never_inherits_support_from_the_same_segment(self):
        rows, uses, proof = fixture([True, None, False, None])
        for i in (2, 3):
            uses[i] = elsewhere(uses[i])
        report = review(rows, uses, proof)
        self.assertEqual(report["counts"]["across_changed_design"], 2)
        self.assertEqual(report["counts"]["unknown"], 2)
        self.assertTrue(all(r["prior_event"] is None for r in report["contrasts"]))

    def test_empty_or_only_initial_observation_keeps_the_gap(self):
        for data in ([], [True]):
            report = review(*fixture(data))
            self.assertFalse(report["forecasts"] or report["contrasts"])
            self.assertIsNone(report["mean_loss"])

    def test_blind_alignment_stays_observational_and_excludes_new_designs(self):
        from scripts.v22_blind_reads import Measurements
        a = Measurements()
        rows, uses, proof = fixture([True, True, False, False])
        a.evidence.outcomes("a", rows, uses, proof)
        self.assertEqual(a.dimensions["不确定性与校准"]["status"], "partial")
        self.assertEqual(a.dimensions["规律变化"]["status"], "partial")
        self.assertFalse(a.feedback)
        self.assertFalse(a.evidence.outcome_history["a"]["control_authority"])
        with self.assertRaises(ValueError):
            a.evidence.outcomes("a", rows, uses, proof)
        b = Measurements()
        uses[2:] = [elsewhere(item) for item in uses[2:]]
        b.evidence.outcomes("b", rows, uses, proof)
        self.assertEqual(b.evidence.absent("规律变化")["status"], "no_opportunity")
        self.assertNotIn("规律变化", b.dimensions)
        self.assertNotIn(("转移语义", "不确定性与校准"), b.dependencies)
        c = Measurements()
        c.evidence.outcomes("c", *fixture([]))
        self.assertFalse(c.dimensions or c.feedback)
        self.assertEqual(c.evidence.absent("不确定性与校准")["status"], "no_opportunity")
