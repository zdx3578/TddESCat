"""One-way public protocol. A receipt is read only after a flushed prediction acknowledgement."""
from pathlib import Path
import argparse,gzip,hashlib,json,subprocess,sys
from collections import Counter

def events(path,validator):
    number=0
    previous=None
    menu=[]
    expected="reset"
    command=None
    allow_diagnostic=False
    with gzip.open(path,"rb") as stream:
        for line in stream:
            item=json.loads(line)
            kind,index,value=item["kind"],item["number"],item["value"]
            if kind=="window":
                validator.require(allow_diagnostic and index==number,"window")
                allow_diagnostic=False
                continue
            allow_diagnostic=False
            validator.require(kind==expected and index==number+int(kind=="dispatch"),"order")
            if kind in ("reset","dispatch"):
                number=index
                if kind=="reset":
                    validator.require(value["initial"]==(previous is None),"anchor")
                    command=(0,-1,-1)
                else:
                    command=tuple(validator.command_from_dispatch(value,menu))
                expected="receipt"
                yield ("issue",number,*command)
            elif kind=="receipt":
                previous,menu,aligned,pixels=validator.observation(value,command,previous)
                state,level,height,width=previous
                expected="settlement"
                yield ("receipt",number,aligned,height,width,level,pixels,*menu)
            else:
                validator.require(kind=="settlement","settlement")
                expected={"GAME_OVER":"reset","WIN":"end","NOT_FINISHED":"dispatch"}[state]
                allow_diagnostic=command[0]!=0
    validator.require(previous is not None and expected not in ("receipt","settlement"),"incomplete")

def load_validator(experiment):
    sys.path.insert(0,str(Path(experiment).resolve()/"tests"/"bench"))
    import v21_cap_stream
    return v21_cap_stream

def main():
    parser=argparse.ArgumentParser()
    for field in ("formal","experiment","history","output","julia","gap","gap_root"):
        parser.add_argument(field)
    args=parser.parse_args()
    validator=load_validator(args.experiment)
    output=Path(args.output)
    output.mkdir(parents=True,exist_ok=False)
    source=Path(args.formal)/"julia/TddESCat/src"
    experiment=Path(args.experiment)
    paths=sorted(Path(args.history).glob("*.jsonl.gz"))
    if not paths:
        raise ValueError("no receipts")
    inputs=[source/(name+".jl") for name in ("AdjacentEffects","FrameFibers","EffectTransfer","DistinctionCover",
              "ActionFrameDiff","ContextEffects","CommonActions","MemberRelations","CommonMatching")]
    inputs+=[experiment/"scripts/v21_native_solver.jl",experiment/"tests/bench/v21_cap_fibers.g",
             experiment/"tests/bench/v21_cap_stream.py",Path(__file__),Path(__file__).with_name("freeze.jl")]
    manifest={"code":{path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in inputs}}
    launch=[args.julia,"--startup-file=no","-O1",str(Path(__file__).with_name("freeze.jl")),
            args.formal,args.experiment,args.gap,args.gap_root,str(output)]
    counts=Counter()
    with subprocess.Popen(launch,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as worker:
        try:
            for path in paths:
                print("begin",path.name.split(".")[0],file=worker.stdin)
                for row in events(path,validator):
                    print(*row,file=worker.stdin,flush=True)
                    if row[0]=="issue":
                        if worker.stdout.readline().strip()!=f"ready {row[1]}":
                            raise ValueError("no freeze acknowledgement")
                        counts["dispatch" if row[2] else "reset"]+=1
                    else:
                        counts["continuous"]+=row[2]
            worker.stdin.close()
            if worker.wait():
                raise RuntimeError("learner failed")
        except BaseException:
            worker.kill()
            raise
    manifest["captures"]={path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}
    manifest["counts"]=counts
    manifest["frozen"]=hashlib.sha256((output/"frozen.tsv").read_bytes()).hexdigest()
    (output/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print(counts)
if __name__=="__main__":
    main()
