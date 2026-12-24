"""Paired temporal measurements on archived public endpoints with no cross-game pairs."""
import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import mean,median

from v21_pairwise_effects import episodes,require


def changes(first,second,sieve):
    # Nonzero bytes after xor. All values in this dataset are four-bit symbols.
    different=first ^ second
    return ((different | different>>1 | different>>2 | different>>3)&sieve).bit_count()


def similarity(first,second):
    shared=sum(min(amount,second.get(key,0)) for key,amount in first.items())
    total=sum(first.values())+sum(second.values())-shared
    return shared/total if total else 1.0


def comparative(meter,label,values):
    if len(values)<2:
        return
    # Smaller distance is better. Each target has unit weight.
    meter[label+"_compared"]+=1
    meter[label+"_adjacent"]+=values[-1]
    meter[label+"_older"]+=mean(values[:-1])
    best=min(values[:-1])
    meter[label+("_strict" if values[-1]<best else "_tie" if values[-1]==best else "_older_better")]+=1


def study(path,predictions):
    stats=Counter()
    frames,bags,counts=[],[],[]
    fractions=[]
    for item in episodes(path):
        if item[0]=="prepare":
            _,number,restart,before,width,height,command=item
            if restart:
                frames,bags,counts=[],[],[]
            continue
        _,kind,after=item
        if kind!="ordinary":
            frames,bags,counts=[],[],[]
            stats[kind]+=1
            continue
        size=len(before)
        start=int.from_bytes(before,"little")
        end=int.from_bytes(after,"little")
        if not frames:
            frames=[start]
            sieve=int.from_bytes(b"\x01"*size,"little")
        require(frames[-1]==start and max(before+after)<16,"invalid public continuity")
        distances=[changes(earlier,end,sieve) for earlier in frames]
        bag=Counter((old,new) for old,new in zip(before,after,strict=True) if old!=new)
        edited=sum(bag.values())
        require(edited==distances[-1],"distance check")
        comparative(stats,"frame",[value/size for value in distances])
        comparative(stats,"pattern",[1-similarity(earlier,bag) for earlier in bags])
        stats["actions"]+=1
        stats["cells"]+=size
        stats["edited"]+=edited
        stats["under_half"]+=int(edited*2<size)
        stats["over_or_equal_half"]+=int(edited*2>=size)
        stats["under_tenth"]+=int(edited*10<size)
        stats["nonempty"]+=int(edited>0)
        stats["raw_adjacent_pairs"]+=int(bool(bags))
        stats["raw_all_pairs"]+=len(bags)
        fractions.append(edited/size)
        # Descriptive upper-tail rank only. No tuning of any admissibility threshold.
        upper=(1+sum(amount>=edited for amount in counts))/(1+len(counts))
        if predictions is not None and edited and len(counts)>=9:
            group="extreme" if upper<=0.1 else "other"
            stats[group+"_eligible"]+=1
            stats[group+"_changes"]+=edited
            for mode,forecast in predictions.items():
                row=forecast[number]
                require(row[2]==edited,"forecast scope")
                stats[group+"_"+mode+"_exact"]+=row[1]
                stats[group+"_"+mode+"_correct"]+=row[3]
        if edited and upper<=0.1:
            stats["high_rank"]+=1
            stats["high_rank_cells"]+=edited
        frames.append(end)
        bags.append(bag)
        counts.append(edited)
    return stats,fractions


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("data",type=Path)
    parser.add_argument("destination",type=Path)
    parser.add_argument("--forecasts",type=Path)
    options=parser.parse_args()
    totals=Counter()
    all_fractions=[]
    games={}
    for path in sorted(options.data.glob("replay-*.js")):
        predictions=None
        if options.forecasts is not None:
            raw=json.loads((options.forecasts/(path.stem[7:]+".json")).read_text())
            predictions={mode:{row[0]:row for row in run["rows"]} for mode,run in raw.items()}
        stats,fractions=study(path,predictions)
        totals.update(stats)
        games[path.stem[7:]]=dict(stats=stats,median=median(fractions),sha256=sha256(path.read_bytes()).hexdigest())
        all_fractions.extend(fractions)
    report=dict(games=games,totals=totals,median=median(all_fractions))
    options.destination.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(totals,median(all_fractions))


if __name__=="__main__":
    main()
