"""Verify paired runs and summarize the checked-in experiment logs. Standard library only."""
from pathlib import Path
import json
import statistics


def load(name):
    rows = (Path(__file__).parent/(name+".jsonl")).read_text().splitlines()
    return [json.loads(row) for row in rows]


def scores(rows):
    return statistics.mean(row["bits"] for row in rows)


def wins(first, second):
    def means(records):
        return [statistics.mean(group) for group in zip(*(row["blocks"] for row in records),strict=True)]
    return sum(left<right for left,right in zip(means(first),means(second),strict=True))


def report():
    output = {}
    counts = {"training":49,"additional":36,"timing":18,"gates":30,
              "matched":27,"projection":27,"curve":36,"growth":24}
    records = {name: load(name) for name in counts}
    assert all(len(rows)==counts[name] for name,rows in records.items())
    for name,results in records.items():
        output[name] = {}
        if name == "timing":
            for batch in sorted(set(row["batch"] for row in results)):
                groups = {engine: sorted([row for row in results if row["batch"]==batch and row["engine"]==engine],
                                         key=lambda row:row["seed"]) for engine in ["direct","grouped"]}
                direct,grouped = groups["direct"],groups["grouped"]
                assert [row["seed"] for row in direct] == [row["seed"] for row in grouped] == [202,919,1709]
                assert all(left["epoch"]==right["epoch"] for left,right in zip(direct,grouped))
                times = {engine:statistics.median(row["all_seconds"] for row in rows) for engine,rows in groups.items()}
                delta = max(abs(left["bits"]-right["bits"]) for left,right in zip(direct,grouped))
                assert delta<1e-6
                output[name][batch] = dict(median_seconds=times,ratio=times["direct"]/times["grouped"],max_bits_diff=delta)
            continue
        pairs = sorted({(row["examples"],row["mode"]) for row in results if "mode" in row})
        for count,mode in pairs:
            rows = [row for row in results if row.get("examples")==count and row["mode"]==mode]
            if mode!="counts":
                assert sorted(row["seed"] for row in rows)==[202,919,1709]
            values = dict(bits=scores(rows))
            if name=="matched":
                assert all(row["stored_bytes"]<=row["allowed_bytes"] for row in rows)
            if name=="curve":
                chain = [row for row in results if row["examples"]==262144 and row["mode"]=="chain"]
                same = [row for row in results if row["examples"]==count and row["mode"]=="chain"]
                values.update(blocks_won_full= wins(rows,chain),blocks_won_same=wins(rows,same),
                              mean_fit_seconds=statistics.mean(row["fit_seconds"] for row in rows),
                              payload_bytes=rows[0]["bytes"],bits_by_seed=[row["bits"] for row in rows])
            if name=="growth":
                assert all(sum(row["selected"].values())==1024 for row in rows)
                assert all(row["parameters"]==76928 for row in rows)
            output[name].setdefault(count,{})[mode] = values
    for row in records["projection"]:
        if row["mode"]=="chain":
            peer, = [other for other in records["matched"] if (other["examples"],other["seed"],other["mode"])==
                     (row["examples"],row["seed"],row["mode"])]
            assert peer["bits"]==row["bits"]
    return output


if __name__ == "__main__":
    print(json.dumps(report(),indent=2))
