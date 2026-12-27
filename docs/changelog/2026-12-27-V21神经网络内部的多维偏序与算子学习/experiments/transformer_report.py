"""Summarize paired same-data/pretraining tests from the four raw logs."""
from pathlib import Path
from itertools import product
from statistics import mean
import json

HOME = Path(__file__).parent


def report():
    config = json.loads((HOME/'transformer_settings.json').read_text())
    scores = {}
    for file in sorted(HOME.glob('transformer_part_*.jsonl')):
        for line in file.read_text().splitlines():
            row = json.loads(line)
            key = row["size"],row["method"],row["seed"]
            assert key not in scores
            scores[key] = row
    methods = config["variants"]+config["refined_variants"]
    seeds = config["seeds"]
    assert set(scores) == set(product(config["train_targets"],methods,seeds))
    result = dict(runs=len(scores),total_fit_seconds=sum(row["fit_seconds"] for row in scores.values()))
    result["worst_growth_change"]=max(event["unchanged_error"] for row in scores.values() for event in row["growth"])
    assert result["worst_growth_change"]<1e-6
    width = config["width"]
    active = ("random","permuted","gradient","nonlinear","nonlinear_permuted")
    for size in config["train_targets"]:
        for seed in seeds:
            # identical training state and held score before the first expansion
            assert len({scores[size,method,seed]["epochs"][0]["validation_bits"] for method in (*active,"narrow")})==1
        result[size]={}
        for method in methods:
            group=[scores[size,method,seed] for seed in seeds]
            metrics={key:mean(row[key] for row in group) for key in (
                "bits","validation_bits","fit_seconds","cpu_fit_seconds","training_seconds",
                "growth_seconds","score_seconds","params")}
            metrics["bits_by_seed"]=[row["bits"] for row in group]
            metrics["beats_dense_seeds"]=sum(row["bits"]<scores[size,"dense",row["seed"]]["bits"] for row in group)
            metrics["validation_curve"]=[mean(epoch["validation_bits"] for epoch in paired)
                                         for paired in zip(*(row["epochs"] for row in group),strict=True)]
            # Matrix MACs in the core training passes only. Causal masks still pay for square score arrays.
            metrics["training_core_macs"]=3*size*sum(
                4*width*width+2*config["context"]*width+2*width*epoch["units"]+width*config["vocabulary"]
                for epoch in group[0]["epochs"])
            if method in active:
                events=[event for row in group for event in row["growth"]]
                metrics["independent_gradient_norm"]=mean(event["independent_gradient_norm"] for event in events)
                if method.startswith("nonlinear"):
                    metrics["mean_second_order_units"]=mean(event["second_order_count"] for event in events)
                    metrics["mean_positive_units"]=mean(event["positive_count"] for event in events)
            result[size][method]=metrics
    return result


if __name__=="__main__":
    print(json.dumps(report(),indent=2))
