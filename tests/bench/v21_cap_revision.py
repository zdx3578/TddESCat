"""Sequential public paired-test validation. Changes only later experiments' claims."""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import json
import subprocess

from v21_cap_pair_audit import check, digest, records


def minimal_fields(worker, positive, negative):
    request = ["1"]
    for rows in (positive,negative):
        request.append(str(len(rows)))
        request.extend(" ".join(map(str,row)) for row in sorted(rows))
    worker.stdin.write("\n".join(request)+"\n")
    worker.stdin.flush()
    header = worker.stdout.readline().split()
    check(header[:2]==["covers","1"],"native refinement did not finish")
    mask,count,conflicts = map(int,worker.stdout.readline().split())
    check(count==len(positive)*len(negative) and conflicts==len(positive & negative),"wrong conflict counts")
    check(0<=mask<128,"mask outside field domain")
    return mask


def project(key,mask):
    return tuple(value for index,value in enumerate(key) if mask & (1<<index))


def features(case, target, alternate_value):
    selected=case["chosen"]
    alternative=case["alternate"]
    field,=[index for index in range(1,len(selected)) if selected[index]!=alternative[index]]
    fixed,=[index for index in range(1,len(selected)) if index!=field]
    _,column,row,prior,desired=target
    # Keep alternative outcome and kind of intervention in the rule scope.
    scope=(selected[0],field,alternate_value)
    return scope,(selected[field],alternative[field],selected[fixed],column,row,prior,desired)


def public_prefix(path):
    # Pause before each issued action. No stored success or forecast labels.
    segment=0
    previous=None
    for entry in records(path):
        if entry["kind"]=="receipt":
            receipt=entry["value"]
            command=receipt["action_input"]["id"]
            current=(receipt["levels_completed"],len(receipt["frame"][-1]),len(receipt["frame"][-1][0]))
            if not (1<=command<=6 and not receipt["full_reset"] and receipt["state"]=="NOT_FINISHED"
                    and current==previous):
                segment+=1
            previous=current
        elif entry["kind"]=="dispatch":
            yield entry["number"],segment,previous[0]


def run(args):
    worker=subprocess.Popen([args.gap,"-l",args.gap_root,"-b","-q","-r","-A","--quitonbreak",
                             "--alwaystrace",Path(__file__).with_name("v21_cap_fibers.g")],
                            text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    version=worker.stdout.readline().strip()
    check(version.startswith("ready "),"native CAP not loaded")
    history=iter(records(args.trials/"pairs.jsonl.gz"))
    report=Counter()
    by_game=defaultdict(Counter)
    prior_game=None
    last=0
    try:
        with (args.output/"revisions.jsonl").open("x") as stream:
            for case in history:
                if case["kind"]=="duplicate":
                    continue
                check(case["kind"]=="commit","missing paired commitment")
                game,step=case["game"],case["step"]
                if prior_game!=game:
                    check(game not in by_game,"return to closed episode")
                    prior_game=game
                    last=0
                    banks=defaultdict(lambda:(set(),set()))
                    projections={}
                    # Do not let resets, undo or level boundaries share revisions.
                    prompts=public_prefix(args.capture/(game+".jsonl.gz"))
                    last_segment=None
                check(step>last,"non-causal ordering")
                number,segment,level=next(prompts)
                while number<step:
                    number,segment,level=next(prompts)
                check(number==step,"missing public prefix")
                if segment!=last_segment:
                    last_segment=segment
                    banks.clear()
                    projections.clear()
                last=step
                proposals=[]
                for index,(target,value) in enumerate(zip(case["targets"],case["other_values"],strict=True)):
                    scope,key=features(case,target,value)
                    positives,negatives=banks[scope]
                    explicit=key in negatives
                    inferred=False
                    mask=0
                    if scope in projections:
                        mask,negative_classes=projections[scope]
                        inferred=project(key,mask) in negative_classes
                    proposals.append((index,scope,key,explicit,inferred,mask,key in positives))
                # Commit before consuming either actual endpoint.
                print(json.dumps(dict(game=game,step=step,condition=case["condition"],
                      proposals=proposals),separators=(",",":")),file=stream,flush=True)
                chosen,other=next(history),next(history)
                check(chosen["side"]=="chosen" and other["side"]=="alternate","wrong side")
                if any(entry["header"]["full_reset"] or entry["header"]["state"]!="NOT_FINISHED"
                       or entry["header"]["levels_completed"]!=level for entry in (chosen,other)):
                    report["boundary"]+=1
                    continue
                changed=set()
                results=Counter(steps=1)
                for index,scope,key,explicit,inferred,mask,supported in proposals:
                    _,column,row,prior,desired=case["targets"][index]
                    left=chosen["frame"][-1][row][column]
                    right=other["frame"][-1][row][column]
                    correct=left==desired and right!=desired
                    results["all"]+=1
                    results["exclusive"]+=correct
                    results["unchanged_both"]+=left==right==prior
                    if explicit or inferred:
                        mode="exact" if explicit else "additional"
                        results[mode+"_lost" if correct else mode+"_prevented"]+=1
                    if explicit and not supported:
                        results["negative_only_lost" if correct else "negative_only_prevented"]+=1
                    population=banks[scope][0 if correct else 1]
                    if key not in population:
                        population.add(key)
                        changed.add(scope)
                for scope in sorted(changed):
                    positive,negative=banks[scope]
                    if positive and negative:
                        mask=minimal_fields(worker,positive,negative)
                        results["native_questions"]+=1
                        supported={project(key,mask) for key in positive}
                        rejected={project(key,mask) for key in negative}
                        # A projection with both polarities cannot veto unseen keys.
                        projections[scope]=(mask,rejected-supported)
                report.update(results)
                by_game[game].update(results)
        worker.stdin.close()
        check(worker.stdout.readline().strip()=="finished" and worker.wait()==0,"native exit")
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()
    source=json.loads((args.trials/"replication.json").read_bytes())["batches"]["live"]["counts"]
    for key,field in (("boundary","boundary"),("comparable","steps"),("cells","all"),("chosen_only","exclusive")):
        check(source[key]==report[field],"replication mismatch")
    output=dict(versions=version,source_sha256=digest(args.trials/"pairs.jsonl.gz"),
                totals=report,by_game=by_game)
    (args.output/"summary.json").write_text(json.dumps(output,indent=2)+"\n")
    print(report)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("capture","trials","gap","gap-root","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=parser.parse_args()
    args.output.mkdir(exist_ok=False)
    run(args)
