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

    def test_admitted_requires_a_strictly_earlier_receipt_and_full_emission(self):
        grant = dict(id="grant", definition="repair", event="e1")
        link = dict(child=dict(event="e0", definition="repair"),
                    validation=dict(event="e1", use="consumer", grant=grant))
        plan = lambda: list(schedule(self.history, self.rows, [link, deepcopy(link)], admitted=True))
        call = self.rows[1]["decision"]["menu"]["calls"][0]
        response = call["response"]
        response["trace"]["parts"][0]["admission"] = "grant"
        response["relations"] = [dict(phase=self.program["phase"], writes=[[0, 0, 4, 5], [2, 0, 4, 5]])]
        self.assertEqual(plan()[0]["programs"][0]["qualification"]["use"], "consumer")
        self.assertEqual(len(plan()[0]["programs"]), 1)
        grant["id"] = "other"
        with self.assertRaises(ValueError):
            plan()
        grant["id"] = "grant"
        response["relations"][0]["writes"].pop()
        self.assertFalse(plan())
        response["relations"][0]["writes"].append([2, 0, 4, 6])
        self.assertFalse(plan())
        response["relations"][0]["writes"][-1][-1] = 5
        link["validation"]["event"] = grant["event"] = "e2"
        self.assertFalse(plan())
        link["validation"]["event"] = grant["event"] = "e1"
        response["trace"]["parts"][0]["admission"] = None
        self.assertFalse(plan())

    def test_admitted_cannot_cross_reset_or_rotate_its_source(self):
        grant = dict(id="grant", definition="repair", event="e1")
        link = dict(child=dict(event="e0", definition="repair"),
                    validation=dict(event="e1", use="consumer", grant=grant))
        response = self.rows[1]["decision"]["menu"]["calls"][0]["response"]
        response["trace"]["parts"][0]["admission"] = "grant"
        response["relations"] = [dict(phase=self.program["phase"], writes=[[0, 0, 4, 5], [2, 0, 4, 5]])]
        plan = lambda: list(schedule(self.history, self.rows, [link], admitted=True))
        self.assertEqual(len(plan()), 1)
        grant["definition"] = "foreign"
        with self.assertRaises(ValueError):
            plan()
        grant["definition"] = "repair"
        self.history.insert(2, dict(event="other", action=(0, -1, -1)))
        response["scope"]["before"] = "other"
        self.assertFalse(plan())

    def test_phase_only_writes_may_already_be_predicted(self):
        from tests.bench.v22_repair_interventions import reissued_overlap
        before = self.history[0]
        item = dict(self.history[1], decision="decision", response=self.frames[1])
        decision = dict(effect_invention=dict(command=[3, -1, -1], participation="same_command"),
                        adjacent_effect=dict(before="e0", forecast=dict(command=[3, -1, -1],
                                                                          edits=[[0, 0, 0, 4, 5]])))
        use = dict(event="e1", before="e0", independent=True, use="first", phase=0,
                   unique_phase_writes=[[0, 0, 4, 5], [2, 0, 4, 5]])
        record = ("repair", use)
        check = lambda: reissued_overlap(before, item, decision, [record, record])
        got = check()
        self.assertEqual(len(got["intermediate"]), 2)
        self.assertEqual(got["already_predicted"], [])
        item["response"] = dict(frame=[self.frames[1]["frame"][0]])
        got = check()
        self.assertEqual(got["already_predicted"], [(0, 0, 4, 5)])
        self.assertEqual(got["outside_adjacent"], [(2, 0, 4, 5)])
        self.assertEqual(len(got["consumers"]), 1)
        use["unique_phase_writes"][1][-1] = 1
        with self.assertRaises(ValueError):
            check()
        use["unique_phase_writes"][1][-1] = 5
        decision["adjacent_effect"]["before"] = "later"
        with self.assertRaises(ValueError):
            check()

    def test_live_use_requires_a_matching_decision_file(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from tests.bench.v22_repair_interventions import live_rows, file_digest
        with TemporaryDirectory() as root:
            path = Path(root) / "decisions"
            path.mkdir()
            f = path / "c.json"
            f.write_text('{"effect_invention":{"command":[3,-1,-1]}}')
            history = [self.history[0], dict(self.history[1], command="c", decision=file_digest(f))]
            self.assertEqual(len(list(live_rows(Path(root), history))), 1)
            f.write_text('{}')
            with self.assertRaises(ValueError):
                list(live_rows(Path(root), history))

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
