"""Build two action alphabets from the same tested occupancy graph."""
import argparse, json, gzip, subprocess, hashlib
from pathlib import Path

def solve(args,rows):
    numbers=[[len(rows),len(rows[0])]]+[[value+1 for value in col] for col in zip(*rows,strict=True)]
    encoded="".join(" ".join(map(str,row))+"\n" for row in numbers)
    run=subprocess.run([args.gap,"-l",args.gap_root,"-b","-q","-r","-A","--quitonbreak",
                    "--alwaystrace",str(Path(__file__).with_name("quotient.g"))],
                    input=encoded,text=True,capture_output=True,check=True)
    result=dict(action=[],common={})
    for line in run.stdout.splitlines():
        tag,*values=line.split()
        values=list(map(int,values))
        if tag=="action":
            result[tag].append([value-1 for value in values])
        elif tag=="common":
            result[tag][values[0]]=[value-1 for value in values[1:]]
        else:
            assert tag in {"classes","mapping","distance"}
            result[tag]=[value-1 for value in values] if tag=="mapping" else values
    for index,row in enumerate(rows):
        abstract=result["mapping"][index]
        for command,after in enumerate(row):
            assert result["action"][command][abstract]==result["mapping"][after]
    return result

def load_graph(root):
    with gzip.open(root/"arrivals/trials.jsonl.gz") as stream:
        first=next(stream)
    with gzip.open(root/"held/probes.jsonl.gz") as stream:
        committed=json.loads(next(stream))
        assert committed["parent_line_sha256"]==hashlib.sha256(first).hexdigest()
        data,=[study for study in json.loads(first)["models"] if study["model"]["anchor"]==committed["anchor"]]
        model=data["model"]
        samples={}
        trials=[[] for _ in committed["plans"]]
        for item in map(json.loads,stream):
            if item["kind"]=="sample":
                samples[item["sample"]]=item
            if item["kind"]=="occurrence":
                trials[item["trial"]].append(item["sample"])
    def read(index):
        image=samples[index]["images"][0]
        values=[]
        for group in model["members"]:
            color,={image[row][column] for column,row in group}
            values.append(color)
        return tuple(site for site,color in enumerate(values) if color==model["color"]),values
    targets=set(model["targets"])
    moves=[law["move"] for law in model["laws"]]
    before={}
    edges={}
    for trial,plan in zip(trials,committed["plans"],strict=True):
        cut=plan["cut"]
        state,colors=read(trial[cut-1])
        assert before.setdefault(state,colors)==colors
        end,_=read(trial[cut])
        reply=samples[trial[cut]]["header"]
        echo=reply["action_input"]
        command=[echo["id"],echo["data"]["x"],echo["data"]["y"]]
        action,=[index for index,law in enumerate(model["laws"]) if law["command"]==command]
        assert (state,action) not in edges
        edges[state,action]=end
    states=sorted(before)
    assert len(edges)==len(states)*len(moves)
    return model,states,edges,before

def bindings(model,state):
    held,=set(state).intersection(model["targets"])
    needed,=set(model["targets"])-{held}
    candidates=[]
    for index,law in enumerate(model["laws"]):
        move=law["move"]
        candidates.append(((int(move[held]!=held),int(move[needed]!=needed)),index))
    candidates.sort()
    signatures=[item[0] for item in candidates]
    if len(set(signatures))!=len(signatures):
        raise ValueError("ambiguous action role")
    return signatures,[item[1] for item in candidates]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("evidence",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--gap",required=True)
    parser.add_argument("--gap-root",required=True)
    args=parser.parse_args()
    model,states,edges,_=load_graph(args.evidence)
    targets=set(model["targets"])
    actual=[[0]*len(model["laws"]),[1]*len(model["laws"])]
    relative=actual.copy()
    roles,_=bindings(model,states[0])
    for state in states:
        held,=targets.intersection(state)
        row=[]
        for action in range(len(model["laws"])):
            after=edges[state,action]
            row.append(0 if held not in after else 1 if set(after)==targets else 2+states.index(after))
        signatures,permutation=bindings(model,state)
        assert signatures==roles
        actual.append(row)
        relative.append([row[action] for action in permutation])
    direct=solve(args,actual)
    rebound=solve(args,relative)
    assert all(direct["distance"][old]==rebound["distance"][new] for old,new in
               zip(direct["mapping"],rebound["mapping"],strict=True))
    for entry in (direct,rebound):
        print(entry["classes"],entry["common"])
    output=dict(roles=roles,states=states,model=model,concrete=direct,rebound=rebound)
    args.output.write_text(json.dumps(output,separators=(",",":"))+"\n")
if __name__=="__main__":
    main()
