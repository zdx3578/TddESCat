"""Score the second, independently trained predictor on the same events as the first.
No labels from the reference program enter the predictions.
"""
import argparse
import json
from collections import Counter,defaultdict
from pathlib import Path
import verify_public_relations as reference
import v21_pairwise_effects as learner


def flat(frame):
    return bytes(value for line in frame for value in line)


def classify(scope, additions, removals, conflicts):
    expected=additions | removals
    if conflicts:
        return "conflict"
    if not expected:
        return "silent"
    if expected == scope:
        return "exact_change"
    if expected < scope:
        return "partial_only"
    return "wrong"


def bridge(public, refusals):
    entries=reference.read_json(public / "artifact-index.json")["files"]
    index={item["path"]:item for item in entries}
    paths=sorted(key[7:] for key in index if key.startswith("public/events/"))
    previous=last=None
    science,discovery=Counter(),Counter()
    engine=learner.Learner(discovery)
    by_kind=defaultdict(Counter)
    totals, pixels, selected=Counter(), Counter(), []
    for path in paths:
        record,_=reference.checked(public,path,index)
        action,number=record["action"]["id"],record["sequence"]
        if previous is not None and 1<=action<=5:
            initial=previous["frame"][-1]
            before=flat(initial)
            event=learner.Input(number,before,len(initial[0]),len(initial),(action,None,None),last)
            engine.forecast(event)
            additions,removals=defaultdict(set),defaultdict(set)
            for address,value in event.guess.items():
                if before[address]!=value:
                    removals[before[address]].add(address)
                    additions[value].add(address)
            conflicts=set()
            for program,guard,origin,writes in event.offered:
                for address,value in writes:
                    if address in event.conflict:
                        conflicts.update((before[address],value))
        observed,_=reference.checked(public,"blobs/"+record["response_blob"],index)
        if reference.boundary(previous,observed,action):
            engine=learner.Learner(discovery)
            last=None
        else:
            after=flat(observed["frame"][-1])
            actual=defaultdict(set)
            for address,(old,value) in enumerate(zip(before,after,strict=True)):
                if old!=value:
                    actual[old].add(address)
                    actual[value].add(address)
            for ink in sorted(set(before)):
                if (number,ink) not in refusals:
                    continue
                kind=refusals[number,ink]
                scope=actual[ink]
                reference.require((kind=="hold")== (not scope),"scope mismatch")
                status=classify(scope,additions[ink],removals[ink],ink in conflicts)
                totals[status]+=1
                by_kind[kind][status]+=1
                issued=additions[ink]|removals[ink]
                pixels.update(dict(actual=len(scope),issued=len(issued),correct=len(issued&scope)))
                if status=="exact_change":
                    selected.append([number,ink,kind,len(scope)])
            engine.settle(event,after)
            learner.measure(science,event.guess,event.conflict,event)
            last=action
            del event.concrete,event.guess,event.conflict,event.offered,event.proofs,event.baseline
        previous=observed
    reference.require(sum(totals.values())==len(refusals),"missing scope")
    return dict(refusals=totals,by_kind=by_kind,membership_edits=pixels,
                exact_examples=selected,whole_frame=science)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("public",type=Path)
    parser.add_argument("audit",type=Path)
    parser.add_argument("output",type=Path)
    options=parser.parse_args()
    criteria={}
    for path in sorted(options.audit.glob("segment-*.jsonl")):
        for line in path.read_text().splitlines():
            item=json.loads(line)
            criteria[item["sequence"],item["value"]]=item["observed"]
    report=bridge(options.public,criteria)
    options.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(report["refusals"],report["whole_frame"])
