"""从原始命令、帧与回执重建合约的破坏性对照。"""
from unittest import TestCase
import numpy as np

from scripts.v22_generated_reads import original
from scripts.v22_search_experiments import discover


class SearchExperiments(TestCase):
    def test_no_retroactive_click_after_arbitration(self):
        from scripts.v22_search_experiments import proposal_commands
        from scripts.v22_operational import digest
        a,b,c = (6,1,0),(6,2,0),(6,3,0)
        def stamp(order):
            return dict(version=1,slot=order.index(c)+1 if c in order else 0,seal=digest(order))
        def replay(order, marker, selected=c, before="e", supplemental=True):
            original = dict(before="e",competition=[dict(action=list(k)) for k in (a,b)])
            extra = dict(work=dict(before="e",competition=[dict(action=list(c))]))
            record = dict(scalar_work=original,scalar_supplement=extra if supplemental else None,
                          search_experiment=dict(competition=marker))
            return proposal_commands(order,selected,before,record)
        issued = [a,c,b]
        self.assertEqual(replay(issued,stamp([a,b])),[a,b])
        self.assertEqual(replay(issued,stamp([c,a,b])),[c,a,b])
        for args in (([b,c,a],stamp([a,b])), (issued,stamp([a,b]),c,"e",False),
                     (issued,stamp([a,b]),c,"f"), (issued,dict(stamp([a,b]),slot=1)),
                     (issued,stamp([a,b]),a), (issued,None), (issued,dict(stamp([a,b]),slot=False)),
                     ([a,b,c,c],stamp([a,b])),(issued,dict(stamp([a,b]),version=2))):
            with self.assertRaises(ValueError):
                replay(*args)

    def test_both_triggers_and_removal(self):
        images = [np.array([1, 2, 2, 2]), np.array([2, 3, 4, 3]), np.array([1, 3, 4, 3]),
                  np.array([3, 3, 4, 3]), np.array([1, 4, 4, 5])]
        samples = [original(dict(before_ref=f"e{i}", event_id=f"e{i+1}"),
                            [i % 2 + 1, -1, -1], images[i], [images[i+1]]) for i in range(4)]
        def study(i, mode="full"):
            return discover(samples[:i], images[i].reshape(1, -1), [(1, -1, -1)], {}, mode, 8, None)

        first = study(2)["choice"]
        self.assertEqual((first["trigger"], first["sites"], first["values"]), ("opportunity", [1], [3, 4]))
        self.assertEqual(first["problem"], study(2, "shadow")["choice"]["problem"])
        self.assertIsNone(study(2, "no_opportunity")["choice"])
        second = study(4)["choice"]
        self.assertEqual((second["trigger"], second["conflict"]), ("failure", ["e1", "e3"]))
        self.assertIsNone(study(4, "no_failure")["choice"])

    def test_real_origin_and_independent_payment(self):
        from scripts.v22_search_experiments import ExperimentReview, CATALOG, admission, measure, probe_for, summary, totals
        from scripts.v22_operational import digest
        from hashlib import sha256

        a = np.array([1, 2, 2, 2], dtype=np.uint8)
        b = np.array([2, 3, 4, 3], dtype=np.uint8)
        c = np.array([1, 3, 4, 3], dtype=np.uint8)
        samples = [original(dict(before_ref="e0", event_id="e1"), [1, -1, -1], a, [b]),
                   original(dict(before_ref="e1", event_id="e2"), [2, -1, -1], b, [c])]
        selected = [1, -1, -1]
        plan = discover(samples, c.reshape(1, -1), [selected], {}, "full", 8, None)
        plan.update(version=1, before="e2", anchor="e0", build="build", catalog=CATALOG, mode="full",
                    menu=[1, 2, 6, 7], reads=["e0", "e1", "e2"], origins=["e1"],
                    protection=dict(remaining=8, image=digest([[1, 4], sha256(c.tobytes()).hexdigest()])))
        probe = probe_for("e2", plan["choice"])
        question = probe["question"]
        choice = dict(action=dict(id=1), question=question)
        candidate = dict(**choice, search_probe=probe, source="effect_discrimination", reason="test_search_experiment",
                         subject=[probe["problem"]], control=False, ready=True)
        replay = dict(source="search_experiment", removed=[1], changed_question=False,
                      changed_command=False, replay=dict(choice=choice))
        arb = dict(choice=choice, candidates=[candidate], served=[question], ranking_ready=[question],
                   source_replay=dict(contrasts=[replay]))
        order = admission(arb, plan, selected)
        event = dict(before_ref="e2", event_id="e3", action=dict(id=1), completion="confirmed")
        decision = dict(search_experiment=order, candidates=[choice], action=choice["action"],
                        task_arbitration=arb, generated_route=dict(offer=None, rebind=dict(status="absent")),
                        generated_reads=dict(reads=plan["reads"]), step_review=dict(route=dict(remaining=8)))
        prior, data = dict(frame=[[c.tolist()]], available_actions=plan["menu"]), dict(frame=[[[2, 3, 4, 3]]])
        groups = {"e1": "origin", "e2": "e2"}
        roots = {**groups, "e3": "e3"}
        plan["origins"] = ["origin"]
        decision["search_experiment"] = order = admission(arb, plan, selected)
        check = dict(search_experiment=measure(order, "e3", "continuous", data, roots))
        self.assertEqual(check["search_experiment"]["net"], -1)
        self.assertEqual(measure(order, "e3", "continuous", data, groups)["status"], "unknown")
        self.assertEqual(measure(order, "e3", "continuous", data, dict(roots, e3="e2"))["separation"], "overlap")
        self.assertIsNone(measure(order, "e3", "boundary", data, roots)["net"])

        def verify(bound=False, **updates):
            r = ExperimentReview("full", "build", bound_competition=bound)
            r.groups.update(groups)
            args = dict(event=event, decision=decision, check=check, prior=prior, data=data,
                        boundary="continuous", samples=samples, projections={})
            return r.verify(**{**args, **updates})

        row = verify()
        marker = dict(version=1,slot=1,seal=digest([selected]))
        stamped = admission(arb,dict(plan,competition=marker),selected)
        payment = dict(search_experiment=measure(stamped,"e3","continuous",data,roots))
        frozen = dict(decision,search_experiment=stamped)
        rebound = verify(True,decision=frozen,check=payment)
        self.assertEqual((row["problem"],row["selected"],row["errors"]),
                         (rebound["problem"],rebound["selected"],rebound["errors"]))
        with self.assertRaises(ValueError):
            verify(True)
        with self.assertRaises(ValueError):
            verify(False,decision=frozen,check=payment)
        self.assertEqual(row["result"], "refuted")
        self.assertEqual(["origin"],row["origins"])
        self.assertEqual((row["confirmation"], row["actual"], row["errors"][0]),("e3",[2],1))
        self.assertEqual(row["peers"],dict(unchanged=1,original=0,latest=0,latest_event="e1"))
        self.assertIn(row["problem"],[q["problem"] for q in row["candidates"]])
        counts = summary([{"search_experiment": row}])
        self.assertEqual(totals([counts, counts])["all_net_member_hits"], -2)
        with self.assertRaises(ValueError):
            verify(check=dict(search_experiment={**check["search_experiment"], "net": 1}))
        with self.assertRaises(ValueError):
            verify(decision=dict(decision, search_experiment=dict(order, authority=True)))
        with self.assertRaises(ValueError):
            verify(event=dict(event, action=dict(id=2)))
        with self.assertRaises(ValueError):
            verify(data=dict(frame=[[[4, 3, 4, 3]]]))
        with self.assertRaises(ValueError):
            admission(dict(arb, source_replay=dict(contrasts=[dict(replay, removed=[2])])), plan, selected)

    def test_coordinate_and_guard_lifetime(self):
        from scripts.v22_generated_routes import source_coverage
        from scripts.v22_search_experiments import representatives
        a, b, c = map(np.array, ([1, 2, 2, 2], [2, 3, 4, 3], [1, 3, 4, 3]))
        commands = [(6, 0, 1), (6, 1, 1), (6, 0, 0), (6, 1, 0)]
        samples = [original(dict(before_ref="a", event_id="b"), [6, 1, 0], a, [b]),
                   original(dict(before_ref="b", event_id="c"), [2, -1, -1], b, [c])]
        frame = c.reshape(2, 2)
        self.assertEqual(representatives(samples, frame, commands), commands)
        choice = discover(samples, frame, commands, {}, "full", 8, None)["choice"]
        self.assertEqual(choice["verification"]["projection"], "click")
        self.assertEqual(choice["verification"]["nodes"], len(choice["ports"])-1)
        self.assertEqual(choice["values"][0], frame[choice["command"][2], choice["command"][1]])
        with self.assertRaises(ValueError):
            representatives(samples, frame, [(6, 2, 0)])
        source = np.array([1, 3])
        final = np.array([2, 3])
        hold = {(1, 0): 3}
        def audit(command, frames):
            occurrence = original(dict(before_ref="a", event_id="b"), [1, -1, -1], source, frames)
            return source_coverage((command, -1, -1), [occurrence], source.reshape(1, 2), {(0, 0): 2}, hold, ["b"])
        self.assertEqual(audit(1, [final]), (True, False))
        self.assertEqual(audit(2, [final]), (False, False))
        self.assertEqual(audit(1, [np.array([2, 4]), final]), (False, True))

    def test_version_cannot_be_selected_by_record(self):
        from unittest.mock import patch
        from scripts import v22_step_contract as contract
        with patch.object(contract, "experiments_supplied", return_value=True):
            record = dict(search_experiment_version=1, search_experiment_mode="full")
            self.assertEqual(contract.experiment_declaration("commit", record), "full")
            for bad in ({}, dict(record, search_experiment_version=True),
                        dict(record, unified_search_mode="shadow"), dict(record, search_experiment_mode="opaque")):
                self.assertRaises(ValueError, contract.experiment_declaration, "commit", bad)
        with patch.object(contract, "experiments_supplied", return_value=False):
            self.assertRaises(ValueError, contract.experiment_declaration, "commit", record)
