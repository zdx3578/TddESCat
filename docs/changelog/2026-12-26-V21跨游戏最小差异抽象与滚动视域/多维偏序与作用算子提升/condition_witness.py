"""在一条事先指定的公开反例上，比较七个读数的所有包含极小充分划分。"""
import argparse
from itertools import combinations
import json
from pathlib import Path
import sys
from command_projection import changes

NAMES = ("successor_command","column","row","prior","changed","count","surroundings")

def distinguish(observations):
    positive = {row for _, row, valid in observations if valid}
    negative = {row for _, row, valid in observations if not valid}
    minimal = []
    sufficient = 0
    for size in range(len(NAMES)+1):
        for selection in combinations(range(len(NAMES)),size):
            def project(rows):
                return {tuple(row[column] for column in selection) for row in rows}
            if project(positive).isdisjoint(project(negative)):
                sufficient += 1
                if not any(set(known) < set(selection) for known in minimal):
                    minimal.append(selection)
    return dict(raw_positive=sum(valid for _,_,valid in observations),
                raw_negative=sum(not valid for _,_,valid in observations),
                distinct_positive=len(positive),distinct_negative=len(negative),
                sufficient=sufficient, steps=sorted(set(step for step,_,_ in observations)),
                minimal=[[NAMES[index] for index in subset] for subset in minimal])

def inspect(events,Issue):
    previous = prior = prior_command = None
    rows, output = [], {}
    for item in events:
        if isinstance(item,Issue):
            command = item.command
            queries = []
            if prior_command and prior_command[0]==1 and 1<=command[0]<=6 and previous is not None:
                width,height = prior.width,prior.height
                def screen(column,row):
                    if not (0<=column<width and 0<=row<height):
                        return 256
                    return prior.image[row*width+column]
                for column,row,old,new in sorted(previous):
                    if new!=1 or screen(column,row-4)!=old:
                        continue
                    around = tuple(screen(column+horizontal,row+vertical)
                                   for horizontal,vertical in [(-1,0),(1,0),(0,-1),(0,1)])
                    reading=(command[0],column,row,old,new,len(previous),around)
                    queries.append((reading,(column,row-4,old,new)))
            continue
        if not item.aligned:
            prior_command,previous = None,None
        else:
            previous=changes(prior.image,item.image,item.width)
            prior_command=command
            rows.extend((item.step,reading,target in previous) for reading,target in queries)
        prior=item
        if item.step in (18,48,49):
            output[str(item.step)]=distinguish(rows)
        if item.step == 49:
            output["distinguishing_pairs"] = [[earlier,earlier_reading,later,later_reading]
                for earlier,earlier_reading,accepted in rows for later,later_reading,refuted in rows
                if accepted and not refuted and earlier<later and later==49
                and earlier_reading[1:]==later_reading[1:] and earlier_reading[0]!=later_reading[0]]
            break
    return output

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("implementation",type=Path)
    args=parser.parse_args()
    sys.path.insert(0,str(args.implementation.resolve()))
    from tests.bench.v21_unseen_protocol import events,Issue,development
    path=development(args.implementation,"third") / "wa30-ee6fef47.jsonl.gz"
    print(json.dumps(inspect(events(path),Issue),indent=2,sort_keys=True))
