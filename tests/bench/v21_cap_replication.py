"""Fresh paired public interventions for explicitly different predicted values."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
import logging
from pathlib import Path
import sys

from arc_agi import Arcade, OperationMode
from v21_cap_routes import digest, events
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts"))
from v21_adjacent_interventions import archive, issue, load, observations, outcome, replay, require


def disagreements(directory):
    groups=defaultdict(list)
    with (directory/"predictions.tsv").open() as values, (directory/"kinds.txt").open() as kinds:
        for fields,kind in zip(csv.reader(values,delimiter="\t"),kinds,strict=True):
            game, step, *data = fields
            data=list(map(int,data))
            expected = "unknown" if data[-1]<0 else "shared" if data[-1]==data[-2] else "distinct"
            require(expected==kind.strip(),"wrong classification")
            if expected=="distinct":
                groups[game,int(step)].append(data)
    return groups


def census(capture, directory, catalog, *, menu=False):
    groups=disagreements(directory)
    identity=load(capture/"identity.json")
    require(identity["catalog_sha256"] == catalog, "unmatched public game versions")
    for game in sorted({key[0] for key in groups}):
        file=capture/(game+".jsonl.gz")
        menus={entry["number"]:entry["value"]["route"]["commands"]
               for entry in events(file) if entry["kind"]=="dispatch"}
        rows=observations(file)
        index={row["number"]:position for position,row in enumerate(rows) if row["action"][0]}
        for label,step in sorted(groups):
            if label!=game:
                continue
            edits=groups[label,step]
            chosen,alternate=edits[0][:3],edits[0][3:6]
            position=index[step]
            prior=rows[position-1]
            require(chosen in menus[step] and alternate in menus[step] and
                    (menu or rows[position]["action"]==chosen),"bad pair")
            targets=[]
            for item in edits:
                column,vertical,before,after,other=item[6:]
                require(item[:6]==chosen+alternate and prior["images"][-1,vertical,column]==before!=after
                        and other>=0 and other!=after,"unfrozen disagreement")
                targets.append([0,column,vertical,before,after])
            # Ignore step, history, targets and the orientation of the pair when
            # excluding already seen interventions at the same public input.
            screen=prior["images"][-1]
            condition=sha256(json.dumps([game,screen.shape,sorted([chosen,alternate])]).encode()+
                             screen.astype("uint8").tobytes()).hexdigest()
            yield dict(game=game, step=step, chosen=chosen, alternate=alternate, condition=condition,
                       targets=targets, other_values=[item[-1] for item in edits], source=digest(file)), rows,position


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("bundle","reference","reference_forecasts","output"):
        parser.add_argument("--"+name.replace("_","-"),type=Path,required=True)
    parser.add_argument("--batch",nargs=3,action="append",required=True,metavar=("NAME","CAPTURE","FROZEN"))
    parser.add_argument("--menu", action="store_true")
    parser.add_argument("--exclude",type=Path)
    args=parser.parse_args()
    catalog=digest(args.bundle/"offline_public_games_manifest.json")
    require(catalog==load(Path("config/official-public25-sources.json"))["catalog_sha256"],"invalid kit")
    args.output.mkdir(exist_ok=False)
    seen={case["condition"] for case,_,_ in census(args.reference,args.reference_forecasts,catalog)}
    if args.menu:
        require(args.exclude is not None, "previous real trials required")
        for case in events(args.exclude):
            if "condition" in case:
                seen.add(case["condition"])
        # Exclude even non-distinguishing pairs that were physically tried
        # in the initial inspection, before assessing selected interventions.
        for path in sorted(args.reference.glob("*.jsonl.gz")):
            for event in events(path):
                if event["kind"]=="receipt":
                    screen=event["value"]["frame"][-1]
                elif event["kind"]=="dispatch":
                    dispatch=event["value"]
                    command=dispatch["action"]
                    if max(command[1:])<0 or not any(edit[0]==0 for edit in dispatch["forecast"]["edits"]):
                        continue
                    options=[]
                    for position,candidate in enumerate(dispatch["route"]["commands"]):
                        diff=[abs(left-right) for left,right in zip(command,candidate) if left!=right]
                        if candidate[0]==command[0] and len(diff)==1:
                            options.append((diff[0],position,candidate))
                    if options:
                        condition=[path.name.removesuffix(".jsonl.gz"),[len(screen),len(screen[0])],
                                   sorted([command,min(options)[2]])]
                        seen.add(sha256(json.dumps(condition).encode()+b"".join(map(bytes,screen))).hexdigest())
    summary=dict(reference_conditions=len(seen),batches={})
    arcade=Arcade(operation_mode=OperationMode.OFFLINE,environments_dir=str(args.bundle/"environment_files"),
                  recordings_dir=str(args.output/"sdk"),logger=logging.getLogger("contrast"))
    with gzip.open(args.output/"pairs.jsonl.gz","xt",encoding="utf-8") as ledger:
        for name,capture,forecasts in args.batch:
            counts,costs=Counter(),Counter()
            for case,rows,position in census(Path(capture),Path(forecasts),catalog,menu=args.menu):
                counts["proposed"]+=1
                counts["proposed_cells"]+=len(case["targets"])
                if case["condition"] in seen:
                    counts["duplicate"]+=1
                    archive(ledger,"duplicate",batch=name,**case)
                    continue
                seen.add(case["condition"])
                archive(ledger,"commit",batch=name,**case)
                actual=[]
                for side in ("chosen","alternate"):
                    env,matched,error=replay(arcade,case["game"],rows,position,side,costs)
                    require(error is None and matched==position,"public prefix diverged")
                    metadata,images=issue(env,case[side],costs,side)
                    archive(ledger,"response",side=side,matched=matched,header=metadata,frame=images.tolist())
                    if outcome(rows[position-1],case[side],metadata,images,case["targets"]) is None:
                        actual.append(None)
                    else:
                        actual.append([int(images[-1,row,column]) for _,column,row,_,_ in case["targets"]])
                if None in actual:
                    counts["boundary"]+=1
                    continue
                counts["comparable"]+=1
                hit=[[],[]]
                for index,target in enumerate(case["targets"]):
                    selected=actual[0][index]==target[-1]
                    twin=actual[1][index]==target[-1]
                    hit[0].append(selected)
                    hit[1].append(twin)
                    counts["cells"]+=1
                    counts["both_values_right"]+=selected and actual[1][index]==case["other_values"][index]
                    counts[("both" if twin else "chosen_only") if selected else
                           ("alternate_only" if twin else "neither")]+=1
                counts["whole_chosen_only"]+=all(hit[0]) and not all(hit[1])
            summary["batches"][name]=dict(counts=counts,costs=costs,
                frozen={file:digest(Path(forecasts)/file) for file in ("predictions.tsv","kinds.txt")})
    (args.output/"replication.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps(summary,indent=2))


if __name__=="__main__":
    main()
