import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v21_receipt_dimensions import ReceiptAudit, classify, read_dimensions


class Responses(unittest.TestCase):
    def test_a_joint_row_is_required(self):
        event = {"event_id": "now", "action": {"id": 1}}
        prior = dict(game_id="g", guid="g", levels_completed=0, state="NOT_FINISHED",
                     available_actions=[1], frame=[[[1, 1]]])
        response = dict(prior, available_actions=[2], frame=[[[1, 2]], [[1, 1]]])
        actual = read_dimensions(event, prior, response)
        self.assertEqual((actual["enabled"], actual["disabled"], actual["phase_changes"]), ([2], [1], [1, 1]))
        self.assertIs(actual["returned"], True)
        rows = [dict(values=dict(actual, enabled=[])), dict(values=dict(actual, disabled=[]))]
        result = classify(rows, event, actual)
        self.assertEqual(set(result["checks"].values()), {"observed"})
        self.assertEqual(result["joint"], "counterexample")
        rows[0]["values"]["enabled"] = None
        self.assertEqual(classify(rows, event, actual)["joint"], "open")
        resized = read_dimensions(event, prior, dict(response, frame=[[[1]], [[1, 1]]]))
        self.assertIsNone(resized["final_changes"])
        self.assertIsNone(resized["onset"])

    @unittest.skipUnless(os.environ.get("TDDE_RECEIPT_CASE"), "Julia receipt fixture")
    def test_frozen_replay(self):
        packet = json.loads(Path(os.environ["TDDE_RECEIPT_CASE"]).read_bytes())

        def replay(rows):
            audit = ReceiptAudit()
            for i, row in enumerate(rows):
                audit.verify(dict(receipt_dimensions_version=1),
                             dict(query_batch=dict(transfer=False), receipt_dimensions=row["contract"]),
                             dict(receipt_dimensions=row["result"]), row["event"],
                             packet["observations"][i], packet["observations"][i+1])

        replay(packet["rows"])
        for test in range(5):
            rows = deepcopy(packet["rows"])
            if test == 0:
                rows[1]["contract"]["rows"][0]["source"] = "r3"
            elif test == 1:
                rows[2]["result"]["actual"]["returned"] = False
            elif test == 2:
                rows[3]["result"]["complete"] = [1]
            elif test == 3:
                rows[7]["contract"]["command"][1] += 1
            else:
                rows[8]["result"]["actual"]["final_changes"] = 0
            with self.assertRaises(ValueError):
                replay(rows)
