"""Contrast every legal single-coordinate ordered pair before inspecting outcomes."""
from collections import defaultdict
import argparse
import csv
import json
from itertools import groupby
from pathlib import Path
from v21_cap_contrast import classify
from v21_cap_routes import digest
from v21_cap_stream import require


def choose(frozen, destination):
    destination.mkdir(exist_ok=False)
    totals=dict(menus_with_claims=0,menus_with_distinctions=0,prior_sites=0,retained_sites=0)
    with (frozen/"predictions.tsv").open() as lines, (frozen/"kinds.txt").open() as labels, \
            (destination/"predictions.tsv").open("w") as result, (destination/"kinds.txt").open("w") as kept:
        rows=zip(csv.reader(lines,delimiter="\t"),labels,strict=True)
        for key,menu in groupby(rows,lambda record:record[0][:2]):
            pairs=defaultdict(list)
            totals["menus_with_claims"]+=1
            for row,kind in menu:
                totals["prior_sites"]+=1
                if kind.strip()!="distinct":
                    continue
                left=tuple(map(int,row[2:5]))
                right=tuple(map(int,row[5:8]))
                require(left[0]==right[0] and sum(a!=b for a,b in zip(left,right))==1
                        and int(row[-1])>=0 and row[-2]!=row[-1], "invalid comparison")
                pairs[left,right].append(row)
            if not pairs:
                continue
            def rank(pair):
                # Maximize explicitly unequal target sites. Prefer the smallest
                # parameter perturbation, then preserve the prior menu order.
                distance=sum(abs(first-second) for first,second in zip(*pair))
                return len(pairs[pair]), -distance
            winner=max(pairs,key=rank)
            totals["menus_with_distinctions"]+=1
            totals["retained_sites"]+=len(pairs[winner])
            for row in pairs[winner]:
                print(*row,sep="\t",file=result)
                print("distinct",file=kept)
    totals["sources"]={file:digest(frozen/file) for file in ("predictions.tsv","kinds.txt")}
    (destination/"selection.json").write_text(json.dumps(totals,indent=2)+"\n")
    print(totals)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ("julia","gap","gap-root","capture","output"):
        parser.add_argument("--"+field,type=Path,required=True)
    args=parser.parse_args()
    classify(args,menu=True)
    choose(args.output,args.output/"selected")
