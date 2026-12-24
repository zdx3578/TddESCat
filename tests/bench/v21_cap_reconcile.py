"""Reconcile package replays with native receipts per game, phase and endpoint."""
from collections import Counter, defaultdict
from pathlib import Path
import csv
import gzip
import hashlib
import json
import sys

from v21_cap_stream import require
from v21_cap_report import stage

FIELDS=("continuous","nonempty","exact_nonempty","exact","covered","hits","wrong","missed",
        "predicted","changed","phase_hits","phase_claims")


def read(file):
    return json.loads(file.read_bytes())


def actual(directory, name):
    capture = directory / name
    if name == "live":
        summary = read(capture / "summary.json")
        require(summary["worker_exit"] == 0 and summary["complete"] == 25, "live worker")
        evidence = {}
        for game in read(capture / "identity.json")["games"]:
            counts=Counter()
            with gzip.open(capture / (game+".jsonl.gz")) as events:
                for raw in events:
                    event=json.loads(raw)
                    value=event["value"]
                    if event["kind"]=="settlement" and value.get("continuous"):
                        counts.update({key:int(value[key]) for key in FIELDS if key in value})
                        counts["nonempty"]+=value["changed"]>0
                        counts["exact_nonempty"]+=value["changed"]>0 and value["exact"]
            evidence[game]={key:counts[key] for key in FIELDS}
        return evidence
    with gzip.open(capture/"prefixes.tsv.gz") as source:
        data=source.read()
    report=read(capture/"report.json")
    require(hashlib.sha256(data).hexdigest()==report["tables"]["prefixes.tsv"],"bad prefix table")
    rows=defaultdict(list)
    for row in csv.DictReader(data.decode().splitlines(),delimiter="\t"):
        if row["continuous"]=="1":
            rows[row["capture"]].append({key:int(value) for key,value in row.items() if key!="capture"})
    return {game:dict(Counter(stage(batch,"complete")),continuous=len(batch),
                      nonempty=sum(row["changed"]>0 for row in batch),
                      changed=sum(row["changed"] for row in batch)) for game,batch in rows.items()}


def verify(directory, source, name):
    expected=actual(directory,name)
    rows=list(map(json.loads,(source/(name+".jsonl")).read_text().splitlines()))
    total=rows.pop()
    require(total["games"]==len(rows)==len(expected)==25 and
            set(expected)=={row["game"] for row in rows},"wrong suite")
    require(total["total"]==7500 and all(row["checked"]==row["forecasts"]==300 for row in rows),"wrong length")
    for row in rows:
        for key in FIELDS:
            require(expected[row["game"]].get(key,0)==row["totals"][key],
                    f"{name} {row['game']} {key} discrepancy")
    for key in FIELDS:
        require(total["totals"][key]==sum(row["totals"][key] for row in rows), "totals disagree")
    for key in ("clicks","windows","resets","isolated","proposed_different","restored_active","restores"):
        rowkey="rebuilt" if key=="restores" else key
        require(total[key]==sum(row[rowkey] for row in rows), "counter mismatch "+key)
    if name=="live":
        require(not total["proposed_different"], "issued command disagreement")
    return total


if __name__=="__main__":
    directory, source=map(Path,sys.argv[1:3])
    names=sys.argv[3:] or ["first","second","third","live"]
    print(json.dumps({name:verify(directory,source,name) for name in names},indent=2))
