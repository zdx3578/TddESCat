"""Read public windows and pre-issued forecasts. Retrospective registration only."""
import argparse
from collections import Counter
from functools import lru_cache
import gzip
import json
from pathlib import Path
import sys
import numpy as np
from candidates import BATCHES, CURRENT, HISTORY, actions, checked, verify

@lru_cache(maxsize=32)
def planes(frame):
    pixels = np.frombuffer(frame, dtype=np.uint8)
    # Disjoint bit planes preserve equality without ordering palette labels.
    return tuple(int.from_bytes(np.packbits((pixels >> shift)&1,bitorder="little"),"little")
                 for shift in range(int(pixels.max()).bit_length()))

@lru_cache(maxsize=None)
def regions(shape):
    height, width = shape
    full = (1<<(height*width))-1
    dotted = full//((1<<width)-1)
    result = []
    for limit,vertical,horizontal in [(height,1,0),(width,0,1)]:
        for amount in range(1,limit):
            exposed = ((1<<(amount*width))-1) if vertical else ((1<<amount)-1)*dotted
            offset = amount*(width if vertical else 1)
            result.append((amount*vertical,amount*horizontal,offset,full^exposed))
            result.append((-amount*vertical,-amount*horizontal,-offset,full^(exposed<<((limit-amount)*(width if vertical else 1)))))
    return result

@lru_cache(maxsize=4096)
def register(before,after,shape):
    if before==after:
        return None
    prior, now = planes(before),planes(after)
    count = max(len(prior),len(now))
    pairs = list(zip(prior+(0,)*(count-len(prior)),now+(0,)*(count-len(now))))
    changed = 0
    for old,new in pairs:
        changed |= old^new
    maximum = 0
    ties = []
    for vertical,horizontal,offset,overlap in regions(shape):
        unshifted = (changed & overlap).bit_count()
        if unshifted < maximum or not unshifted:
            continue
        mismatch = 0
        for old,new in pairs:
            mismatch |= ((old<<offset) if offset>0 else (old>>-offset))^new
        gain = unshifted-(mismatch&overlap).bit_count()
        if gain > maximum:
            maximum,ties = gain,[]
        if gain and gain == maximum:
            size = overlap.bit_count()
            ties.append((vertical,horizontal,size,size-unshifted,size-unshifted+gain))
    return ties[0] if len(ties)==1 else None

def measure(before,frames,shape):
    net = register(before,frames[-1],shape)
    if not net:
        return None
    vertical,horizontal,size,original,shifted = net
    sequence = []
    for number,(first,second) in enumerate(zip((before,)+frames[:-1],frames,strict=True),1):
        result = register(first,second,shape)
        if not result:
            continue
        direction = result[:2]
        if sequence and sequence[-1][1]==number-1 and sequence[-1][2:]==list(direction):
            sequence[-1][1] = number
        else:
            sequence.append([number,number,*direction])
    runs = [run for run in sequence if run[1]>run[0] and
            tuple((run[1]-run[0]+1)*value for value in run[2:])==net[:2]]
    return dict(translation=[vertical,horizontal],overlap=size,stationary_matches=original,
                shifted_matches=shifted,consistent_runs=runs)

