"""Replay public slot histories. No SDK, hidden game state, or precomputed graph is read."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import gzip
import json
import subprocess

def require(condition, reason):
    if not condition:
        raise ValueError(reason)

def read(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)

def command(header):
    echo=header["action_input"]
    return echo["id"],echo["data"].get("x",-1),echo["data"].get("y",-1)

def history(path,start,end):
    result=[]
    for entry in read(path):
        if entry["kind"]!="receipt" or entry["number"]<start:
            continue
        require(entry["number"]==start+len(result),"prefix gap")
        result.append(entry["value"])
        if entry["number"]==end:
            break
    require(len(result)==end-start+1,"incomplete prefix")
    require(len({row["levels_completed"] for row in result})==1,"level boundary")
    return result

def discover(rows):
    frames=[row["frame"][-1] for row in rows]
    words={(column,row):tuple(frame[row][column] for frame in frames)
           for row in range(len(frames[0])) for column in range(len(frames[0][row]))}
    remaining={site for site,word in words.items() if len(set(word))>1}
    fragments=[]
    while remaining:
        start=min(remaining)
        todo=[start]
        remaining.remove(start)
        for column,row in todo:
            for neighbor in [(column-1,row),(column+1,row),(column,row-1),(column,row+1)]:
                if neighbor in remaining and words[neighbor]==words[start]:
                    todo.append(neighbor)
                    remaining.remove(neighbor)
        fragments.append(tuple(sorted(todo)))
    events=defaultdict(list)
    for step,row in enumerate(rows[1:],1):
        events[command(row)].append(step)
    operations={}
    for action,steps in sorted(events.items()):
        groups=defaultdict(list)
        for region in fragments:
            origin=region[0]
            word=words[origin]
            if any(word[step-1]!=word[step] for step in steps):
                shape=tuple((column-origin[0],row-origin[1]) for column,row in region)
                groups[shape].append(region)
        mapping={}
        for group in groups.values():
            signatures=[]
            for offset in [-1,0]:
                signatures.append([tuple(words[region[0]][step+offset] for step in steps) for region in group])
            before,after=signatures
            if Counter(before)!=Counter(after):
                continue
            require(len(set(before))==len(before),"ambiguous successor; no identity guess")
            for region,signature in zip(group,before,strict=True):
                mapping[region]=group[after.index(signature)]
        if mapping:
            operations[action]=mapping
    members=sorted({region for mapping in operations.values() for region in mapping})
    shapes={tuple((column-region[0][0],row-region[0][1]) for column,row in region) for region in members}
    require(len(shapes)==1 and len(operations)>=2,"case requires one common footprint and multiple actions")
    return members,operations,len(fragments),max(max(word) for word in words.values())+1

def observed_branches(path):
    samples={}
    trials=defaultdict(list)
    records=read(path)
    frozen=next(records)
    require(frozen["kind"]=="commit","missing initial plan")
    for row in records:
        if row["kind"]=="sample":
            samples[row["sample"]]=row
        if row["kind"]=="occurrence":
            trail=trials[row["trial"]]
            require(row["step"]==len(trail)+1,"step mismatch")
            trail.append(row["sample"])
    for trial,plan in enumerate(frozen["plans"]):
        cut=plan["cut"]
        require(0<cut<len(trials[trial]),"missing real predecessor")
        previous,present=[samples[index] for index in trials[trial][cut-1:cut+1]]
        require(previous["header"]["levels_completed"]==present["header"]["levels_completed"] or
                len(present["images"])>1,"no comparable frame")
        yield previous["images"][-1],(command(present["header"]),),present["images"][0]

def observed_orders(path,frame):
    active=False
    for row in read(path):
        if row["kind"]=="commit":
            active=row["name"] in ("forward","reverse")
            prefix=[]
        elif active and row["kind"]=="receipt":
            prefix.append(command(row["header"]))
            require(len(row["images"])==1,"unexpected multi-window order trial")
            if len(prefix)==2:
                yield frame,tuple(prefix),row["images"][0]
                active=False

def main():
    parser=argparse.ArgumentParser()
    for name in ("history","evidence","gap","gap-root"):
        parser.add_argument("--"+name,required=True)
    for name in ("start","end"):
        parser.add_argument("--"+name,required=True,type=int)
    args=parser.parse_args()
    evidence=Path(args.evidence)
    files=[Path(args.history),evidence/"held/probes.jsonl.gz",evidence/"joint/trials.jsonl.gz"]
    rows=history(files[0],args.start,args.end)
    members,operations,fragments,palette=discover(rows)
    locations=[region[0] for region in members]
    labels={region:index for index,region in enumerate(members,1)}
    commands=list(operations)
    lines=[[len(members),len(members[0]),len(commands),palette]]
    for mapping in operations.values():
        local=sorted(mapping)
        lines.extend([[labels[region] for region in local],[labels[mapping[region]] for region in local]])
    def reading(image):
        return [int(image[row][column])+1 for group in members for column,row in group]
    branches=list(observed_branches(files[1]))
    swaps=list(observed_orders(files[2],rows[-1]["frame"][-1]))
    cases=branches+swaps
    lines.append([len(cases)])
    for before,path,after in cases:
        lines.extend([[commands.index(action)+1 for action in path],reading(before)])
    request="".join(" ".join(map(str,line))+"\n" for line in lines)
    output=subprocess.run([args.gap,"-l",args.gap_root,"-b","-q","-r","-A","--quitonbreak",
                           "--alwaystrace",str(Path(__file__).with_name("glue.g"))],
                          input=request,check=True,capture_output=True,text=True).stdout
    report=dict(hashes=[sha256(path.read_bytes()).hexdigest() for path in files],start=args.start,end=args.end,
                fragments=fragments,commands=commands,supports=[len(law) for law in operations.values()])
    predicted=[]
    for line in output.splitlines():
        tag,*items=line.split()
        values=[int(token) for token in items]
        if tag=="prediction":
            predicted.append(values)
        elif tag=="move":
            law=operations[commands[values[0]-1]]
            require([labels[law.get(region,region)] for region in members]==values[1:],"bad extension")
        elif tag in ("conflicts","commutator"):
            header=3 if tag=="conflicts" else 2
            report.setdefault(tag,[]).append([*values[:header],[locations[index-1] for index in values[header:]]])
        else:
            report.setdefault(tag,[]).append(values)
    totals=Counter()
    for (before,path,after),forecast in zip(cases,predicted,strict=True):
        actual=reading(after)
        require(actual==forecast,"slot forecast refuted")
        kind="branch" if len(path)==1 else "swap"
        totals[kind+"_hits"]+=1
        totals[kind+"_pixels"]+=len(actual)
        totals[kind+"_edits"]+=sum(prior!=post for prior,post in zip(reading(before),actual,strict=True))
    report["checks"]=dict(totals)
    endings={path:reading(after) for _,path,after in swaps}
    report["swap_differences"]=[[commands.index(path[0])+1,commands.index(path[1])+1,
       sum(left!=right for left,right in zip(result,endings[path[::-1]],strict=True))]
       for path,result in endings.items() if path[0]<path[1]]
    print(json.dumps(report,indent=2))
if __name__=="__main__":
    main()
