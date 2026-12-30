from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import v22_search_arms as search
from scripts.v22_forks import RESET
from scripts.v22_receipts import digest


class PairedSearch(TestCase):
    def setUp(self):
        self.history = [
            dict(step=0, action=RESET, event="e0", command="c0",
                 response=dict(frame=[[[1, 1], [0, 2]]], available_actions=[1, 6])),
            dict(step=1, action=(1, -1, -1), prefix="p", decision="d", command="c1",
                 response=dict(frame=[[[3, 3], [0, 2]]]))]
        self.probe = dict(seal="s", sites=[1, 2], values=[3, 4], reference=1, prior=1,
                          binding="b", problem="goal", offered=[1, -1, -1], without=[6, 0, 1],
                          selected=[1, -1, -1], served=True, changed=True, status="proposal",
                          trigger="failure", event="e1", result="refuted", net=-2)
        self.rows = [dict(command="c1", decision="d", step=1, prefix="p", before="e0",
                          search_experiment=self.probe)]

    def test_no_selection_by_receipt_or_same_command(self):
        left = search.schedule(self.rows)
        self.probe.update(net=2, result="supported")
        self.assertEqual(left, search.schedule(self.rows))
        self.assertNotIn("result", left[0])
        self.assertNotIn("event", left[0])
        self.probe.update(without=self.probe["selected"], changed=False)
        self.assertEqual(search.schedule(self.rows), [])
        self.probe.update(changed=True)
        with self.assertRaises(ValueError):
            search.schedule(self.rows)

    def test_prefix_parameters_and_stale_member(self):
        for field, bad in (("decision", "d2"), ("before", "e1"), ("alternative", [6, 1, -1]),
                           ("prior", 2), ("sites", [1, 1]), ("prefix", "other"), ("step", 2)):
            plan = search.schedule(self.rows)
            plan[0][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                search.fixtures(self.history, plan)

    def test_no_posthoc_prediction_or_action_authority(self):
        item, = search.fixtures(self.history, search.schedule(self.rows))
        pair = {arm:dict(card="card"+arm, guid="guid"+arm, status="aligned") for arm in search.SIDES}
        replies = dict(selected=self.history[1]["response"], alternative=dict(frame=[[[3, 1], [0, 9]]]))
        actual = search.outcome(item, self.history, pair, replies)
        self.assertTrue(actual["reproduced"])
        self.assertEqual(actual["verdict"], "selected_only")
        self.assertEqual(actual["measurements"]["alternative"]["outside"], 1)
        self.assertFalse(actual["causal_credit"])
        for reason in ("divergent", "boundary", "unreproduced", "indirect"):
            case, arms, response = deepcopy((item, pair, replies))
            if reason == "unreproduced":
                response["selected"] = response["alternative"]
            elif reason == "indirect":
                case["served"] = False
            else:
                arms["alternative"]["status"] = reason
                response["alternative"] = None
            self.assertEqual(search.outcome(case, self.history, arms, response)["verdict"], "unknown")

    def test_empty_and_extra_exchange(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            search.run(None, root, "unit", [], [])
            report = search.review(root, "unit", [], [], set())
            self.assertEqual(report["cases"], [])
            (root/"search"/"selected").mkdir()
            (root/"search"/"selected"/"0.jsonl.gz").touch()
            with self.assertRaises(ValueError):
                search.review(root, "unit", [], [], set())

    def test_binding_and_wires_checked_again(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            plans = search.schedule(self.rows)
            def fake_read(game, prefix, command, dest, seal):
                name = dest.parent.name
                return dict(card=name, guid=name, status="aligned", verified=1,
                            sha256=digest(dest.read_text())), self.history[1]["response"]
            with patch("scripts.v22_forks.official"), patch("scripts.v22_forks.capture_arm",
                    side_effect=lambda *args: args[-2].write_text("ok")), patch("scripts.v22_forks.read_arm", fake_read):
                search.run(None, root, "unit", self.history, plans)
                used = set()
                report = search.review(root, "unit", self.history, plans, used)
                self.assertEqual(search.statistics([report])["verdicts"], {"both":1})
                with self.assertRaises(ValueError):
                    search.review(root, "unit", self.history, plans, used)
                (root/"search"/"selected"/"0.jsonl.gz").write_text("changed")
                with self.assertRaises(ValueError):
                    search.review(root, "unit", self.history, plans, set())
                plans[0]["binding"] = "other"
                with self.assertRaises(ValueError):
                    search.review(root, "unit", self.history, plans, set())
