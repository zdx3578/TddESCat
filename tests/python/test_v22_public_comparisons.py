"""轨迹对照使用同一实收前的知识。"""
from unittest import TestCase

from scripts.v22_public_comparisons import Reference, panel, split
from scripts.v22_health import identity


class Comparisons(TestCase):
    def test_complete_click_and_intermediate_reversal(self):
        history = Reference()
        a = (6, 1, 0)
        b = (6, 0, 1)
        first = history.issue(a, "x")
        history.close(a,"x", "one", ("z","x"))
        self.assertIsNone(first["latest"])
        self.assertIsNone(history.issue(b, "x")["latest"])
        self.assertEqual(history.issue(a, "x")["latest"]["source"], "one")
        self.assertIsNone(history.issue(a,"s")["same_start"])
        peers = history.issue(a,"x")
        self.assertEqual(peers["same_start"],peers["latest"])
        history.close(a,"x","two",("x",))
        history.clear()
        self.assertIsNone(history.issue(a,"x")["same_start"])
        x = dict(step=2, event="two", action=list(a), boundary="continuous",ordered="fulfilled",
                 endpoint="unknown", restored=2, transitions=4, sites={"actual":0})
        y = split(x,peers,("z","x"))
        self.assertEqual(y["references"]["unchanged"]["endpoint"], "fulfilled")
        self.assertEqual(y["references"]["unchanged"]["ordered"], "violated")
        self.assertEqual(y["references"]["latest"]["ordered"], "fulfilled")
        self.assertIn("restored",y["sets"])
        self.assertNotIn("unchanged",y["sets"])
        self.assertNotIn("multi_position_endpoint",y["sets"])

    def test_latest_edit_program_preserves_background_and_stops_at_guard(self):
        h = Reference()
        key = (1,-1,-1)
        x,y = [[2,1]],[[5,1]]
        h.close(key,identity(x),"first",(identity(y),identity(x)),x,[y,x])
        trial = [[2,6]]
        self.assertEqual(h.issue(key,identity(trial),trial)["latest_edits"]["images"],
                         (identity([[5,6]]),identity(trial)))
        self.assertIsNone(h.issue(key,identity(y),y)["latest_edits"])
        h.clear()
        self.assertIsNone(h.issue(key,identity(x),x)["latest_edits"])

    def test_unknown_denominator_partial_and_regression(self):
        rows = []
        for a,b in [("fulfilled","fulfilled"), ("unknown","fulfilled"),
                    ("violated","unknown"), ("missing_check","unknown"), ("fulfilled","violated")]:
            rows.append(dict(ordered=a,references=dict(latest=dict(ordered=b))))
        data = panel(rows,"ordered","latest")
        self.assertEqual(data["net"],0)
        self.assertEqual(data["common_net"],1)
        self.assertEqual(data["eligible"],5)
        self.assertEqual(data["current"]["coverage"]["rate"],3/5)
        self.assertEqual(data["counts"]["lost_correct"],1)
        self.assertEqual(data["counts"]["added_wrong"],1)
        self.assertEqual(data["counts"]["both_missing"],1)
        self.assertIsNone(panel([],"ordered","latest")["difference"])

    def test_no_comparison_across_episode_or_unconfirmed_answer(self):
        r = dict(boundary="level_boundary",step=1,event="end",action=[1,-1,-1])
        self.assertIsNone(split(r,{},("z",)))
        r.update(boundary="continuous",transitions=1,restored=0,sites={"actual":1},
                 ordered="fulfilled",endpoint="fulfilled")
        with self.assertRaises(ValueError):
            split(r,Reference().issue((1,-1,-1),"x"),())
