"""Replay or re-grade all four research cohorts, then open evidence-backed repair questions."""
import argparse,csv,gzip,hashlib,json,shutil,subprocess,sys,tomllib
from collections import Counter,defaultdict
from pathlib import Path

HOME=Path(__file__).resolve().parent
BATCHES=("first","second","third","joint")
CONTEXT=Path("docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence")
HISTORY=Path("docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence")
def require(available,reason):
    if not available:
        raise ValueError(str(reason))
def read(path):
    return json.loads(path.read_text())
def run(name,*args):
    subprocess.run([sys.executable,"-B",str(HOME/name),*map(str,args)],check=True)
def prepare(archive,output):
    output.mkdir()
    for filename in ("manifest.json","rebuild.tsv","native.txt","conflicts.tsv"):
        shutil.copyfile(archive/filename,output/filename)
    with gzip.open(archive/"frozen.tsv.gz","rb") as source,(output/"frozen.tsv").open("wb") as target:
        shutil.copyfileobj(source,target)
    require(hashlib.sha256((output/"frozen.tsv").read_bytes()).hexdigest()==read(output/"manifest.json")["frozen"],"source mismatch")
def windows(output,goals):
    manifest=read(output/"manifest.json")
    slices={}
    for capture in manifest["captures"]:
        for start in range(1,goals["commands_per_capture"]+1,5):
            slices[capture.split(".")[0],start]=Counter()
    examples={}
    with gzip.open(output/"errors.tsv.gz","rt") as stream:
        for row in csv.DictReader(stream,delimiter="\t"):
            step=int(row["step"])
            region=slices[row["capture"],1+5*((step-1)//5)]
            region["continuous"]+=1
            region["nonempty"]+=int(int(row["changed"])>0)
            region["exact"]+=int(row["after"]=="exact")
            region["missed"]+=int(row["missed"])
            region["wrong"]+=int(row["wrong"])
            region["broken"]+=int(row["before"]=="exact" and row["after"]!="exact")
            region["fixed"]+=int(row["before"]!="exact" and row["after"]=="exact")
            if row["after"] not in ("exact","empty_certified"):
                label="broken" if row["before"]=="exact" else row["after"]
                examples.setdefault(label,row)
    fields=("continuous","nonempty","exact","missed","wrong","fixed","broken")
    with (output/"windows.tsv").open("w") as stream:
        writer=csv.writer(stream,delimiter="\t",lineterminator="\n")
        writer.writerow(("capture","start",*fields))
        for (name,start),counts in slices.items():
            writer.writerow((name,start,*(counts[key] for key in fields)))
    summary=read(output/"review.json")
    for key in fields:
        expected=summary["pairs"].get(key,0) if key in ("fixed","broken") else summary["methods"][summary["candidate"]][key]
        require(sum(counts[key] for counts in slices.values())==expected,key)
    return dict(segments=len(slices),without_nonempty=sum(counts["nonempty"]==0 for counts in slices.values()),
                first_failure=examples)
def summarize(output,percent,goals):
    report=read(output/"review.json")
    gaps=read(output/"gaps.json")
    counts=report["methods"][report["candidate"]]
    prior=report["methods"]["baseline"]
    targets=report["gates"][str(percent)]
    pair=report["pairs"]
    missing=pair["unavailable_true_edits"]
    required=dict(new_whole_beyond_selection=max(0,targets["min_exact"]-pair["any_whole"]),
        new_whole_beyond_recombination=max(0,targets["min_exact"]-pair["all_true_edits_available"]),
        new_correct_atoms=max(0,targets["min_hits"]-counts["changed"]+missing))
    limits=[]
    for label,key,den in (("recall","hits","changed"),("precision","hits","written"),("exact","exact","nonempty")):
        if not counts[den] or not prior[den] or counts[key]*prior[den]<prior[key]*counts[den]:
            limits.append(label)
    questions=[]
    for key in ("bound_site","family_site","bound_elsewhere","family_elsewhere","other_action","first_pair"):
        witnesses={name:values for name,values in gaps["first_examples"].items() if name.split(".")[0]==key}
        amount=gaps["totals"].get(key,0)
        if amount:
            questions.append(dict(history=key,missed_cells=amount,first_examples=witnesses))
    require(sum(item["missed_cells"] for item in questions)==missing,"incomplete correction queue")
    questions.sort(key=lambda item:-item["missed_cells"])
    return dict(targets=targets,hard_lower_bounds=required,regressed_or_undefined=limits,
                queues_by_missing_cells=questions,window_audit=windows(output,goals),
                threshold_and_no_pooled_regression=targets["pass_prediction"] and not limits)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("archive","trial"))
    for key in ("experiment","output","gap","gap_root"):
        parser.add_argument(key)
    parser.add_argument("--formal")
    parser.add_argument("--julia")
    parser.add_argument("--method",default="combined",choices=["adjacent","formal","transfer","context","combined"])
    parser.add_argument("--baseline-method",default="context",choices=["adjacent","formal","transfer","context","combined"])
    parser.add_argument("--percent",type=int,default=90)
    args=parser.parse_args()
    goals=tomllib.loads((HOME/"goals.toml").read_text())["replay"]
    require(args.percent in goals["checkpoints_percent"],"unregistered accuracy")
    if args.mode=="trial":
        require(args.formal and args.julia,"trial needs --formal and --julia")
    else:
        require((args.method,args.baseline_method)==("combined","context"),"archive verifies recorded methods")
    root=Path(args.output)
    experiment=Path(args.experiment)
    root.mkdir(parents=True,exist_ok=False)
    results={}
    for name in BATCHES:
        archive=HOME.parent/"evidence"/name
        prior=root/(name if args.mode=="archive" else name+"-baseline")
        prepare(archive,prior)
        history=experiment/(CONTEXT/"joint"/"live" if name=="joint" else HISTORY/name)
        extra=[]
        output=prior
        if args.mode=="trial":
            output=root/name
            run("capture.py",args.formal,experiment,history,output,args.julia,args.gap,args.gap_root)
            extra=["--candidate",output]
        elif name!="joint":
            extra=["--reference",experiment/CONTEXT/"context"/name/"context.tsv.gz"]
        run("score.py",experiment,history,prior,"--method",args.method,"--baseline-method",args.baseline_method,*extra)
        run("gaps.py",experiment,history,output,args.gap,args.gap_root)
        if args.mode=="archive":
            for filename in ("review.json","gaps.json"):
                require(read(output/filename)==read(archive/filename),("mismatch",name,filename))
            require(gzip.decompress((output/"errors.tsv.gz").read_bytes())==gzip.decompress((archive/"errors.tsv.gz").read_bytes()),"row mismatch")
        results[name]=summarize(output,args.percent,goals)
    accepted=all(row["threshold_and_no_pooled_regression"] for row in results.values())
    result=dict(mode=args.mode,method=args.method,baseline=args.baseline_method,percent=args.percent,
        fixed_history_pass=accepted,independent_generalization="untested",live_control="untested",
        generator_transfer="untested",batches=results)
    (root/"cycle.json").write_text(json.dumps(result,indent=2)+"\n")
    print("Four historical cohorts verified. Fixed-history gate:",accepted,flush=True)
    if not accepted:
        raise SystemExit(2)
if __name__=="__main__":
    main()
