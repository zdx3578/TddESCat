"""Retrospective evidence audit. No missing-atom truth enters the learner."""
import argparse,csv,hashlib,json,subprocess
from collections import Counter,defaultdict
from pathlib import Path
from score import METHODS,check,edits
from capture import load_validator,events

def encode(values):
    return " ".join(map(str,values))+"\n"

def collect(capture,validator,table):
    points=[]
    previous=None
    occurrences=[{} for _ in range(6)]
    for item in events(capture,validator):
        if item[0]=="issue":
            command=item[2:]
            if command[0]:
                forecast=next(table)
                check(forecast["capture"]==capture.name.split(".")[0] and int(forecast["step"])==item[1]
                      and tuple(int(forecast[field]) for field in ("action","column","row"))==command,"event")
            continue
        _,step,aligned,height,width,level,raw,*menu=item
        last=bytes.fromhex(raw)[-height*width:]
        if previous is None or old_level!=level:
            occurrences=[{} for _ in range(6)]
        if aligned:
            proposals=[dict(edits(forecast[name],previous,width,height)) for name in METHODS]
            update=[]
            for site,(old,new) in enumerate(zip(previous,last,strict=True)):
                if old==new:
                    continue
                pair=(old,new)
                column,row=site%width,site//width
                keys=[(command,column,row,pair),(command[0],column,row,pair),(command,pair),
                      (command[0],pair),pair,(column,row)]
                witnesses=[ledger.get(key) for ledger,key in zip(occurrences,keys,strict=True)]
                predicted=tuple(proposal.get(site,-1) for proposal in proposals)
                points.append((step,command,column,row,old,new,predicted,witnesses))
                update.append(keys)
            # Same-event pixels cannot support one another as previous examples.
            for keys in update:
                for ledger,key in zip(occurrences,keys,strict=True):
                    ledger[key]=step
        previous=last
        old_level=level
    return points

def ask(groups,args):
    lines=[encode([len(groups)])]
    for name,points in groups:
        lines.extend([encode([len(points),max((item[0] for item in points),default=0),len(METHODS)]),
                      encode(point[0] for point in points),encode(point[5]+2 for point in points)])
        lines.extend(encode(point[6][index]+2 for point in points) for index in range(len(METHODS)))
    script=Path(__file__).with_name("gaps.g")
    process=subprocess.run([args.gap,"-l",args.root,"-b","-q","-r","-A","--quitonbreak","--alwaystrace",str(script)],
                           input="".join(lines),text=True,capture_output=True)
    if process.returncode:
        raise RuntimeError(process.stderr+process.stdout[-300:])
    replies=iter(process.stdout.splitlines())
    for name,points in groups:
        result={}
        for tag in ("unavailable","unwritten","steps"):
            label,*values=next(replies).split()
            check(label==tag,tag)
            result[tag]=set(map(int,values))
        unavailable={index for index,point in enumerate(points,1) if point[5] not in point[6]}
        check(result["unavailable"]==unavailable and result["unwritten"]==
              {idx for idx,point in enumerate(points,1) if max(point[6])<0}
              and result["steps"]=={points[index-1][0] for index in unavailable},"CAP and direct disagreement")
        yield name,points,result
    check(next(replies,None) is None,"extra CAP rows")

def main():
    parser=argparse.ArgumentParser()
    for field in ("experiment","history","run","gap","root"):
        parser.add_argument(field)
    args=parser.parse_args()
    validator=load_validator(args.experiment)
    directory=Path(args.run)
    manifest=json.loads((directory/"manifest.json").read_text())
    captures=sorted(Path(args.history).glob("*.jsonl.gz"))
    check({path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in captures}==manifest["captures"],"capture mismatch")
    check(hashlib.sha256((directory/"frozen.tsv").read_bytes()).hexdigest()==manifest["frozen"],"forecast mismatch")
    with (directory/"frozen.tsv").open() as stream:
        table=csv.DictReader(stream,delimiter="\t")
        groups=[(path.name.split(".")[0],collect(path,validator,table)) for path in captures]
        check(next(table,None) is None,"extra prediction")
    counts=Counter()
    by_action=defaultdict(Counter)
    first={}
    for name,points,result in ask(groups,args):
        counts["unavailable_steps"]+=len(result["steps"])
        counts["all_positions"]+=len(points)
        totals=defaultdict(set)
        for index in sorted(result["unavailable"]):
            step,command,col,row,old,new,predicted,witnesses=points[index-1]
            condition=next((label for label,value in zip(("bound_site","family_site","bound_elsewhere",
                   "family_elsewhere","other_action"),witnesses[:5],strict=True) if value is not None),"first_pair")
            coverage="absent" if index in result["unwritten"] else "only_wrong_values"
            for key in (condition,coverage,"unavailable","new_site" if witnesses[5] is None else "seen_site"):
                counts[key]+=1
                by_action[command[0]][key]+=1
                totals[key].add(step)
            first.setdefault((condition,coverage),dict(capture=name,step=step,command=command,column=col,row=row,
                          old=old,new=new,proposals=predicted,earlier_steps=witnesses))
        for label,steps in totals.items():
            counts[label+"_actions"]+=len(steps)
    audit=json.loads((directory/"review.json").read_text())
    check(counts["unavailable"]==audit["pairs"]["unavailable_true_edits"] and
          counts["unavailable_steps"]==audit["pairs"]["at_least_one_missing"],"review disagreement")
    result={"totals":counts,"by_action":by_action,"first_examples":{".".join(key):value for key,value in first.items()}}
    (directory/"gaps.json").write_text(json.dumps(result,indent=2)+"\n")
    print(dict(counts))
if __name__=="__main__":
    main()
