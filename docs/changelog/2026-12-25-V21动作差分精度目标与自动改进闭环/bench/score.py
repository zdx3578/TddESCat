"""Independent endpoint grader for the frozen public trace. Requires Python 3.11+."""
import argparse,csv,gzip,hashlib,json,sys,tomllib
from pathlib import Path
from collections import Counter,defaultdict
from capture import events,load_validator
METHODS=("adjacent","formal","transfer","context","combined")
def check(available,reason):
    if not available:
        raise ValueError(str(reason))

def edits(encoded,prior,width,height):
    if encoded in ("hold","unknown"):
        return set()
    writes=set()
    sites=set()
    for token in encoded.split():
        column,row,old,new=map(int,token.split(","))
        check(0<=column<width and 0<=row<height and 0<=new<=255,"prediction outside domain")
        site=row*width+column
        check(site not in sites and old==prior[site] and old!=new,"invalid prediction")
        sites.add(site)
        writes.add((site,new))
    check(bool(writes),"empty field")
    return writes

def measure(encoded,prediction,actual):
    good=prediction&actual
    wrong=prediction-actual
    missed=actual-prediction
    wrong_value={site for site,_ in missed}&{site for site,_ in wrong}
    if not actual:
        status="empty_false_write" if prediction else "empty_unknown" if encoded=="unknown" else "empty_certified"
    elif not prediction:
        status="silent" if encoded=="unknown" else "false_hold"
    elif not missed and not wrong:
        status="exact"
    elif not missed:
        status="excess_only"
    elif not wrong:
        status="missing_only"
    elif wrong_value:
        status="wrong_value_involved"
    else:
        status="missing_and_excess"
    return status,Counter(continuous=1,nonempty=int(bool(actual)),changed=len(actual),hits=len(good),
              written=len(prediction),missed=len(missed),wrong=len(wrong),wrong_value=len(wrong_value),
              exact=int(status=="exact"),certified_empty=int(status=="empty_certified"),
              empty_false_write=int(status=="empty_false_write"),unknown=int(encoded=="unknown"),
              empty_unknown=int(status=="empty_unknown"),silent_nonempty=int(status=="silent"),
              edit_distance=len(wrong)+len(missed)-len(wrong_value))

def ratio(num,den):
    return None if not den else round(100*num/den,5)
def results(counts):
    return dict(counts,recall=ratio(counts["hits"],counts["changed"]),
          precision=ratio(counts["hits"],counts["written"]),exact_rate=ratio(counts["exact"],counts["nonempty"]))

def gate(counts,thresholds):
    report={}
    for percent in thresholds:
        min_hit=(counts["changed"]*percent+99)//100
        min_exact=(counts["nonempty"]*percent+99)//100
        sufficient=all(counts[key]>0 for key in ("nonempty","changed","written"))
        report[percent]=dict(min_hits=min_hit,min_exact=min_exact,
             need_hits=max(0,min_hit-counts["hits"]),need_exact=max(0,min_exact-counts["exact"]),
             wrong_limit_at_min_hits=(100-percent)*min_hit//percent,
             wrong_limit_at_real_hits=(100-percent)*counts["hits"]//percent,
             pass_prediction=bool(sufficient and counts["hits"]>=min_hit and counts["exact"]>=min_exact
               and 100*counts["hits"]>=percent*counts["written"]))
    return report
