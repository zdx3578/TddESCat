"""预测实验之外，事后逐对对齐档案里的端点变换、保护条件、支持数。"""
import argparse
import gzip
import json
from pathlib import Path
import sys

from command_projection import changes, signatures

def records(path):
    with gzip.open(path) as stream:
        for line in stream:
            row = json.loads(line)
            if row['kind']=='settlement':
                yield row

def verify(paths, events, Issue):
    fields = ("same","column","row","before","after")
    pairs, checked, receipts = 0,0,0
    for path in paths:
        prior = previous = None
        logged = records(path)
        for item in events(path):
            if isinstance(item, Issue):
                continue
            settlement = next(logged)
            assert item.step == settlement["number"]
            receipts += 1
            if not item.aligned:
                previous = None
            else:
                truth = changes(prior.image, item.image, item.width)
                if previous is not None:
                    detail = settlement["value"]["detail"]
                    assert detail["pairs"] == 1
                    summaries = {((fields.index(row["field"])-1,row["parameter"]),tuple(row["guard"])):row["support"]
                                 for row in detail["summaries"] if row["phase"]==0 and row["field"]!="residual"}
                    actual = signatures(previous, truth)
                    assert summaries == actual, (path.name,item.step,summaries,actual)
                    pairs += 1
                    checked += len(actual)
                previous = truth
            prior = item
        assert next(logged,None) is None
    return dict(pairs=pairs,signatures=checked,receipts_including_resets=receipts)

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("implementation",type=Path)
    args = parser.parse_args()
    sys.path.insert(0,str(args.implementation.resolve()))
    from tests.bench.v21_unseen_protocol import events, Issue, development
    results = {}
    for batch in ("first","second","third"):
        paths = sorted(development(args.implementation,batch).glob("*.jsonl.gz"))
        assert len(paths) == 25
        results[batch] = verify(paths,events,Issue)
    print(json.dumps(results,indent=2,sort_keys=True))

