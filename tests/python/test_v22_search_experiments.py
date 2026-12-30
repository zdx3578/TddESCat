"""从原始命令、帧与回执重建合约的破坏性对照。"""
from unittest import TestCase
import numpy as np

from scripts.v22_generated_reads import original
from scripts.v22_search_experiments import discover


class SearchExperiments(TestCase):
    def test_missing_without_conflict_is_reopened_only_by_a_matching_new_input(self):
        from scripts.v22_operational import digest
        frames = [np.array(row, dtype=np.uint8) for row in ([1,2],[2,2],[1,2],[2,2],[1,3])]
        samples = [original(dict(before_ref=f"e{i}", event_id=f"e{i+1}"),
                            [1+i%2, -1, -1], frames[i], [frames[i+1]]) for i in range(4)]
        def plan(n, mode="full", remaining=8, **kwargs):
            return discover(samples[:n], frames[n].reshape(1,2), [(1,-1,-1)], {}, mode,
                            remaining, None, **kwargs)
        legacy = plan(2)
        self.assertEqual((legacy["status"],legacy["unresolved"]), ("no_opportunity",None))
        self.assertNotIn("frontier", legacy)
        problem = digest(["e0",1,[1],1,0])
        first = plan(2, pending={})
        self.assertEqual(first["status"],"waiting")
        self.assertEqual(first["unresolved"],dict(problem=problem,conflict=[],reason="missing_input",
                                                  wake="new_visible_input"))
        self.assertEqual(first["frontier"]["pending"],[dict(problem=problem,button=1,site=1,members=1,
                                                            prior=1,source="e1",support=1)])
        ref = dict(before="e2",event="e3",slot=3,seal=digest(first))
        opened = {problem:ref}
        after = plan(4,pending=opened)
        self.assertEqual(after["frontier"]["resumed"],[dict(problem=problem,previous=ref,input=2,
                                                            appeared="e4",source="e1",support=2)])
        self.assertEqual(after["choice"],plan(4)["choice"])
        self.assertEqual(after["choice"]["ports"],[2])
        self.assertEqual(after["choice"]["values"],[3])
        self.assertIsNone(after["choice"]["previous"])
        for opts in (dict(mode="shadow"),dict(mode="no_retention"),dict(mode="no_discovery"),
                     dict(remaining=1),dict(available=False)):
            self.assertEqual(plan(4, pending=opened,**opts)["frontier"]["resumed"], [])
        for bad in (dict(ref,event="e4"),dict(ref,before="e1"),dict(ref,slot=5)):
            with self.assertRaises(ValueError):
                plan(4,pending={problem:bad})
        # The new input may agree with the reference. Recover its source
        # without inventing a disagreement, a vote, service or a payment.
        from scripts.v22_growth_evidence import Growth
        extra = original(dict(before_ref="e4",event_id="e5"), [2,-1,-1],frames[4],[frames[2]])
        seen = []
        agreed = discover([*samples,extra], frames[2].reshape(1,2), [(1,-1,-1)], {}, "full", 8, None,
                          pending=opened, audit=seen)
        self.assertEqual((agreed["status"],agreed["choice"]),("no_opportunity",None))
        self.assertEqual(len(agreed["frontier"]["resumed"]),1)
        self.assertEqual([(r["problem"],r["status"],r["options"]) for r in seen], [(problem,"input_ready",0)])
        self.assertEqual(seen[0]["resumed"]["appeared"],"e4")
        late = dict(ref,slot=5,event="e5",before="e4")
        with self.assertRaises(ValueError):
            discover([*samples,extra],frames[2].reshape(1,2),[(1,-1,-1)],{},"full",8,None,pending={problem:late})
        growth = Growth()
        growth.experiment(dict(step=1),dict(problem=None,candidates=[
            dict(problem=problem, trigger="prerequisite", status="missing_input")]))
        growth.experiment(dict(step=2),dict(problem=None,candidates=seen))
        self.assertEqual(growth.states["experiment",problem]["status"],"input_ready")
        self.assertEqual((growth.counts["experiment_bound"],growth.counts["independent"]),(0,0))

    def test_waiting_protocol_comes_only_from_the_producer(self):
        from pathlib import Path
        from unittest.mock import patch
        from scripts.v22_step_contract import waiting_supplied
        root = Path(__file__).resolve().parents[2]
        omissions = [None]
        def sources(_, tags):
            return {k:(root/k).read_bytes() for k in tags if k != omissions[0]}
        with patch("scripts.v22_capabilities.snapshot",side_effect=sources):
            self.assertTrue(waiting_supplied("working-implementation"))
            for name in ("julia/TddESCat/src/ExperimentSearch.jl","julia/TddESCat/src/ExperimentPayment.jl",
                         "scripts/v22_search_experiments.py"):
                omissions[0] = name
                with self.assertRaises(ValueError):
                    waiting_supplied("without-"+name)
        with patch("scripts.v22_capabilities.snapshot",return_value={}):
            self.assertFalse(waiting_supplied("legacy-implementation"))

    def test_review_preserves_original_protocol_and_checks_recovery_before_payment(self):
        from copy import deepcopy
        from hashlib import sha256
        from scripts.v22_operational import digest
        from scripts.v22_search_experiments import ExperimentReview, CATALOG, admission, measure, probe_for, summary

        images = [np.array(row, dtype=np.uint8) for row in ([1,2],[2,2],[1,2],[2,2],[1,3],[3,3])]
        samples = [original(dict(before_ref=f"e{i}", event_id=f"e{i+1}"),
                            [1+i%2, -1, -1], images[i], [images[i+1]]) for i in range(5)]
        groups = {f"e{i}":f"e{i}" for i in range(1,6)}
        def issue(i, pending, edit=None):
            s, image = samples[i], images[i]
            action = dict(id=s.command[0])
            event = dict(before_ref=s.before,event_id=s.event,action=action,completion="confirmed")
            p = discover(samples[:i],image.reshape(1,2),[s.command],{},"full",8,None,pending=pending)
            choice = p["choice"]
            plan = dict(p,version=1,before=s.before,anchor="e0",build="test",catalog=CATALOG,mode="full",
                        menu=[1,2],reads=[f"e{j}" for j in range(i+1)],origins=choice["sources"] if choice else [],
                        protection=dict(remaining=8,image=digest([[1,2],sha256(image.tobytes()).hexdigest()])),
                        competition=dict(version=1,slot=1,seal=digest([s.command])))
            arb = dict(candidates=[])
            if choice:
                probe = probe_for(s.before,choice)
                q = probe["question"]
                pick = dict(question=q,action=action)
                entry = dict(pick,search_probe=probe,source="effect_discrimination",reason="test_search_experiment",
                             subject=[probe["problem"]],control=False,ready=True)
                replay = dict(source="search_experiment",removed=[1],changed_question=False,changed_command=False,
                              replay=dict(choice=pick))
                arb = dict(candidates=[entry],choice=pick,served=[q],ranking_ready=[q],source_replay=dict(contrasts=[replay]))
            if edit:
                edit(plan)
            order = admission(arb,plan,s.command)
            decision = dict(search_experiment=order,action=action,candidates=[dict(action=action)],task_arbitration=arb,
                            generated_route=dict(offer=None,rebind=dict(status="absent")),
                            generated_reads=dict(reads=plan["reads"]),step_review=dict(route=dict(remaining=8)))
            data = dict(frame=[[images[i+1].tolist()]])
            check = dict(search_experiment=measure(order,s.event,"continuous",data,groups))
            return dict(event=event,decision=decision,check=check,prior=dict(frame=[[image.tolist()]],available_actions=[1,2]),
                        data=data,boundary="continuous",samples=samples[:i],projections={})

        def observer(enabled):
            r = ExperimentReview("full","test",bound_competition=True,waiting_protocol=enabled)
            r.groups.update(e1="e1",e2="e2")
            return r
        old, opening = issue(2,None), issue(2,{})
        legacy = observer(False).verify(**old)
        self.assertNotIn("frontier",legacy)
        self.assertEqual(legacy["status"],"no_opportunity")
        for enabled, wrong in ((False,opening),(True,old),
                               (True,issue(2,{},lambda p:p["frontier"]["pending"].clear()))):
            with self.assertRaises(ValueError):
                observer(enabled).verify(**wrong)
        cut = deepcopy(opening)
        cut["boundary"] = cut["check"]["search_experiment"]["boundary"] = "boundary"
        interrupted = observer(True)
        interrupted.verify(**cut)
        self.assertEqual(interrupted.pending,{})
        refused = observer(True)
        cut["check"]["search_experiment"]["net"] = 1
        with self.assertRaises(ValueError):
            refused.verify(**cut)
        self.assertEqual(refused.pending,{})
        review = observer(True)
        row = review.verify(**opening)
        initial = row
        self.assertEqual((row["status"],row["result"],row["net"]),("waiting","not_issued",None))
        problem = row["frontier"]["pending"][0]["problem"]
        expected = {problem:dict(before="e2",event="e3",slot=3,seal=row["seal"])}
        self.assertEqual(review.pending,expected)
        review.verify(**issue(3,expected))
        for edit in (lambda p:p["frontier"]["resumed"].clear(),
                     lambda p:p["frontier"]["resumed"][0].update(appeared="e3"),
                     lambda p:p["frontier"]["resumed"][0]["previous"].update(seal="other")):
            with self.assertRaises(ValueError):
                review.verify(**issue(4,deepcopy(expected),edit))
        row = review.verify(**issue(4,expected))
        self.assertEqual(row["frontier"]["resumed"][0]["previous"],expected[problem])
        counts = summary([dict(search_experiment=r) for r in (initial,row)])
        self.assertEqual((counts["prerequisite_pending"],counts["prerequisite_resumed"],counts["all_served"]),(1,1,1))
        self.assertNotIn("prerequisite_pending",summary([dict(search_experiment=legacy)]))
        self.assertTrue(row["served"])
        self.assertEqual((row["result"],row["separation"]),("supported","separate"))
        self.assertNotIn(problem,review.pending)
        review.reset()
        self.assertEqual(review.pending,{})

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
        survivor = dict(action=choice["action"], question="independent")
        deferred = dict(arb, choice=survivor, ranking_ready=["independent"], ready=[question, "independent"],
                        served=[question, "independent"], service_vote_version=1,
                        source_replay=dict(contrasts=[dict(replay, replay=dict(choice=survivor))]))
        with self.assertRaises(ValueError):
            admission(deferred, plan, selected)
        passive = admission(deferred, plan, selected, companions=True)
        self.assertTrue(passive["companion"] and passive["served"] and not passive["ranked"])
        self.assertFalse(passive["authority"] or passive["changed"])
        for bad in (dict(served=["independent"]), dict(ready=["independent"]), dict(service_vote_version=0),
                    dict(choice=choice), dict(candidates=[dict(candidate, control=True)])):
            with self.assertRaises(ValueError):
                admission(dict(deferred, **bad), plan, selected, companions=True)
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

        def verify(bound=False, companions=False, **updates):
            r = ExperimentReview("full", "build", bound_competition=bound, companions=companions)
            r.groups.update(groups)
            args = dict(event=event, decision=decision, check=check, prior=prior, data=data,
                        boundary="continuous", samples=samples, projections={})
            return r.verify(**{**args, **updates})

        row = verify()
        side = admission(deferred, plan, selected, companions=True)
        record = dict(decision, task_arbitration=deferred, search_experiment=side)
        bill = dict(search_experiment=measure(side, "e3", "continuous", data, roots))
        passive = verify(companions=True, decision=record, check=bill)
        self.assertEqual((passive["companion"], passive["ranked"], passive["served"], passive["net"]),
                         (True, False, True, -1))
        with self.assertRaises(ValueError):
            verify(decision=record, check=bill)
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
