"""One public trace, frozen plans. Run from the specified experimental checkout."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
from pathlib import Path
import argparse, gzip, json, logging, subprocess, sys, time
import numpy as np
sys.path.insert(0, str(Path.cwd() / "scripts"))
from v21_adjacent_interventions import Arcade, OperationMode, issue, replay, unpack, require
from v21_local_run import check_bundle

def prefix(path, stop):
    rows=[]
    with gzip.open(path,"rt") as stream:
        for line in stream:
            event=json.loads(line)
            if event["kind"]!="receipt":
                continue
            step=event["number"]
            require(step==len(rows),"this witness requires an unbroken prefix")
            header,images=unpack(event["value"])
            echo=header["action_input"]
            action=[echo["id"],echo["data"].get("x",-1),echo["data"].get("y",-1)]
            rows.append(dict(number=step,action=action,header=header,images=images))
            if step==stop:
                return rows
    raise ValueError("prefix incomplete")

from quotient import load_graph,bindings

def read_slots(image,model):
    colors=[]
    for group in model["members"]:
        color,={int(image[row][column]) for column,row in group}
        colors.append(color)
    return tuple(colors)

def markers(model,colors):
    return tuple(site for site,color in enumerate(colors) if color==model["color"])

def project(model,colors,action):
    after=[None]*len(colors)
    for src,dest in enumerate(model["laws"][action]["move"]):
        after[dest]=colors[src]
    require(None not in after,"non-bijective slot forecast")
    return tuple(after)

def design(graph,model,states,before,frame):
    initial=read_slots(frame,model)
    start=markers(model,initial)
    targets=set(model["targets"])
    commands=range(len(model["laws"]))
    # Find an alternate prefix changing other values and fixing the marker set.
    loops=[((),initial)]+[((action,),project(model,initial,action)) for action in commands
                        if markers(model,project(model,initial,action))==start]
    routes={}
    for loop,seed in loops:
        paths={start:(loop,seed)}
        queue=[start]
        for state in queue:
            path,colors=paths[state]
            if state in before and colors!=tuple(before[state]):
                routes.setdefault(state,(path,colors))
            for action in commands:
                after=project(model,colors,action)
                dest=markers(model,after)
                if set(dest)!=targets and dest not in paths:
                    paths[dest]=(path+(action,),after)
                    queue.append(dest)
    require(set(routes)==set(states),"need distinct preconditions for every trial")
    reduced=graph["rebound"]
    plans=[]
    for index,state in enumerate(states):
        path,arrival=routes[state]
        roles,binding=bindings(model,state)
        require([list(item) for item in roles]==graph["roles"],"role mismatch")
        source=reduced["mapping"][index+2]
        distance=reduced["distance"][source]
        for role,action in enumerate(binding):
            chosen=distance>0 and role in reduced["common"][str(distance)]
            sequence=list(path)+[action]
            after=reduced["action"][role][source]
            held,=targets.intersection(state)
            if chosen:
                remaining=distance-1
                while remaining>0:
                    require(reduced["distance"][after]==remaining,"progress")
                    next_role,=reduced["common"][str(remaining)]
                    sequence.append(binding[next_role])
                    after=reduced["action"][next_role][after]
                    remaining-=1
                require(after==reduced["mapping"][1],"did not predict completion")
            colors=initial
            forecasts=[]
            for step,choice in enumerate(sequence):
                colors=project(model,colors,choice)
                forecasts.append([choice,colors])
                if step+1==len(path):
                    require(colors==arrival,"different planned arrival")
            plans.append(dict(state=index,held=held,role=role,chosen=chosen,cut=len(path),
                              distance=distance,first_class=reduced["action"][role][source],
                              forecasts=forecasts))
    return plans

def score(graph,before,plans,receipts,base):
    model=graph["model"]
    states=list(map(tuple,graph["states"]))
    reduced=graph["rebound"]
    counts=Counter()
    arrivals={}
    for plan,trial in zip(plans,receipts,strict=True):
        cut=plan["cut"]
        index=plan["state"]
        require(len(trial)>cut and cut>0,"incomplete comparison")
        require(arrivals.setdefault(index,trial[:cut])==trial[:cut],"different preconditions")
        start=tuple(trial[cut-1]["colors"])
        require(markers(model,start)==states[index] and start!=tuple(before[states[index]]),"old layout")
        first=markers(model,trial[cut]["colors"])
        actual=(0 if plan["held"] not in first else 1 if set(first)==set(model["targets"])
                else 2+states.index(first))
        counts["class_matches"]+=int(reduced["mapping"][actual]==plan["first_class"])
        counts["matched_path_lengths"]+=int(len(trial)==len(plan["forecasts"]))
        counts["test_steps"]+=len(trial)
        for record,forecast in zip(trial,plan["forecasts"]):
            counts["first_pixel_errors"]+=sum(len(group) for group,value,predicted in zip(
                model["members"],record["colors"],forecast[1],strict=True) if value!=predicted)
            counts["multi"]+=int(record["frames"]>1)
        advanced=trial[-1]["level"]>base
        if plan["chosen"]:
            counts["chosen"]+=1
            counts["chosen_advanced"]+=int(advanced)
            counts["chosen_preserved"]+=int(all(plan["held"] in markers(model,item["colors"]) for item in trial[cut:]))
            counts["suffix_actions"]+=len(trial)-cut
        else:
            counts["other_advanced_after_one"]+=int(advanced)
    counts["new_layouts"]=len(arrivals)
    counts["trials"]=len(plans)
    return dict(counts)

def put(stream,kind,**values):
    stream.write((json.dumps(dict(kind=kind,**values),separators=(",",":"))+"\n").encode())
    stream.flush()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("capture",type=Path)
    parser.add_argument("evidence",type=Path)
    parser.add_argument("graph",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--bundle",required=True,type=Path)
    args=parser.parse_args()
    model,states,_,before=load_graph(args.evidence)
    graph=json.loads(args.graph.read_bytes())
    require(model==graph["model"] and states==list(map(tuple,graph["states"])),"graph mismatch")
    with gzip.open(args.evidence/"arrivals/trials.jsonl.gz") as stream:
        record=json.loads(next(stream))
    require(record["source"]==check_bundle(args.bundle.resolve()),"build mismatch")
    anchor=model["anchor"]
    rows=prefix(args.capture,anchor)
    plans=design(graph,model,states,before,rows[-1]["images"][-1])
    print("plans",len(plans),flush=True)
    args.output.mkdir(parents=True,exist_ok=False)
    base=rows[-1]["header"]["levels_completed"]
    totals=Counter()
    samples={}
    receipts=[]
    with gzip.open(args.output/"probes.jsonl.gz","xb") as stream:
        put(stream,"commit",graph_sha256=sha256(args.graph.read_bytes()).hexdigest(),
            plans=plans,game=record["game"],source=record["source"],base=base)
        arcade=Arcade(operation_mode=OperationMode.OFFLINE,environments_dir=str(args.bundle.resolve()/"environment_files"),
                      recordings_dir=str(args.output.resolve()/"sdk"),logger=logging.getLogger("probe"))
        require(arcade.operation_mode==OperationMode.OFFLINE,"offline")
        for trial,plan in enumerate(plans):
            env,matched,mismatch=replay(arcade,record["game"],rows,anchor+1,"prefix",totals)
            require(matched==anchor+1 and mismatch is None,"prefix mismatch")
            path=[]
            for step,(choice,colors) in enumerate(plan["forecasts"]):
                header,images=issue(env,model["laws"][choice]["command"],totals,"test")
                key=(json.dumps(header,sort_keys=True),images.shape,images.tobytes())
                if key not in samples:
                    samples[key]=len(samples)
                    put(stream,"sample",sample=samples[key],header=header,images=images.tolist())
                put(stream,"occurrence",trial=trial,step=step+1,sample=samples[key])
                path.append(dict(sample=samples[key],colors=read_slots(images[0],model),
                                 frames=len(images),level=header["levels_completed"]))
                if header["levels_completed"]!=base or header["full_reset"] or header["state"]!="NOT_FINISHED":
                    break
            receipts.append(path)
        result=score(graph,before,plans,receipts,base)
        put(stream,"done",result=result,totals=totals)
    print(result,dict(totals))
    (args.output/"result.json").write_text(json.dumps(dict(result=result,totals=totals),indent=2)+"\n")
if __name__=="__main__":
    main()
