"""Audit one-step last-layer growth and compare matched seeds."""
from pathlib import Path
from statistics import mean
import json

HOME = Path(__file__).parent


def report():
    config = json.loads((HOME/'transformer_operator.json').read_text())
    seeds = [config["seed"],*config["additional_seeds"]]
    methods = ["initial",*config["variants"]]
    values = {method:[] for method in methods}
    for seed in seeds:
        filename = "transformer_operator.jsonl" if seed == seeds[0] else f"transformer_operator_{seed}.jsonl"
        rows = [json.loads(line) for line in (HOME/filename).read_text().splitlines()]
        assert rows[0]["initial_params"] == 110063616 and rows[0]["context"]==2048
        assert rows[1]["phase"]=="cached_input"
        assert [row["kind"] for row in rows[2:]]==config["variants"]
        values["initial"].append(rows[1])
        for row in rows[2:]:
            assert row["params"]==110100480 and row["units"]==2048
            assert row["zero_output_change"]<1e-5 and row["active_error"]<1e-5
            assert row["gradient_norm"]>0 and row["correction_norm"]>0
            assert abs(row["relative_state_change"]["training"]-config["relative_update"])<1e-5
            values[row["kind"]].append(row)
    by_method={}
    for method,group in values.items():
        metrics={key:mean(row["bits"][key] for row in group) for key in ("training","validation","test")}
        metrics["test_by_seed"]=[row["bits"]["test"] for row in group]
        metrics["learned_wins_test"]=sum(learned["bits"]["test"]<row["bits"]["test"]
                                         for row,learned in zip(group,values["learned"],strict=True))
        metrics["learned_wins_validation"]=sum(learned["bits"]["validation"]<row["bits"]["validation"]
                                               for row,learned in zip(group,values["learned"],strict=True))
        if method!="initial":
            metrics["mean_test_relative_shift"]=mean(row["relative_state_change"]["test"] for row in group)
            metrics["mean_proposal_seconds"]=mean(row["proposal_seconds"] for row in group)
            metrics["mean_gradient_norm"]=mean(row["gradient_norm"] for row in group)
        by_method[method]=metrics
    events=[row for kind in config["variants"] for row in values[kind]]
    return dict(seeds=seeds,zero_max=max(row["zero_output_change"] for row in events),
                decomposition_max=max(row["active_error"] for row in events),by_method=by_method)


if __name__=="__main__":
    print(json.dumps(report(),indent=2))