def score(row,shape,command,before,after,status,detail):
    height,width = shape
    forecast = row["ticket"]["forecast"]
    verify(command==tuple(row["command"])==tuple(forecast["command"]) and tuple(row["shape"])==shape,
           "command or shape")
    verify(bytes.fromhex(row["screen"])==np.frombuffer(before,dtype=np.uint8).reshape(shape).T.tobytes(),
           "matrix prefix")
    proposed = {}
    for phase,column,line,old,new in forecast["edits"]:
        if phase!=0:
            continue  # Positive phases are window predictions, not additional endpoint edits.
        point = line*width+column
        verify(phase==0 and 0<=line<height and 0<=column<width and point not in proposed
               and before[point]==old and old!=new, "forecast input")
        proposed[point]=new
    verify(len(proposed)==forecast["predicted"], "count")
    if not detail:
        return
    vertical,horizontal = detail["translation"]
    counts = {label:Counter(actual=0,correct=0,wrong_write=0) for label in ("transport","residual","exposed")}
    overlap = original = shifted = 0
    for point,(old,new) in enumerate(zip(before,after,strict=True)):
        line,column = divmod(point,width)
        source_line,source_column = line-vertical,column-horizontal
        if 0<=source_line<height and 0<=source_column<width:
            carried = before[source_line*width+source_column]
            label = "transport" if carried==new else "residual"
            overlap += 1
            original += old==new
            shifted += carried==new
        else:
            label = "exposed"
        counts[label].update(actual=int(old!=new),correct=int(proposed.get(point)==new),
                             wrong_write=int(point in proposed and proposed[point]!=new))
    verify((overlap,original,shifted)==tuple(detail[key] for key in
           ("overlap","stationary_matches","shifted_matches")), "direct raster review")
    detail.update(status=status,regions=counts,
                  exact=all(group["wrong_write"]==0 and group["actual"]==group["correct"]
                            for group in counts.values()))

def development(implementation,protocol):
    root = implementation/CURRENT
    manifest = json.loads((root/"surround-fresh/manifest.json").read_bytes())
    with gzip.open(root/"surround-generated/matrix.jsonl.gz","rb") as stream:
        rows = [json.loads(line) for line in stream]
    games = {row["game"] for row in rows}
    verify(len(games)==1 and len(rows)==300,"matrix coverage")
    path = root/"surround-fresh/public"/(rows[0]["game"]+".jsonl.gz")
    checked(manifest,path,protocol)
    results = []
    commands,decisions = Counter(),Counter()
    for item,row in zip(actions(path,protocol),rows,strict=True):
        step,command,shape,before,frames,aligned = item
        commands[command[0]]+=1
        verify(step==int(row["number"]),"sequence")
        section = row["ticket"]["generation"]["programs"].get("section") or {}
        status = (section.get("surround") or {}).get("status","none")
        decisions[status]+=1
        detail = measure(before,frames,shape) if aligned else None
        score(row,shape,command,before,frames[-1],status,detail)
        if detail:
            detail.update(step=step,command=command,frames=len(frames))
            results.append(detail)
    totals = {key:sum((entry["regions"][key] for entry in results),Counter())
              for key in ("transport","residual","exposed")}
    return dict(game=rows[0]["game"],commands=commands,decisions=decisions,positive=results,
                exact=sum(entry["exact"] for entry in results),totals=totals)

def historical(experiment,implementation,protocol):
    counts = Counter()
    examples = {}
    builds = set()
    for batch in BATCHES:
        manifest = json.loads((implementation/CURRENT/"surround-generated"/batch/"manifest.json").read_bytes())
        root = experiment/(CURRENT/"joint/live" if batch=="joint" else HISTORY/batch)
        verify(len(manifest["captures"])==25,"capture count")
        for name in sorted(manifest["captures"]):
            path = root/name
            checked(manifest,path,protocol)
            builds.add(name)
            for step,command,shape,before,frames,aligned in actions(path,protocol):
                counts["issued"]+=1
                if not aligned:
                    continue
                counts["comparable"]+=1
                detail = measure(before,frames,shape)
                if not detail:
                    continue
                counts["positive"]+=1
                if not detail["consistent_runs"]:
                    continue
                counts["repeated"]+=1
                key = name.removesuffix(".jsonl.gz")
                group = examples.setdefault(key,dict(events=0,example=[batch,step,command,detail]))
                group["events"]+=1
    verify(len(builds)==25,"build grouping")
    return dict(counts=counts,repeated_examples=examples)

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment",type=Path)
    parser.add_argument("implementation",type=Path)
    parser.add_argument("target",choices=["historical","development"])
    args = parser.parse_args()
    sys.path.insert(0,str((args.implementation/"tests/bench").resolve()))
    import v21_cap_stream as protocol
    result = (development(args.implementation,protocol) if args.target=="development"
              else historical(args.experiment,args.implementation,protocol))
    print(json.dumps(result,indent=2,sort_keys=True))
