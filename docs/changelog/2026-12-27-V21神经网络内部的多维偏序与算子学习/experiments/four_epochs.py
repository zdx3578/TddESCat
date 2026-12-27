"""Four epochs at both data quantities, independent of checkpoint validation."""
from time import perf_counter
import sys
import json
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits
import exposure
import frontier
import neural_train
import transformer_train

HERE = Path(__file__).parent
SPEC = neural_train.read("four_epochs.json")


def train(domain):
    spec = SPEC["windows"][domain]
    start = spec["start"]
    data = neural_train.corpus(domain,neural_train.read("induction_settings.json"))[start:]
    config = dict(transformer_train.CONFIG, vocabulary=128 if domain=="shakespeare" else 256,
                  test=[point-start for point in spec["test"]], control_units=SPEC["control_units"])
    assert 0 not in data and data.max()<config["vocabulary"]
    assert max(pair[1] for pair in SPEC["arms"])+1 < config["test"][0] < config["test"][1] <= len(data)
    now = perf_counter()
    frontier.compile_kernel(config["width"])
    compile_seconds = perf_counter()-now
    for seed in SPEC["seeds"]:
        for index in np.random.default_rng(seed+start).permutation(len(SPEC["arms"])):
            method, size = SPEC["arms"][index]
            updates = size*SPEC["epochs"]//(config["context"]*config["blocks_per_batch"])
            result = exposure.run(data, dict(config,updates=updates), seed, method, size, SPEC["epochs"])
            result.update(dataset=domain, compile_seconds=compile_seconds)
            print(json.dumps(result,separators=(",",":")),flush=True)


def audit():
    from statistics import mean
    report = {}
    for domain in SPEC["windows"]:
        records = [json.loads(line) for line in (HERE/("four_epochs_"+domain+".jsonl")).read_text().splitlines()]
        pairs = {(record["seed"],record["method"],record["size"]):record for record in records}
        assert len(pairs)==len(records)==len(SPEC["arms"])*len(SPEC["seeds"])
        result = {}
        for method,size in SPEC["arms"]:
            rows = [pairs[seed,method,size] for seed in SPEC["seeds"]]
            for entry in rows:
                assert entry["dataset"]==domain and entry["rounds"]==4 and entry["extra_observed"]==0
                assert entry["updates"]*1024==entry["targets"]==size*4 and np.isfinite(entry["bits"])
                assert len(entry["discovery"])==(2 if method=="online" else 0)
                assert all(group["functional_error"]<=1e-6 for group in entry["discovery"])
                assert 4*entry["parameters"]+entry["routing_bytes"] in ((74550,74568) if domain=="shakespeare" else (107318,107336))
            result[method+"_"+str(size)] = dict(bits=mean(row["bits"] for row in rows),
                cpu=mean(row["cpu"] for row in rows), seconds=mean(row["seconds"] for row in rows))
        short, long = (pair[1] for pair in SPEC["arms"][1:])
        new, base = result["online_"+str(short)], result["dense_"+str(long)]
        wins = []
        for seed in SPEC["seeds"]:
            matched = pairs[seed,"online",short],pairs[seed,"dense",long]
            wins.append(tuple(matched[0][key]<matched[1][key] for key in ("bits","cpu")))
        result["paired"] = dict(loss_wins=sum(item[0] for item in wins), cpu_wins=sum(item[1] for item in wins),
                both=sum(all(item) for item in wins), relative_cpu=new["cpu"]/base["cpu"]-1,
                relative_wall=new["seconds"]/base["seconds"]-1)
        report[domain] = result
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    if sys.argv[1]=="--audit":
        audit()
    else:
        with threadpool_limits(limits=1):
            train(sys.argv[1])
