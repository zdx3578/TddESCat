"""固定长历史的盲输入、断档及输出先后。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from unittest import TestCase

from tests.bench.v22_observed_long import receipts, sequence, windows


def reply(value):
    return dict(state="NOT_FINISHED",full_reset=False,available_actions=[6,7],
                action_input={"id":6,"data":{"x":4,"y":3}},levels_completed=0,frame=[[[value]*64]*64])


def groups():
    x = []
    for i in range(4):
        a = dict(action=[6,4,3],route="private",forecast="ignore")
        for k,(kind,value) in enumerate((("dispatch" if i else "reset",a),
                                         ("receipt",reply(i)),("settlement",{"continuous":True}))):
            x.append(dict(number=i,kind=kind,value=value,time_ns=i*4+k))
    return x


class History(TestCase):
    def test_only_charged_input_then_separate_answer(self):
        rows=groups()
        a=list(sequence(rows))
        b=deepcopy(rows)
        b[4]["value"]["frame"] = reply(8)["frame"]
        b[3]["value"]["forecast"]="altered"
        c=list(sequence(b))
        self.assertEqual(a[0][0],c[0][0])
        self.assertNotEqual(a[0][1],c[0][1])
        self.assertEqual(set(a[0][0]),{"i","command","menu","prior","reset"})
        self.assertEqual(a[0][0]["command"],[6,4,3])
        self.assertTrue(a[0][0]["reset"])
        self.assertFalse(a[1][0]["reset"])

    def test_reset_and_action_seven_cut_the_scope(self):
        rows=groups()
        rows[6]["value"]["action"]=[7,-1,-1]
        rows[7]["value"]["action_input"]=dict(id=7,data={})
        rows[8]["value"]["continuous"]=False
        a=list(sequence(rows))
        self.assertEqual(len(a),2)
        self.assertTrue(a[-1][0]["reset"])
        self.assertEqual(a[-1][0]["prior"],"02"*4096)
        self.assertEqual(a[-1][2],3)

    def test_invalid_paper_trail(self):
        for i,k,value in ((3,"number",7),(4,"kind","window"),(5,"time_ns",3)):
            rows=groups()
            rows[i][k]=value
            with self.assertRaises(ValueError):
                list(receipts(rows))
        with self.assertRaises(ValueError):
            list(receipts(groups()[:-1]))
        for i,key,value in ((4,"action_input",{"id":6,"data":{"x":3,"y":4}}),
                            (1,"available_actions",[7]),(5,"continuous",False),
                            (4,"frame",[[[0]]])):
            rows=groups()
            rows[i]["value"][key]=value
            with self.assertRaises(ValueError):
                list(sequence(rows))

    def test_report_windows_follow_real_charges_through_missing_blocks(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            events = (6,9,14,300)
            cuts = {str(i):"action7" for i in range(1,301) if i not in events}
            (p/"boundaries.json").write_text(json.dumps(dict(g=dict(excluded=cuts))))
            with (p/"index.jsonl").open("x") as index, (p/"full.checked.jsonl").open("x") as data:
                for i,step in enumerate(events,1):
                    print(json.dumps(dict(i=i,archive="g.jsonl.gz",number=step)),file=index)
                    print(json.dumps(dict(i=i,status="boundary",counts=dict(observed=1))),file=data)
            with self.assertRaises(ValueError):
                windows(p,"full",dict(observed=5))
            windows(p,"full",dict(observed=4))
            periods = json.loads((p/"full.windows.json").read_bytes())["g"]["windows"]
            self.assertEqual(len(periods),60)
            self.assertEqual([r["covered"] for r in periods[:3]],[0,2,1])
            self.assertIsNone(periods[0]["growth"])
            self.assertEqual(periods[-1]["last"],300)
            self.assertEqual(periods[-1]["search"],dict(observed=1))

    def test_window_is_not_an_observation(self):
        rows=groups()
        rows.insert(6,dict(kind="window",number=1,time_ns=7,value={"private":1}))
        self.assertEqual(list(sequence(rows)),list(sequence(groups())))
