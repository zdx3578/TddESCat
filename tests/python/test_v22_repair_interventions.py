from copy import deepcopy
from unittest import TestCase

from tests.bench.v22_repair_interventions import comparison, observations, schedule, score


class PhaseRepairPairs(TestCase):
    def setUp(self):
        self.program = dict(definition="repair", admission=None, cells=[[0, 0, 1], [2, 0, 3]], old=4,
                            value=5, phase=dict(index=0))
        self.frames = [dict(frame=[[[4, 2, 4]]]), dict(frame=[[[5, 2, 5]], [[4, 2, 4]]])]
        self.history = [dict(event="e0", action=(0, -1, -1), response=self.frames[0])]
        self.rows = []
        for i in (1, 2):
            self.history.append(dict(event="e"+str(i), action=(3, -1, -1), response=self.frames[0],
                                     step=i, prefix=str(i)))
            response = dict(scope=dict(before="e"+str(i-1)), trace=dict(parts=[deepcopy(self.program)]),
                            seal="seal")
            call = dict(command=[1, -1, -1], proposed=False, response=response)
            menu = dict(experiment=True, legal=[1, 3], commands=[call["command"]], calls=[call])
            self.rows.append(dict(decision=dict(menu=menu, command=[3, -1, -1])))
        self.links = [dict(child=dict(event="e1", definition="repair"))]

    def planned(self):
        return list(schedule(self.history, self.rows, self.links))

    def test_only_before_bound_nonempty_trials(self):
        item, = self.planned()
        self.assertEqual(item["step"], 2)
        self.assertFalse(item["proposed"])
        menu = self.rows[1]["decision"]["menu"]
        menu["experiment"] = False
        self.assertFalse(self.planned())
        menu["experiment"] = True
        menu["commands"] = []
        self.assertFalse(self.planned())
        call, = menu["calls"]
        menu["commands"] = [call["command"]]
        p, = call["response"]["trace"]["parts"]
        p["admission"] = "qualified"
        self.assertFalse(self.planned())
        p["admission"] = None
        p["cells"] = []
        self.assertFalse(self.planned())
        call["response"]["scope"]["before"] = "foreign"
        with self.assertRaises(ValueError):
            self.planned()

    def test_no_inferred_holds_or_frame_substitution(self):
        frame = self.frames[0]["frame"][0]
        value = score(frame, self.frames[1], self.program)
        self.assertEqual(value, dict(status="hit", targets=2, wrong=[]))
        self.program["phase"]["index"] = None
        self.assertEqual(score(frame, self.frames[1], self.program)["status"], "miss")
        self.program["phase"]["index"] = 4
        self.assertEqual(score(frame, self.frames[1], self.program)["status"], "missing_phase")
        self.program["phase"]["index"] = 0
        self.assertEqual(score(frame, dict(frame=[[[0]]]), self.program)["status"], "unaligned")
        self.program["cells"].append([0, 0, 2])
        with self.assertRaises(ValueError):
            score(frame, self.frames[1], self.program)

    def test_recompute_whole_group(self):
        item, = self.planned()
        pair = dict(issued=self.frames[0], probe=self.frames[1])
        result = comparison(self.history, item, pair)
        self.assertEqual(result["outcomes"][0]["outcome"], "probe_only")
        for other in (None, pair["probe"]):
            self.assertEqual(comparison(self.history, item, dict(pair, issued=other))["status"], "incomparable")
        item["programs"].append(dict(self.program, definition="other", cells=[[1, 0, 1]], old=2))
        result = comparison(self.history, item, pair)
        self.assertEqual(result["outcomes"][1]["outcome"], "neither")
        result.update(index=0, evidence={k: dict(receipt=k) for k in pair})
        scoped = lambda: list(observations(self.history, dict(items=[item]), dict(results=[result])))
        row, = scoped()
        self.assertEqual(row["complete"], dict(issued=False, probe=False))
        result["outcomes"].reverse()
        with self.assertRaises(ValueError):
            scoped()
