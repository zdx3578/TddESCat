"""One-process, single-BLAS-thread cross-domain causal Transformer comparison.
Original fit_seconds and score_seconds are wall times. cpu_fit_seconds and
cpu_score_seconds measure process time for training and scoring respectively.
"""
import json
import sys
import time
from hashlib import sha256
from pathlib import Path
from types import FunctionType

import numpy as np
from threadpoolctl import threadpool_limits

import frontier
import operator_train
import transformer_train

HOME = Path(__file__).resolve().parent


def settings(filename):
    return json.loads((HOME / filename).read_text())


def timed(original, args, repeats):
    # Keep the original timing boundaries. Both trainers call perf_counter
    # twice for each final scoring pass. Mirror those exact calls on the CPU
    # clock without mutating either module, and verify the wall median.
    clocks = []

    def clock():
        wall = time.perf_counter()
        clocks.append((wall, time.process_time()))
        return wall

    data = dict(original.__globals__, perf_counter=clock)
    trainer = FunctionType(original.__code__, data, original.__name__,
                           original.__defaults__, original.__closure__)
    result = trainer(*args)
    stamps = np.asarray(clocks[-2*repeats:])
    durations = stamps[1::2] - stamps[::2]
    wall, cpu = np.median(durations, axis=0)
    assert abs(wall-result["score_seconds"]) < 1.e-8 and min(cpu,wall)>0
    result["cpu_score_seconds"] = float(cpu)
    result["cpu_score_passes"] = durations[:,1].tolist()
    return result


def run(domain, data, method, seed, run_options, model):
    size = run_options["targets"]
    conf = dict(model)
    if method in ("dense", "dense82"):
        if method=="dense82":
            conf["initial_units"] = run_options["matched_dense_initial_units"]
        result = timed(transformer_train.experiment, (data,size,seed,"dense",conf),
                       conf["test_repeats"])
        result["routing_bytes"] = 0
        result["method"] = method
    else:
        assert method in ("individual","checked")
        result = timed(operator_train.fit, (data,size,seed,method,conf,operator_train.OPTIONS),
                       conf["test_repeats"])
    result["dataset"] = domain
    result["valid_targets"] = len(transformer_train.blocks(data[slice(*conf["validation"])],conf))*conf["context"]
    result["payload_bytes"] = 4*result["params"]+result["routing_bytes"]
    expected = len(transformer_train.blocks(data[slice(*conf["test"])],conf))*conf["context"]
    assert result["test_targets"]==expected and np.isfinite(result["bits"])
    assert result["best_epoch"]>max(conf["after_epochs"])
    assert abs(result["validation_bits"]-min(item.get("validation_bits",item.get("valid"))
        for item in result["epochs"][max(conf["after_epochs"]):])) < 1.e-8
    return result


def main(folder):
    options = settings("crossdomain.json")
    source = settings(options["manifest"])
    induction = settings(options["induction"])
    model = dict(transformer_train.CONFIG, vocabulary=options["vocabulary"])
    assert model["width"]==32 and model["initial_units"]==32 and model["vocabulary"]==256
    assert model["new_units"]*len(model["after_epochs"])==32 and model["epochs"]==5
    assert model["context"]==32 and options["targets"]%model["context"]==0
    assert operator_train.OPTIONS["leaves"]==32
    assert frontier.compile_kernel(model["width"]).gradient_width==model["width"]
    for index,domain in enumerate(options["domains"]):
        document = source[domain]
        raw = (folder/document["filename"]).read_bytes()
        assert sha256(raw).hexdigest()==document["sha256"] and len(raw)==document["bytes"]
        data = np.frombuffer(raw, dtype=np.uint8)
        assert not np.any(data==0)
        conf = dict(model, sha256=document["sha256"], **induction["intervals"][domain])
        start,end = conf["validation"]
        first,last = conf["test"]
        assert options["targets"]+1<=start<end<=first<last<=len(data)
        for seed in options["seeds"]:
            payloads = {}
            order = np.random.default_rng(seed+index).permutation(options["methods"])
            for method in order.tolist():
                result = run(domain,data,method,seed,options,conf)
                payloads[method] = result["payload_bytes"]
                print(json.dumps(result,allow_nan=False,separators=(",",":")),flush=True)
            assert payloads["individual"]==payloads["checked"]
            assert abs(payloads["dense82"]-payloads["checked"])<4*(2*conf["width"]+1)


def audit():
    """Reconstruct paired comparisons without rerunning the fits or needing the corpora."""
    options = settings("crossdomain.json")
    records = [json.loads(row) for row in (HOME/"crossdomain.jsonl").read_text().splitlines()]
    by_run = {(row["dataset"],row["seed"],row["method"]):row for row in records}
    expected = {(domain,seed,method) for domain in options["domains"]
                for seed in options["seeds"] for method in options["methods"]}
    assert len(records)==len(by_run) and set(by_run)==expected
    result = {}
    for domain in options["domains"]:
        table = {}
        checked = [by_run[domain,seed,"checked"] for seed in options["seeds"]]
        for method in options["methods"]:
            series = [by_run[domain,seed,method] for seed in options["seeds"]]
            for row,reference in zip(series,checked,strict=True):
                assert row["size"]==options["targets"]
                assert row["test_targets"]==reference["test_targets"]
                assert row["valid_targets"]==reference["valid_targets"]
                assert row["cpu_score_seconds"]==np.median(row["cpu_score_passes"])
                assert all(value>0 for value in row["cpu_score_passes"])
                assert len(row["epochs"])==transformer_train.CONFIG["epochs"]
                if method in ("individual","checked"):
                    assert len(row["growth"])==2
                    assert all(event["functional_error"]<=1e-6 for event in row["growth"])
                    assert row["epochs"][0]["valid"]==reference["epochs"][0]["valid"]
                if method=="dense82":
                    assert abs(row["payload_bytes"]-reference["payload_bytes"])==18
            summary = dict(mean_bits=float(np.mean([row["bits"] for row in series])),
                by_seed=[row["bits"] for row in series],
                seeds_checked_better=sum(ref["bits"]<row["bits"] for row,ref in zip(series,checked)),
                process_fit_median=float(np.median([row["cpu_fit_seconds"] for row in series])),
                process_score_median=float(np.median([row["cpu_score_seconds"] for row in series])),
                test_targets=series[0]["test_targets"],payload_bytes=series[0]["payload_bytes"])
            if method in ("individual","checked"):
                summary.update(mean_disabled=float(np.mean([row["disabled"] for row in series])),
                    multi_splits=sum(event["multi_value_splits"] for row in series for event in row["growth"]),
                    use_previous=sum(row["growth"][1]["split_columns"][-1] for row in series),
                    incomparable_count=sum(row["growth"][1]["relation"]["incomparable"] for row in series))
            table[method] = summary
        result[domain] = table
    return result


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Enable assertions")
    with threadpool_limits(limits=1):
        if sys.argv[1:]==["--audit"]:
            print(json.dumps(audit(),indent=2))
        else:
            main(Path(sys.argv[1]) if len(sys.argv)>1 else HOME)
