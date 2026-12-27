"""Audit fixed-step comparisons with paired seeds and replay to previous last checkpoints."""
from pathlib import Path
import json
from statistics import mean

HOME = Path(__file__).resolve().parent


def read(filename):
    return json.loads((HOME/filename).read_text())


def rows(filename):
    return [json.loads(line) for line in (HOME/filename).read_text().splitlines()]


def report():
    cases = read("replication.json")
    config = read("exposure.json")
    training = read("transformer_settings.json")
    expected = config["updates"]*training["context"]*training["blocks_per_batch"]
    seeds = cases["seeds"]
    result = {}
    for domain in cases["windows"]:
        records = rows("exposure_"+domain+".jsonl")
        paired = {(item["method"],item["size"],item["seed"]):item for item in records}
        assert len(paired)==len(records)==len(seeds)*len(config["arms"])
        arms = {}
        for method, size, rounds in config["arms"]:
            current = [paired[method,size,seed] for seed in seeds]
            for item in current:
                assert item["dataset"]==domain and item["rounds"]==rounds
                assert item["targets"]==expected and item["updates"]==config["updates"]
                assert item["extra_observed"]==(0 if method in ("dense","online") else 2*size)
                assert len(item["discovery"])==(0 if method=="dense" else 2)
                assert all(entry["functional_error"]<=1e-6 for entry in item["discovery"])
                assert len(item["sections"])==20 and item["cpu"]>0
                assert item["routing_bytes"]==dict(dense=0,literal=558).get(method,4662)
            arms[method+"_"+str(size)]=current
        put = {}
        for name, group in arms.items():
            wins = {}
            for key, other in arms.items():
                if key == name:
                    continue
                changes=[left["bits"]-right["bits"] for left,right in zip(group,other)]
                wins[key]=dict(better=sum(value<0 for value in changes), mean_change=mean(changes),
                        smallest_change=min(changes), largest_change=max(changes),
                        relative_cpu=mean(item["cpu"] for item in group)/mean(item["cpu"] for item in other)-1)
            put[name]=dict(bits=mean(item["bits"] for item in group), cpu=mean(item["cpu"] for item in group),
                    growth_cpu=mean(sum(step["cpu"] for step in item["discovery"]) for item in group),
                    comparisons=wins)
        replay=0
        for filename in ("replicate_", "online_"):
            for old in rows(filename+domain+".jsonl"):
                method = "dense" if old["method"]=="dense82" else old["method"]
                if old["size"]!=49152 or old["best_epoch"]!=5 or method=="shuffled":
                    continue
                current=paired[method,49152,old["seed"]]
                assert abs(current["bits"]-old["bits"])<1e-6
                replay+=1
        assert replay>0
        result[domain]=dict(runs=len(records), targets=expected, replayed_records=replay, arms=put)
    return result


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
