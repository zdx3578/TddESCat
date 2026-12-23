"""A full repaint can leave an incomplete non-display count. No extra vote is issued."""
import json
import os
from pathlib import Path
import unittest

from scripts.v21_question_readings import checked_missing_count, count_residual, joint_count_owners
from tests.bench.v14_numeric_process import components


class RecoloredCounts(unittest.TestCase):
    def test_only_full_stationary_components_can_be_subtracted(self):
        before = dict(frame=[[[2, 2, 0, 0, 7, 7, 7, 3, 3]]])
        after = dict(frame=[[[1, 1, 0, 0, 7, 7, 3, 3, 3]]])
        event = dict(action=dict(id=3), before_ref="previous", event_id="current")
        phase = dict(family="pigment", before=[[0, 0, 2], [1, 0, 2]], after=[[0, 0, 1], [1, 0, 1]],
                     changed=[[0, 0], [1, 0]], context={}, values=[2, 1])
        evidence = dict(action=event["action"], before_ref="previous", event_ref="current", residual=[[6, 0]],
                        complete=True, effects=[phase], alternatives=[], live_meters=[], uncertain_meters=[],
                        public_delta={})

        def check(front=before, back=after, **delta):
            views = {-1: components(front["frame"][-1]), 0: components(back["frame"][-1])}
            return count_residual(dict(evidence, **delta), event, front, back, views.__getitem__)

        self.assertTrue(check())
        for change in (dict(effects=[]), dict(effects=[phase, phase]), dict(residual=[]), dict(residual=[[6, False]]),
                       dict(alternatives=["other"]), dict(live_meters=["m"]), dict(complete=False)):
            self.assertFalse(check(**change))
        for broken in (dict(values=[2, True]), dict(values=[1, 2]), dict(changed=[[0, 0], [True, 0]]),
                       dict(context=dict(unknown=1)), dict(after=phase["before"]),
                       dict(before=[[0, 0, 2], [0, 0, 2]]), dict(after=[[0, 0, 1], [2, 0, 1]]),
                       dict(changed=[[0, 0]], before=[[0, 0, 2]], after=[[0, 0, 1]])):
            with self.assertRaises(ValueError):
                check(effects=[dict(phase, **broken)])
        # Both endpoints need their own maximal component, including
        # unchanged neighboring pixels of the new or the old color.
        for adjacent in (1, 2):
            left = dict(frame=[[[2, 2, adjacent, 0, 7, 7, 7, 3, 3]]])
            right = dict(frame=[[[1, 1, adjacent, 0, 7, 7, 3, 3, 3]]])
            with self.assertRaises(ValueError):
                check(left, right)

    @unittest.skipUnless(os.environ.get("TDDE_RECOLORED_COUNTS"), "Requires the paid WA30 public prefix")
    def test_joint_question_still_lacks_all_four_measurements(self):
        from scripts.v14_public_prefix import read_public_check, read_public_decision_and_prediction
        from scripts.v14_public_validation import check_base_model_service
        from tests.bench.v21_domain_matrix import confirmed_public_response

        public = Path(os.environ["TDDE_RECOLORED_COUNTS"])
        name = "c000000032.json"

        def original(seq):
            path, = (public / "events").glob(f"*-c{seq:09}.json")
            event = json.loads(path.read_bytes())
            command = json.loads((public / "commands" / (event["command_ref"] + ".json")).read_bytes())
            return event, confirmed_public_response(public, event, command)

        previous, prior = original(31)
        event, response = original(32)
        self.assertEqual(event["before_ref"], previous["event_id"])
        self.assertEqual(event["dispatch"]["decision_sha256"],
                         "e3aa63c574272c448ca4b0c2f261c78e031c0829be0572c96a31f438b1b7df64")
        decision, predicted = read_public_decision_and_prediction(public, name)
        check = read_public_check(public, name)
        evidence = check["evidence"]
        views = {-1: components(prior["frame"][-1]), 0: components(response["frame"][-1])}
        self.assertTrue(count_residual(evidence, event, prior, response, views.__getitem__))
        self.assertEqual(len(evidence["residual"]), 7)
        self.assertEqual([len(v["changed"]) for v in evidence["effects"]], [12])
        contracts = [r for r in decision["question_contracts"] if r["source"] == "base"]
        contract, = contracts
        declarations = {r["query_ref"]: r for r in decision["effect_declarations"]}
        check_base_model_service(decision["task_arbitration"], contract, declarations, event, required=True)
        owners = joint_count_owners(declarations.values())
        rows = {r["query_ref"]: r for r in check["effect_query_checks"] if r["query_ref"] in contract["queries"]}
        self.assertEqual({declarations[uid]["port"] for uid in rows}, {1, 2, 3, 4})
        values = predicted["predicted_values"]
        scope, reads = set(predicted["query_scope"]), set(predicted["event_reads"])
        for uid, row in rows.items():
            q = declarations[uid]
            inputs = q, values["claim-" + uid], row, event, scope, reads, values["numeric-scope-" + q["numeric_scope"]], owners
            self.assertEqual(checked_missing_count(*inputs), "unknown")
            with self.assertRaises(ValueError):
                checked_missing_count(*inputs[:2], dict(row, actual=0), *inputs[3:])
        item, = [s for s in check["question_settlement"]["questions"] if s["question"] == contract["question"]]
        self.assertEqual((item["status"], item["reason"]), ("pending", "requires_further_evidence"))