def main():
    parser=argparse.ArgumentParser()
    for field in ("experiment","history","run"):
        parser.add_argument(field,type=Path)
    parser.add_argument("--goals",type=Path,default=Path(__file__).with_name("goals.toml"))
    parser.add_argument("--reference",type=Path,help="archived context.tsv.gz for regression")
    parser.add_argument("--candidate",type=Path,help="Another frozen run on the same observations")
    parser.add_argument("--method",choices=METHODS,default="combined")
    parser.add_argument("--baseline-method",choices=METHODS,default="context")
    parser.add_argument("--require-percent",type=int)
    args=parser.parse_args()
    goals=tomllib.loads(args.goals.read_text())["replay"]
    validator=load_validator(args.experiment)
    captures=sorted(args.history.glob("*.jsonl.gz"))
    check(len(captures)==goals["expected_captures"],"incomplete round")
    inventory={path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in captures}
    check(len({path.name.split(".")[0] for path in captures})==len(captures),"duplicate identity")
    def load_run(directory):
        manifest=json.loads((directory/"manifest.json").read_text())
        check(manifest["captures"]==inventory,"different captures")
        frozen=directory/"frozen.tsv"
        check(hashlib.sha256(frozen.read_bytes()).hexdigest()==manifest["frozen"],"frozen log changed")
        return csv.DictReader(frozen.open(),delimiter="\t"),manifest
    rows,metadata=load_run(args.run)
    other,othermeta=load_run(args.candidate) if args.candidate else (None,None)
    reference=None
    if args.reference:
        with gzip.open(args.reference,"rt") as records:
            reference={(item["capture"],int(item["step"])):item for item in csv.DictReader(records,delimiter="\t")}
    group=defaultdict(Counter)
    breakdown=defaultdict(Counter)
    action=defaultdict(Counter)
    costs=defaultdict(Counter)
    pairs=Counter()
    core=Counter()
    rebuilt=Counter()
    def retrieve(table,key,command):
        row=next(table)
        check((row["capture"],int(row["step"]))==key and
            tuple(int(row[column]) for column in ("action","column","row"))==command,"crossed event")
        return row
    dest=args.candidate or args.run
    with gzip.open(dest/"errors.tsv.gz","wt") as trace:
        output=csv.writer(trace,delimiter="\t",lineterminator="\n")
        output.writerow("capture step action changed before after hits missed wrong wrong_value edits family aggregate_common tested mixed recovered ambiguous recurrent".split())
        for path in captures:
            name=path.name.split(".")[0]
            prior=None
            total=0
            for item in events(path,validator):
                if item[0]=="issue":
                    command=item[2:]
                    key=(name,item[1])
                    if command[0]:
                        total+=1
                        core["dispatch"]+=1
                        baseline=retrieve(rows,key,command)
                        candidate=retrieve(other,key,command) if other else baseline
                    else:
                        core["reset"]+=1
                    continue
                _,step,continuous,height,width,level,pixels,*menu=item
                size=width*height
                payload=bytes.fromhex(pixels)
                last=payload[-size:]
                windows=len(payload)//size
                rebuilt["receipts"]+=1
                anchor=not command[0] or prior is None or prior_shape!=(height,width)
                rebuilt["anchors"]+=int(anchor)
                rebuilt["windows"]+=windows-int(anchor)
                rebuilt["endpoints"]+=int(not anchor)
                if continuous:
                    check(not anchor and key==(name,step),"invalid continuous receipt")
                    core["continuous"]+=1
                    truth={(site,now) for site,(old,now) in enumerate(zip(prior,last,strict=True)) if old!=now}
                    raw={method:candidate[method] for method in METHODS}
                    raw["baseline"]=baseline[args.baseline_method]
                    predicted={method:edits(encoded,prior,width,height) for method,encoded in raw.items()}
                    detailed={method:measure(raw[method],chosen,truth) for method,chosen in predicted.items()}
                    for method,(_,counts) in detailed.items():
                        group[method].update(counts)
                    if reference is not None:
                        expected=reference.pop(key)
                        check(tuple(int(expected[label]) for label in ("action","column","row"))==command,"archive command")
                        for name_of_arm,prefix in (("context",""),("transfer","original_")):
                            counts=detailed[name_of_arm][1]
                            check(len(truth)==int(expected["changed"]) and all(counts[label]==int(expected[prefix+label]) for label in ("hits","wrong"))
                                  and (not truth or counts["exact"]==int(expected[prefix+"exact"])),("archive",key,name_of_arm))
                    method=args.method
                    status,counts=detailed[method]
                    prior_status,prior_counts=detailed["baseline"]
                    action[command[0]].update(counts)
                    breakdown[status].update(counts)
                    if truth:
                        costs[counts["edit_distance"]]["steps"]+=1
                        costs[counts["edit_distance"]]["missed"]+=counts["missed"]
                        costs[counts["edit_distance"]]["wrong"]+=counts["wrong"]
                        pairs[("both" if counts["exact"] else "broken") if prior_counts["exact"]
                                    else ("fixed" if counts["exact"] else "neither")]+=1
                        union=set().union(*(predicted[arm] for arm in METHODS))
                        pairs["any_whole"]+=int(any(detailed[arm][1]["exact"] for arm in METHODS))
                        pairs["all_true_edits_available"]+=int(truth<=union)
                        pairs["unavailable_true_edits"]+=len(truth-union)
                        pairs["at_least_one_missing"]+=int(bool(truth-union))
                    pairs["new_hits"]+=len((predicted[method]-predicted["baseline"])&truth)
                    pairs["lost_hits"]+=len((predicted["baseline"]-predicted[method])&truth)
                    pairs["new_wrong"]+=len(predicted[method]-predicted["baseline"]-truth)
                    pairs["removed_wrong"]+=len(predicted["baseline"]-predicted[method]-truth)
                    output.writerow([name,step,command[0],len(truth),prior_status,status,counts["hits"],counts["missed"],
                      counts["wrong"],counts["wrong_value"],counts["edit_distance"],candidate["standalone"],
                      candidate["enriched"],*(candidate[field] for field in ("tested","mixed","recovered","ambiguous","recurrent"))])
                prior=last
                prior_shape=(height,width)
            check(total==goals["commands_per_capture"],("incomplete",name))
    check(next(rows,None) is None and (other is None or next(other,None) is None),"trailing commitments")
    check(not reference,"archive unmatched")
    for directory,manifest in [(args.run,metadata),(args.candidate,othermeta)]:
        if directory is None:
            continue
        check(dict(core)==manifest["counts"],"dispatch coverage")
        with (directory/"rebuild.tsv").open() as receipt:
            rebuilt_rows=list(csv.DictReader(receipt,delimiter="\t"))
        check(len(rebuilt_rows)==1 and {key:int(value) for key,value in rebuilt_rows[0].items()}==dict(rebuilt),"reconstruction")
    check(pairs["fixed"]-pairs["broken"]==group[method]["exact"]-group["baseline"]["exact"],"pair exact")
    check(pairs["new_hits"]-pairs["lost_hits"]==group[method]["hits"]-group["baseline"]["hits"],"pair hits")
    check(pairs["new_wrong"]-pairs["removed_wrong"]==group[method]["wrong"]-group["baseline"]["wrong"],"pair writes")
    decision=gate(group[method],goals["checkpoints_percent"])
    report=dict(coverage=core,reconstructed=rebuilt,methods={key:results(value) for key,value in group.items()},
        candidate=method,baseline=args.baseline_method,reference_checked=args.reference is not None,
        compared_frozen=[metadata["frozen"],(othermeta or metadata)["frozen"]],pairs=pairs,
        gates=decision,by_action={key:results(value) for key,value in action.items()},failures=breakdown,
        error_distance={str(distance):costs[distance] for distance in sorted(costs)})
    (dest/"review.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({key:[group[key][field] for field in ("hits","wrong","exact")] for key in group}))
    print(dict(pairs),dict(rebuilt))
    if args.require_percent is not None:
        if args.require_percent not in decision:
            raise ValueError("unregistered checkpoint")
        if not decision[args.require_percent]["pass_prediction"]:
            raise SystemExit(2)
if __name__=="__main__":
    main()
