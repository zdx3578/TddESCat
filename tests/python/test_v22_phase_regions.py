"""逐阶段预测只有完整的旧原件与新回执才能取得资格。"""
from copy import deepcopy
from hashlib import sha256
import unittest

import numpy as np

from scripts.v22_generated_reads import GeneratedReadAudit, Prefix, original, resulting, uses_and_failures
from scripts.v22_phase_regions import audit_region, projection, settle_region
from scripts.v22_operational import digest


def trial(command, event, color=2):
    flat = np.zeros(30, dtype=np.uint8)
    changed = flat.copy()
    changed[8] = color
    return original(dict(before_ref=f"e{event-1}", event_id=f"e{event}"), list(command),
                    flat, [flat, changed, flat])


def fixture():
    prefix = Prefix([trial((6, 1, 1), 1), trial((6, 3, 3), 2)], np.zeros((5, 6), dtype=np.uint8), [6, 2, 2])
    option = dict(kind="interval", proof=["e1", "e2"], phases=3, words=[[9, [[2, 0, 2], [3, 2, 0]]]],
                  bounds=[1, 1, 3, 3], added=2, conflicts=[])
    image = sha256(bytes(30)).hexdigest()
    issue = dict(before="e2", extent=[5, 6], command=[6, 2, 2], image=image, rows=[], phases=[])
    region = dict(version=1, options=[option], status="issued", control=False)
    region["id"] = "generated-read/phase/" + digest(["e2", [6, 2, 2], [5, 6], image, region])
    issue["region"] = region
    return prefix, issue


