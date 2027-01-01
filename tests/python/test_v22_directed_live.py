"""Unlabelled pre-registration fixture. Only a prior physical response can drive the next call."""
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
import os
import gzip
import json
from scripts import v22_directed_study as study, v22_revision_uses as revisions

from tests.bench import v22_directed_live as live


class Demo:
    def call(self, game, issue):
        c, x, y = issue.command
        self.n = self.n+1 if c else 0
        code = issue.step % 3
        pixels = [[0]*64 for _ in range(64)]
        pixels[0][0] = code
        pixels[1][0] = 1 if self.n%3 else 0
        return dict(state="NOT_FINISHED", levels_completed=0, win_levels=1, full_reset=not c,
                    available_actions=list(range(1,8)), frame=[pixels],
                    action_input=dict(id=c, data={} if c != 6 else dict(x=x,y=y)))


class Smoke(unittest.TestCase):
    def test_client(self):
        if "TDDE_REVERSE_JULIA" not in os.environ:
            self.skipTest("Run the native protocol check")
        cfg = live.CONFIG
        block, _, _ = live.declaration(cfg)
        with TemporaryDirectory() as d:
            out = Path(os.environ.get("TDDE_DIRECTED_WORK", d))
            out.mkdir(exist_ok=True)
            julia = Path(os.environ["TDDE_REVERSE_JULIA"])
            with live.client(out, julia, cfg, cfg.parent/block["study"]["worker"], "fixture") as client:
                for arm in (7, 0):
                    self.assertEqual(client(open=arm)["arm"], arm)
                    entry = live.play(client, out, Demo(), dict(settings=block, steps=20, interval=5),
                                      arm, "sample", 0)
                    self.assertEqual(entry["counts"]["steps"], 20)
                    self.assertEqual(entry["counts"]["updated"] > 0, arm == 7)
                    self.assertEqual(client(kind="close")["status"], "released")

    def test_replay(self):
        work = os.environ.get("TDDE_DIRECTED_SAMPLES") or os.environ.get("TDDE_DIRECTED_WORK")
        if not work:
            self.skipTest("Run the native paired replay")
        cfg = live.CONFIG
        block, _, _ = live.declaration(cfg)
        d = Path(work)
        identity = dict(settings=block, steps=20, interval=5, commit="fixture")
        sessions = {}
        for arm in (7, 0):
            rows = list(study.trace(d/f"sample-{arm}.jsonl.gz", identity, arm, 0))
            sessions["sample",arm] = rows
            self.assertEqual(len(rows),20)
            by_action = study.per_command(rows)
            self.assertGreater(by_action[6]["sent"],0)
            self.assertGreater(by_action[7]["sent"],0)
            self.assertEqual(by_action[7]["measurable"],0)
        c = study.group_contrast(sessions,7,0)["counts"]
        self.assertEqual(c["same_reply"],1)
        self.assertEqual(c["new_dispatch"],1)
        self.assertEqual(c["rest_on"],19)
        with gzip.open(d/"sample-7.jsonl.gz","rb") as stream:
            raw = stream.readlines()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"broken.gz"
            def tamper(kind, predicate, change):
                records = [json.loads(line) for line in raw]
                x = next(row["value"] for row in records if row["kind"] == kind and predicate(row["value"]))
                change(x)
                with gzip.open(path,"wb") as f:
                    for z in records:
                        f.write(live.canonical(z)+b"\n")
                with self.assertRaises(ValueError):
                    list(study.trace(path, identity, 7, 0))
            tamper("dispatch",lambda x:x["offer"].get("domains"),
                   lambda x:x["offer"]["domains"][0]["arrows"]["cells"][4].append(0))
            tamper("dispatch",lambda x:x["offer"].get("cases"),
                   lambda x:x["offer"]["cases"][0].update(status="none"))
            tamper("settlement",lambda x:"gradient" in x["payment"]["result"]["score"],
                   lambda x:x["payment"]["result"]["score"]["gradient"].update(support=42))
            tamper("settlement",lambda x:x["payment"]["result"]["traces"],
                   lambda x:x["payment"]["result"]["traces"][0].update(graph="other"))
            tamper("settlement",lambda x:x["payment"]["result"]["retry"],
                   lambda x:x["payment"]["result"]["retry"][0].update(status="outside_image_tampered"))
            tamper("settlement",lambda x:x["payment"]["result"]["retry"],
                   lambda x:x["payment"]["result"]["retry"].pop())
            tamper("settlement",lambda x:any(r["trial"] for r in x["payment"]["result"]["traces"]),
                   lambda x:next(r for r in x["payment"]["result"]["traces"] if r["trial"]).update(trial="fake"))
            tamper("settlement",lambda x:x["payment"]["result"]["traces"],
                   lambda x:x["payment"]["result"]["traces"][0].update(evidence=[]))
            tamper("dispatch",lambda x:any(r["mode"]=="revision" for r in x["offer"].get("definitions",[])),
                   lambda x:next(r for r in x["offer"]["definitions"] if r["mode"]=="revision").update(command=[7,-1,-1]))
            tamper("receipt",lambda x:x["action_input"]["id"]==6,
                   lambda x:x["action_input"]["data"].update(x=70))


    def test_separate_events_predictions_and_program_hits(self):
        rows = [dict(measured=m, prediction=p, use=[], outcome="abstained", trials=[],
                     decision="no_effect", fresh=True, target=None)
                for m in (True,False,None) for p in (True,False,None)]
        rows[0]["use"] = [dict(hit=True)]*3
        rows[1]["use"] = [dict(hit=True),dict(hit=False)]
        rows[3]["use"] = [dict(hit=False)]
        n = study.measures(rows)
        for effect in ("present","absent"):
            for forecast in ("yes","no","abstained"):
                self.assertEqual(n[f"outcomes/{effect}_{forecast}"],1)
        self.assertEqual(n["measurable"],6)
        self.assertEqual(n["independent_retry"],6)
        self.assertEqual(n["retry_matched"],4)
        self.assertEqual(n["outcomes/retried_events"],3)
        for item in ("hit","miss","mixed"):
            self.assertEqual(n["outcomes/retried_"+item],1)

    def test_distinguish_a_paid_vote_from_a_condition_test(self):
        path = dict(necessary=[["a"]], sufficient=[["b"]])
        row = dict(command=[6,2,3], binding="port", effect="change", condition=0,
                   paths=path, needs="n", ensures="s", expects=True, excludes=False)
        other = dict(row,command=[6,2,4])
        issued = dict(conditions=dict(records=[row,other],skipped=2))
        facts = [dict(side=k, scope=k[0], condition="proven", outcome="supported", binding="port",
                      effect="change", paths=path[k], eligible=True, voted=v, independent=v, independent_test=True)
                 for k,v in [("necessary",False),("sufficient",True)]]
        paid = dict(facts=facts, selected=row["command"], event="e", group="g", fresh=True, unissued=1)
        used = set()
        counts = study.directional_tests(issued, paid, used, require_flag=True)
        self.assertEqual(counts["necessary/unvoted_supported"],1)
        self.assertEqual(counts["sufficient/voted_supported"],1)
        self.assertEqual(counts["necessary/outside"],2)
        self.assertEqual(counts["sufficient/unissued"],1)
        with self.assertRaises(ValueError):
            study.directional_tests(issued, paid, used)
        copies = [dict(f,independent=False,independent_test=False) for f in facts]
        repeated = study.directional_tests(issued,dict(paid,facts=copies),used)
        self.assertEqual(repeated["necessary/duplicate"],1)
        first = dict(facts[0])
        del first["independent_test"]
        legacy = dict(paid,facts=[first,facts[1]])
        self.assertEqual(study.directional_tests(issued,legacy,set())["necessary/independent_supported"],1)
        with self.assertRaises(ValueError):
            study.directional_tests(issued,legacy,set(),require_flag=True)
        for change in (dict(scope="s"),dict(paths=[["changed"]]),dict(independent=True),dict(independent_test=False)):
            tampered = dict(paid, facts=[dict(facts[0],**change),facts[1]])
            with self.assertRaises(ValueError):
                study.directional_tests(issued,tampered,set())

    def test_recover_first_target_and_local_loss(self):
        prior = [[0]*64 for _ in range(64)]
        mid = [r.copy() for r in prior]
        mid[0][0] = mid[0][1] = 2
        last = [r.copy() for r in mid]
        last[0][3] = 3
        # A change that disappears within a command is not a net write.
        row = ("a","x",prior,[mid,prior],(1,-1,-1))
        self.assertIsNone(revisions.first_demand([row],"s"))
        h = [row,("b","y",prior,[last],(2,-1,-1))]
        t = revisions.first_demand(h, "s")
        self.assertEqual((t["site"],t["token"]),(1,2))
        self.assertNotEqual(t["scope"],revisions.first_demand(h,"different")["scope"])
        self.assertEqual(revisions.effect_at(h,t),[False,True])
        nodes = [("joint",[],[1,2],3,False),("port",["joint"],[0,None],0,True),
                 ("condition",["port"],[1,1],1,False)]
        losses,missing = revisions.boundaries(nodes,[0,1])
        self.assertTrue(missing)
        self.assertEqual(losses,[dict(i=1,parent="joint",child="port",previous=1,now=3)])

    def test_same_order_cut_preserves_losses_and_gains(self):
        rows = [dict(excludes=False,expects=True),dict(excludes=True,expects=False)]
        self.assertIsNone(revisions.consensus(rows))
        self.assertTrue(revisions.consensus(rows[:1]))
        self.assertIsNone(revisions.consensus([]))
        self.assertEqual(revisions.result(False,None),"incomparable")
        self.assertEqual(revisions.result(False,False),"correct")
        self.assertEqual(revisions.result(None,False),"unanswered")
        self.assertEqual(revisions.result(False,True),"wrong")
        base = dict(trials=[],use=[],outcome="abstained",decision="refused",fresh=True,
                    prediction=None,measured=False,target=None)
        proof = dict(graphs=2,available=4,voters=["one","two"],pair=["correct","unanswered"])
        n = study.measures([dict(base,revision_receipt=proof),dict(base,revision_receipt=proof,fresh=False)])
        self.assertEqual(n["projection_votes"],4)
        self.assertEqual(n["projection/correct_to_unanswered"],2)
        self.assertEqual(n["new_projection/correct_to_unanswered"],1)

    def test_registered_menu(self):
        block, public, slots = live.declaration(live.CONFIG)
        self.assertEqual(len(slots),25)
        self.assertEqual(public["stages"]["public50"],50)
        self.assertEqual(len(study.order_pairs(block["study"]["arms"])),13)
        self.assertEqual(len({tuple(study.flags(k).values()) for k in range(8)}),8)
        self.assertEqual(study.evaluate(dict(necessary=True, terms=[
            dict(aliases=[[2,1,3]],required=True), dict(aliases=[[0,0,1]],required=True)]),
            [],0,[],[1,-1,-1]),True)
        with self.assertRaises(ValueError):
            study.literal([0,-3,1], [],0,[],[1,-1,-1])
