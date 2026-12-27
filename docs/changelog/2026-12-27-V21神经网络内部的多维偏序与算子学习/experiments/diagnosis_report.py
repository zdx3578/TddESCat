"""Aggregate diagnosis.jsonl with matching-epoch checks and loss decomposition."""
import json
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent


def compile_report(rows):
    settings = json.loads((HERE/"settings.json").read_text())
    growth = json.loads((HERE/"growth.json").read_text())
    assert [row["seed"] for row in rows]==settings["seeds"]
    assert all(row["examples"]==max(growth["sizes"]) for row in rows)
    methods = rows[0]["audit"]
    segments = rows[0]["evaluation"]
    validation, audits, tests = {}, {}, {}
    for mode in methods:
        best_epochs = [row["validation"][mode]["best_epoch"] for row in rows]
        validation[mode] = dict(best_epoch=best_epochs,
            bits=statistics.mean(min(row["validation"][mode]["validation"]) for row in rows))
        numbers = {}
        for field in methods[mode][0]:
            numbers[field] = statistics.mean(sum(item[field] for item in row["audit"][mode]) for row in rows)
        assert numbers["chosen"]==1024
        assert abs(numbers["top_raw_rule_absent"]-numbers["top_raw_pooled"]-
                   numbers["top_raw_uncovered"]-numbers["top_raw_unique_via_coarse"]) < 1e-8
        if numbers["merged_literal_energy"]:
            numbers["merged_energy_lost_fraction"] = 1 - numbers["merged_shared_energy"]/numbers["merged_literal_energy"]
        audits[mode] = numbers
    for mode in ("multidimensional","permuted"):
        assert validation[mode]["best_epoch"]==validation["raw_gradient"]["best_epoch"]

    for segment in segments:
        entries = [row["evaluation"][segment] for row in rows]
        targets = entries[0]["targets"]
        assert all(entry["targets"]==targets for entry in entries)
        cases = {name:{field:statistics.mean(entry["cases"][name][field] for entry in entries)
                       for field in ("count","delta_per_all")} for name in entries[0]["cases"]}
        assert abs(sum(info["count"] for info in cases.values())-targets)<1e-8
        bits = {mode:statistics.mean(entry["bits"][mode] for entry in entries) for mode in entries[0]["bits"]}
        assert abs(sum(info["delta_per_all"] for info in cases.values())-
                   (bits["multidimensional"]-bits["raw_gradient"]))<1e-6
        tests[segment] = dict(targets=targets,bits=bits,cases=cases,
                mean_unseen_extension_targets=statistics.mean(entry["cross_support_targets"] for entry in entries))

    extra_count = sum(info["targets"] for segment,info in tests.items() if segment!="growth")
    historical = {}
    for mode in tests["growth"]["bits"]:
        by_seed = [sum(info["bits"][mode]*info["targets"] for segment,info in row["evaluation"].items()
                       if segment!="growth")/extra_count for row in rows]
        historical[mode] = dict(bits_by_seed=by_seed,bits=statistics.mean(by_seed))
    return dict(validation=validation,training_audits=audits,segments=tests,
                other_five_target_count=extra_count,other_five=historical)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions must be enabled")
    records = [json.loads(line) for line in (HERE/"diagnosis.jsonl").read_text().splitlines()]
    print(json.dumps(compile_report(records),indent=2))