class PhaseRegionTests(unittest.TestCase):
    def test_recompute_preconditions_and_reject_hidden_receipt(self):
        prefix, issue = fixture()
        claim = audit_region(prefix, issue, (), strict=True)
        self.assertEqual(claim, issue["region"])
        copy = deepcopy(issue)
        copy["region"]["control"] = 0
        self.assertRaises(ValueError, audit_region, prefix, copy, (), strict=True)
        for key, changed in (("kind", "product"), ("proof", ["e1", "e3"]), ("phases", 4),
                             ("added", 1), ("bounds", [0, 1, 3, 3]), ("words", [[9, [[2, 0, 2]]]])):
            copy = deepcopy(issue)
            copy["region"]["options"][0][key] = changed
            self.assertRaises(ValueError, audit_region, prefix, copy, (), strict=True)
        self.assertRaises(ValueError, audit_region, prefix, issue, [claim["id"]], strict=True)
        self.assertRaises(ValueError, audit_region, prefix, issue, (), strict=False)
        self.assertRaises(ValueError, audit_region, prefix, issue, (), strict=None)
        del issue["region"]
        self.assertRaises(ValueError, audit_region, prefix, issue, (), strict=True)
        self.assertIsNone(audit_region(prefix, issue, (), strict=False))
        prefix.samples[0].prior[1] = 2
        self.assertIsNone(audit_region(prefix, issue, (), strict=True))

    def test_removing_both_records_and_resealing_is_detected_on_current_build(self):
        prefix, issue = fixture()
        issue.update(version=1, anchor="e0", status="frozen", reads=["e0", "e1", "e2"],
                     phases=list(prefix.phases()), trials=[], dropped=[], repairs=[], untouched=30,
                     feedback=dict(process=[], use=[]), order=dict(ports=[], edges=[]))
        issue["region"] = projection(prefix, issue)
        issue["seal"] = digest(issue)
        event = dict(before_ref="e2", event_id="e3", action=dict(id=6, x=2, y=2))
        prior = dict(frame=[prefix.current.reshape(5, 6).tolist()], available_actions=[6])
        sample = trial((6, 2, 2), 3)
        data = dict(frame=[f.reshape(5, 6).tolist() for f in sample.windows])
        omissions, candidates = resulting(sample, 6)
        uses, failures = uses_and_failures(issue, sample, 6)
        settlement = dict(source=issue["seal"], status="settled", event="e3", uses=uses, failures=failures,
                          omissions=omissions, candidates=candidates, trials=[], dropped=[], repairs=[], waiting=0,
                          feedback=dict(processed=[], received=[], reused=[], waiting=0),
                          region=settle_region(issue["region"], sample))
        decision = dict(generated_reads=issue, generated_read_version=1, adjacent_effect=dict(version=57))

        def inspect(strict):
            audit = GeneratedReadAudit(strict_regions=strict, strict_projection=False)
            audit.samples = list(prefix.samples)
            return audit.verify(event, decision, dict(generated_reads=settlement), prior, data, "continuous")

        self.assertEqual(inspect(True)["counts"]["region_supported"], 1)
        del issue["region"], settlement["region"], issue["seal"]
        settlement["source"] = issue["seal"] = digest(issue)
        self.assertRaisesRegex(ValueError, "missing ordered response", inspect, True)
        self.assertNotIn("region", inspect(False))
        # Downgrading the version in the individual decision cannot select
        # an older issuer, even when the entire parent field is removed.
        decision.clear()
        decision["adjacent_effect"] = dict(version=56)
        self.assertRaisesRegex(ValueError, "missing or prohibited", GeneratedReadAudit().verify,
                               event, decision, {}, prior, data, "continuous")

    def test_blocked_and_competing_supports_stay_distinct(self):
        prefix, issue = fixture()
        prefix.samples += (trial((6, 1, 3), 3, 3),)
        self.assertIsNone(projection(prefix, issue))
        prefix.samples = (trial((6, 2, 1), 1), trial((6, 2, 3), 2),
                          trial((6, 0, 2), 3, 3), trial((6, 4, 2), 4, 3))
        region = projection(prefix, issue)
        self.assertEqual(region["status"], "disputed")
        self.assertEqual(len(region["options"]), 2)
        outcomes = settle_region(region, trial((6, 2, 2), 5))
        self.assertEqual(outcomes["status"], "disputed")
        self.assertEqual([o["complete"] for o in outcomes["outcomes"]], [True, False])
        prefix.samples += (trial((6, 2, 2), 5, 3),)
        self.assertIsNone(projection(prefix, issue))

    def test_legacy_dissent_is_evidence_not_an_earned_use(self):
        prefix, issue = fixture()
        issue["phases"] = [dict(id="older", phase=2, value=9, members=[[2, 1]])]
        region = projection(prefix, issue)
        self.assertEqual(region["status"], "disputed")
        self.assertEqual(region["options"][0]["conflicts"],
                         [dict(id="older", site=9, phase=2, expected=2, legacy=9)])
        self.assertEqual(region["options"][0]["added"], 1)
        outcome = settle_region(region, trial((6, 2, 2), 3))
        self.assertTrue(outcome["outcomes"][0]["complete"])
        self.assertEqual(outcome["status"], "disputed")

    def test_first_mismatch_includes_unchanged_and_final_windows(self):
        prefix, issue = fixture()
        claim = projection(prefix, issue)
        sample = trial((6, 2, 2), 3)
        sample.windows.append(sample.prior)
        result = settle_region(claim, sample)
        self.assertEqual(result["outcomes"][0]["mismatch"], dict(phase=4, site=0, expected=3, actual=4))
        sample.windows[0] = sample.windows[0].copy()
        sample.windows[0][29] = 7
        result = settle_region(claim, sample)
        self.assertEqual(result["outcomes"][0]["mismatch"], dict(phase=1, site=30, expected=0, actual=7))

    def test_same_endpoint_different_window_and_unknown(self):
        prefix, issue = fixture()
        claim = audit_region(prefix, issue, (), strict=True)
        yes = settle_region(claim, trial((6, 2, 2), 3))
        self.assertEqual(yes["status"], "supported")
        no = settle_region(claim, trial((6, 2, 2), 3, 0))
        self.assertEqual(no["status"], "refuted")
        self.assertEqual(no["outcomes"][0]["mismatch"], dict(phase=2, site=9, expected=2, actual=0))
        self.assertEqual(settle_region(claim, None)["status"], "unknown")
        dispute = dict(claim, status="disputed")
        self.assertEqual(settle_region(dispute, trial((6, 2, 2), 3))["status"], "disputed")


if __name__ == "__main__":
    unittest.main()
