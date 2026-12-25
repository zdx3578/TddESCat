"""Separate effect targets from full endpoint targets. Read only completed cycle runs."""
import argparse
import json
import tomllib
from pathlib import Path
from cycle import BATCHES, read, require

def assess(counts, prior, goals, pairs):
    ratios = {"recall": ("hits","changed"), "precision": ("hits","written"), "exact": ("exact","nonempty")}
    require(set(goals)==set(ratios) and all(type(value) is int and 0<value<=100 for value in goals.values()), "target")
    require(all(counts[key]==prior[key] for key in ("changed","nonempty","continuous")), "denominator")
    failures = []
    for name,(numerator,denominator) in ratios.items():
        if min(counts[denominator],prior[denominator])<=0:
            failures.append(name+"_undefined")
            continue
        if counts[numerator]*100 < counts[denominator]*goals[name]:
            failures.append(name+"_below")
        if counts[numerator]*prior[denominator]<prior[numerator]*counts[denominator]:
            failures.append(name+"_regressed")
    min_hits = (counts["changed"]*goals["recall"]+99)//100
    min_exact = (counts["nonempty"]*goals["exact"]+99)//100
    wrong_limit = (100-goals["precision"])*min_hits//goals["precision"]
    return dict(failures=failures,passed=not failures,
                minimum_hits=min_hits,minimum_exact=min_exact,max_wrong_at_minimum_hits=wrong_limit,
                need_hits=max(0,min_hits-counts["hits"]), need_exact=max(0,min_exact-counts["exact"]),
                need_novel_correct_cells=max(0,min_hits-counts["changed"]+pairs["unavailable_true_edits"]),
                need_novel_whole_steps=max(0,min_exact-pairs["all_true_edits_available"]))

def fronts(review):
    costs=review["error_distance"]
    bins={}
    for label,lower,upper in (("one",1,1),("two_to_five",2,5),("above_five",6,None)):
        bins[label]={field:sum(value[field] for size,value in costs.items()
                   if int(size)>=lower and (upper is None or int(size)<=upper)) for field in ("steps","missed","wrong")}
    counts=review["methods"][review["candidate"]]
    require(sum(group["steps"] for group in bins.values())==counts["nonempty"]-counts["exact"],"steps")
    require(sum(group["missed"] for group in bins.values())==counts["missed"],"missed")
    require(sum(group["wrong"] for group in bins.values())+
            review["failures"].get("empty_false_write",{}).get("wrong",0)==counts["wrong"],"wrong")
    return bins

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    parser.add_argument("--target",choices=["entry","effect","robust","stretch"],default="effect")
    args=parser.parse_args()
    goals=tomllib.loads(Path(__file__).with_name("targets.toml").read_text())[args.target]
    source=read(args.directory/"cycle.json")
    require(set(source["batches"])==set(BATCHES),"incomplete review")
    output={}
    for name in BATCHES:
        review=read(args.directory/name/"review.json")
        require(review["candidate"]==source["method"] and review["baseline"]==source["baseline"],"method mismatch")
        require(review["gates"][str(source["percent"])]==source["batches"][name]["targets"],"crossed result")
        result=assess(review["methods"][source["method"]],review["methods"]["baseline"],goals,review["pairs"])
        output[name]=dict(**result,error_distance=fronts(review))
    accepted=all(record["passed"] for record in output.values())
    report=dict(target=args.target,thresholds=goals,fixed_history_pass=accepted,batches=output,
                live_control="untested",independent_generalization="untested",generator_transfer="untested")
    (args.directory/("readiness-"+args.target+".json")).write_text(json.dumps(report,indent=2)+"\n")
    print(args.target,accepted)
    if not accepted:
        raise SystemExit(2)

if __name__=="__main__":
    main()
