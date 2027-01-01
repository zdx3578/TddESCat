"""Unlabelled pre-registration fixture. Only a prior physical response can drive the next call."""
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
import os
import gzip
import json
from scripts import v22_directed_study as study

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
            tamper("receipt",lambda x:x["action_input"]["id"]==6,
                   lambda x:x["action_input"]["data"].update(x=70))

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
