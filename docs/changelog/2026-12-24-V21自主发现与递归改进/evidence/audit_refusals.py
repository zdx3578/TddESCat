"""Prefix audit for an archived public record. Reuses the unchanged reference reader."""
import argparse
import json
from collections import defaultdict,Counter
from itertools import combinations
from pathlib import Path

import verify_public_relations as original


def select_answer(programs, frame, points):
    if not programs:
        return None
    outputs = {original.apply(program, points) for program in programs}
    if len(outputs) != 1:
        return None
    result, = outputs
    if (len(set(result)) != len(points) or original.row_order(result) != result
            or any(original.sample(frame, point) < 0 for point in result)):
        return None
    return result


def local_readers(history, frame, points):
    # All known groups that match THIS input. Empty rows are never removed.
    reads = original.attributes(frame, points, history.reader)
    active = [groups[reads[key]] for key, groups in history.blocks.items()
              if reads[key] in groups and groups[reads[key]]]
    single = select_answer(set().union(*active), frame, points)
    if active:
        return single, single, 1, "agreed" if single else "ambiguous"
    # Only explore additional columns after no one-column candidate survives.
    options = tuple(reads)
    historical = [(original.attributes(old, members, history.reader), compatible)
                  for old,members,compatible in history.rows]
    for count in range(2,len(options)+1):
        votes = set()
        for keys in combinations(options,count):
            hits = [compatible for values,compatible in historical
                    if all(values[key]==reads[key] for key in keys)]
            if hits:
                votes.update(set.intersection(*(set(group) for group in hits)))
        if votes:
            joint = select_answer(votes,frame,points)
            return None,joint,count,"agreed" if joint else "ambiguous"
    return None,None,0,"uncovered"


def ignoring_order(before,after):
    # For each signed coordinate choice, matching extrema force the only possible offset.
    # The remaining test compares the entire set, without any row-order correspondence.
    options=[]
    for target in (0,1):
        output=[point[target] for point in after]
        minimum=min(output)
        span=max(output)-minimum
        column=[]
        for source,sign in ((0,0),(0,1),(1,1),(0,-1),(1,-1)):
            values=[sign*point[source] for point in before]
            low=min(values)
            if max(values)-low==span:
                column.append((source,sign,minimum-low))
        options.append(column)
        if not column:
            return False
    target_set=set(after)
    return any(set(original.apply((horizontal,vertical),before))==target_set
               for horizontal in options[0] for vertical in options[1])


def classification(before, after, compatible):
    if before == after:
        return "hold"
    if not after:
        return "disappeared"
    if len(before)!=len(after):
        return "larger" if len(after)>len(before) else "smaller"
    return "expressible_change" if compatible else "unexpressible_equal_size"


def audit(public):
    reference = original.audit(public)
    entries = original.read_json(public / "artifact-index.json")["files"]
    index = {item["path"]: item for item in entries}
    paths = sorted(key[7:] for key in index if key.startswith("public/events/"))
    histories = defaultdict(original.History)
    reasons = defaultdict(dict)
    first_failure, count = {},Counter()
    statistics = defaultdict(Counter)
    cross = defaultdict(Counter)
    episodes = defaultdict(Counter)
    affected_events,rows = set(),[]
    previous = None
    segment = 0
    for relative in paths:
        event,_ = original.checked(public,relative,index)
        action,number = event["action"]["id"],event["sequence"]
        proposals = {}
        if previous is not None and 1<=action<=5:
            frame = previous["frame"][-1]
            for ink,points in original.partition(frame).items():
                key = (segment,action,ink)
                history = histories[key]
                status,forecast,features = history.frozen(frame,points)
                if status=="no_single_repair":
                    single,conjunction,depth,state = local_readers(history,frame,points)
                    reasons_now = tuple(sorted(reasons[key]))
                    cause = "+".join(reasons_now) if reasons_now else "intersection_only"
                    proposals[ink]=(points,status,(single,conjunction,depth,state,cause,dict(reasons[key])))
                else:
                    proposals[ink]=(points,status,None)
        observed,_ = original.checked(public,"blobs/"+event["response_blob"],index)
        if original.boundary(previous,observed,action):
            histories.clear()
            segment += 1
        else:
            actual = original.partition(observed["frame"][-1])
            for ink,(points,status,plan) in proposals.items():
                key = (segment,action,ink)
                target = actual.get(ink,())
                compatible = original.generate(points,target)
                kind = classification(points,target,compatible)
                count[status]+=1
                statistics["all_opportunities"][kind]+=1
                if plan is not None:
                    single,joint,depth,state,cause,old_failures = plan
                    retained=len(set(points).intersection(target))
                    if kind=="unexpressible_equal_size":
                        free=ignoring_order(points,target)
                        statistics["order_free"]["solved" if free else "unresolved"]+=1
                    else:
                        free=None
                    if points!=target:
                        statistics["retention"]["before"]+=len(points)
                        statistics["retention"]["shared"]+=retained
                        statistics["retention"]["at_least_nine_tenths"]+=int(10*retained>=9*len(points))
                    affected_events.add(number)
                    origin = first_failure.setdefault(key,number)
                    statistics["recurrence"]["first" if origin==number else "repeat"]+=1
                    statistics["cause"][cause]+=1
                    statistics["actual"][kind]+=1
                    statistics["command"][str(action)]+=1
                    statistics["ink"][str(ink)]+=1
                    statistics["local_state"][state]+=1
                    statistics["first_by_cause" if origin==number else "repeat_by_cause"][cause]+=1
                    cross[cause][kind]+=1
                    episodes[key]["refusals"]+=1
                    episodes[key][kind]+=1
                    results = {}
                    for name,output in (("single_group",single),("local_conjunction",joint),
                                        ("prior_hold",points)):
                        outcome = ("abstain" if output is None else
                                   ("hold" if output==points else "change")+
                                   ("_hit" if output==target else "_miss"))
                        statistics[name][outcome]+=1
                        results[name]=outcome
                    rows.append(dict(sequence=number,segment=segment,command=action,value=ink,
                                     prior_defect=old_failures,cause=cause,first_refusal=origin,
                                     before=len(points),after=len(target),observed=kind,
                                     retained=retained,order_free=free,
                                     local_width=depth,local_state=state,decisions=results))
                if not compatible:
                    defect="count" if len(points)!=len(target) else "expression"
                    reasons[key].setdefault(defect,number)
                histories[key].learn(frame,points,target)
        previous=observed
    original.require(count==reference["codes"],"original decisions changed")
    return dict(reference=count,opportunities=sum(count.values()),affected_events=len(affected_events),
                affected_groups=len(first_failure),statistics=statistics,cross=cross,
                groups=[dict(segment=key[0],command=key[1],value=key[2],first=first_failure[key],
                             **counts) for key,counts in sorted(episodes.items())],rows=rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("public",type=Path)
    parser.add_argument("destination",type=Path)
    options=parser.parse_args()
    report=audit(options.public)
    options.destination.mkdir(parents=True,exist_ok=True)
    rows=report.pop("rows")
    for segment in sorted({row["segment"] for row in rows}):
        selected=[row for row in rows if row["segment"]==segment]
        (options.destination/f"segment-{segment:02}.jsonl").write_text("".join(
            json.dumps(row,sort_keys=True,separators=(",",":"))+"\n" for row in selected))
    (options.destination/"summary.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps({key:value for key,value in report.items() if key!="groups"},indent=2))
