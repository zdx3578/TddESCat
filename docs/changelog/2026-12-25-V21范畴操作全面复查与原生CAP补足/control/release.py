"""Execute terminal-only paths from the exact public prefixes used for the role experiment."""
from rebind import (argparse, Path, json, gzip, sha256, check_bundle, prefix, logging, Counter,
                    require, Arcade, OperationMode, put, replay, issue, read_slots, project, markers)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("capture",type=Path)
    parser.add_argument("control",type=Path)
    parser.add_argument("purposes",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--bundle",required=True,type=Path)
    args=parser.parse_args()
    graphfile=args.control/"quotient.json"
    graph=json.loads(graphfile.read_text())
    model=graph["model"]
    states=graph["states"]
    previous={}
    samples={}
    prefixes={}
    with gzip.open(args.control/"probes.jsonl.gz") as stream:
        packet=json.loads(next(stream))
        require(packet["graph_sha256"]==sha256(graphfile.read_bytes()).hexdigest(),"model mismatch")
        for item in map(json.loads,stream):
            if item["kind"]=="sample":
                samples[item["sample"]]=item
            if item["kind"]=="occurrence":
                plan=packet["plans"][item["trial"]]
                if plan["role"]==0 and item["step"]<=plan["cut"]:
                    prefixes.setdefault(plan["state"],[]).append(samples[item["sample"]])
        for plan in packet["plans"]:
            previous[plan["state"]]=plan["forecasts"][:plan["cut"]]
    require(packet["source"]==check_bundle(args.bundle.resolve()),"build")
    rows=prefix(args.capture,model["anchor"])
    tests=json.loads(args.purposes.read_text())
    programs=[]
    for index,case in enumerate(tests):
        forecasts=list(previous[index])
        colors=forecasts[-1][1]
        held,=set(states[index])&set(model["targets"])
        for action in case["terminal"]["path"]:
            colors=project(model,colors,action)
            forecasts.append([action,colors])
        programs.append(dict(state=index,cut=len(previous[index]),held=held,
                             missing=case["terminal"]["missing"],forecasts=forecasts))
    args.output.mkdir(parents=True,exist_ok=False)
    totals=Counter()
    results=Counter()
    observed={}
    with gzip.open(args.output/"endpoints.jsonl.gz","xb") as stream:
        put(stream,"commit",graph=packet["graph_sha256"],paths=sha256(args.purposes.read_bytes()).hexdigest(),
            game=packet["game"],source=packet["source"],base=packet["base"],plans=programs)
        arcade=Arcade(operation_mode=OperationMode.OFFLINE,environments_dir=str(args.bundle.resolve()/"environment_files"),
                      recordings_dir=str(args.output.resolve()/"sdk"),logger=logging.getLogger("probe"))
        require(arcade.operation_mode==OperationMode.OFFLINE,"offline")
        for index,plan in enumerate(programs):
            env,matched,mismatch=replay(arcade,packet["game"],rows,len(rows),"prefix",totals)
            require(matched==len(rows) and mismatch is None,"before")
            missing=[]
            cut=plan["cut"]
            matched_prefix=True
            for step,(action,expected) in enumerate(plan["forecasts"],1):
                header,images=issue(env,model["laws"][action]["command"],totals,"test")
                key=(json.dumps(header,sort_keys=True),images.shape,images.tobytes())
                if key not in observed:
                    observed[key]=len(observed)
                    put(stream,"sample",sample=observed[key],header=header,images=images.tolist())
                put(stream,"occurrence",trial=index,step=step,sample=observed[key])
                actual=read_slots(images[0],model)
                results["pixel_errors"]+=sum(len(group) for group,forecast,value in
                                              zip(model["members"],expected,actual,strict=True) if forecast!=value)
                if step<=cut:
                    sample=prefixes[index][step-1]
                    matched_prefix &= sample["header"]==header and sample["images"]==images.tolist()
                else:
                    results["path_steps"]+=1
                    if plan["held"] not in markers(model,actual):
                        missing.append(step-cut)
                if header["levels_completed"]!=packet["base"] or header["full_reset"] or header["state"]!="NOT_FINISHED":
                    break
            results["matched_prefixes"]+=int(matched_prefix and step>cut)
            results["full_lengths"]+=int(step==len(plan["forecasts"]))
            results["lost_occupancy"]+=int(bool(missing))
            results["matched_loss_steps"]+=int(missing==plan["missing"])
            results["target"]+=int(set(markers(model,actual))==set(model["targets"]))
            advance=header["levels_completed"]==packet["base"]+1
            results["advanced"]+=int(advance)
            results["lost_then_advanced"]+=int(bool(missing) and advance)
            put(stream,"outcome",trial=index,issued=step,missing=missing,advance=advance)
        put(stream,"done",results=results,totals=totals)
    print(dict(results),dict(totals))
    (args.output/"endpoints.json").write_text(json.dumps(dict(results=results,totals=totals),indent=2)+"\n")
if __name__=="__main__":
    main()
