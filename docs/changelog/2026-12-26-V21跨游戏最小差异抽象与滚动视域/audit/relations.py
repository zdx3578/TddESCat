"""Find exact shared subrelations of observed edits. No command is inferred here."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys
from candidates import BATCHES, CURRENT, HISTORY, actions, checked, edits, verify

def spans(points):
    return all(len(set(axis))>1 for axis in zip(*points))

def pieces(net,width):
    groups = defaultdict(list)
    for address,old,new in net:
        groups[old,new].append(divmod(address,width))
    seen = set()
    for (old,new),points in groups.items():
        back = groups.get((new,old))
        # Use row-major order to name the two ports; neither is a designated object.
        if not back or points[0] > back[0] or len(points)!=len(back):
            continue
        anchor = points[0]
        vertical,horizontal = back[0][0]-anchor[0],back[0][1]-anchor[1]
        if [(row+vertical,col+horizontal) for row,col in points] != back:
            continue
        offsets = tuple((row-anchor[0],col-anchor[1]) for row,col in points)
        reconstructed = set()
        for delta_row,delta_col in offsets:
            row,col = anchor[0]+delta_row,anchor[1]+delta_col
            reconstructed.add((row*width+col,old,new))
            reconstructed.add(((row+vertical)*width+col+horizontal,new,old))
        verify(len(reconstructed)==2*len(points) and not (seen & reconstructed),"overlapping roles")
        seen.update(reconstructed)
        yield anchor,offsets,(vertical,horizontal),old,new,reconstructed
    remaining = set(net)-seen
    verify(tuple(sorted(seen|remaining))==net and not seen&remaining,"residual loss")

def review(instances,grouping):
    groups = defaultdict(list)
    for index,entry in enumerate(instances):
        groups[tuple(entry[name] for name in grouping)].append(index)
    supported = set()
    classes = 0
    best = None
    for ids in groups.values():
        if len({instances[index]["event"][0] for index in ids})<2:
            continue
        classes+=1
        supported.update(ids)
        first = max(ids,key=lambda index: len(instances[index]["members"]))
        second = max((index for index in ids if instances[index]["event"][0]!=instances[first]["event"][0]),
                     key=lambda index: len(instances[index]["members"]))
        strength = min(len(instances[index]["members"]) for index in (first,second))
        if not best or strength>best[0]:
            best = strength,first,second
    def example(entry):
        return dict(event=entry["event"],command=entry["command"],anchor=entry["anchor"],
                    displacement=entry["shift"],palette=entry["palette"],members=len(entry["members"]),
                    total=entry["total"])
    return dict(classes=classes,pieces=len(supported),
                events=len({instances[index]["event"] for index in supported}),
                games=len({instances[index]["event"][0] for index in supported}),
                edits=sum(2*len(instances[index]["members"]) for index in supported),
                witness=[example(instances[index]) for index in best[1:]] if best else [])

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment",type=Path)
    parser.add_argument("implementation",type=Path)
    args = parser.parse_args()
    sys.path.insert(0,str((args.implementation/"tests/bench").resolve()))
    import v21_cap_stream as protocol
    instances = []
    actions_used = total = 0
    for batch in BATCHES:
        root = args.experiment/(CURRENT/"joint/live" if batch=="joint" else HISTORY/batch)
        manifest = json.loads((args.implementation/CURRENT/"surround-generated"/batch/"manifest.json").read_bytes())
        verify(len(manifest["captures"])==25, "games")
        for name in sorted(manifest["captures"]):
            path = root/name
            checked(manifest,path,protocol)
            for step,command,shape,before,frames,aligned in actions(path,protocol):
                if not aligned:
                    continue
                net = edits(before,frames[-1])
                width = shape[1]
                if not net or not spans([divmod(address,width) for address,old,new in net]):
                    continue
                actions_used += 1
                total += len(net)
                for anchor,offsets,shift,old,new,recovered in pieces(net,width):
                    if len(offsets)<2 or not spans([divmod(address,width) for address,old,new in recovered]):
                        continue
                    code,column,row = command
                    port = (row-anchor[0],column-anchor[1]) if code==6 else None
                    instances.append(dict(event=(name.removesuffix(".jsonl.gz"),batch,step),command=command,
                        dimensions=shape,anchor=anchor,palette=(old,new),button=code,binding=port,
                        members=offsets,shift=shift,total=len(net)))
    options = [("anchor","palette","button","members","shift"),("palette","button","members","shift"),
               ("button","members","shift"),("members","shift"),("members",),("shift",),()]
    result = dict(eligible_events=actions_used,eligible_edits=total,eligible_local_relations=len(instances))
    for fields in options:
        result["keep_"+"+".join(("dimensions","binding")+fields)] = review(instances,("dimensions","binding")+fields)
    print(json.dumps(result,indent=2,sort_keys=True))

if __name__=="__main__":
    main()
