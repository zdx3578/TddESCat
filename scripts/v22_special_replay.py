"""Recheck native specialist fixtures offline. Never issue a command or import a learning state."""
import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from scripts.v22_health import require
from scripts.v22_special_audit import compare_slots, literals, preimages, role_cells
from tests.bench.v14_program_process import exact_literal_counts


def diagram(record):
    frames, queries, results = {}, {}, []
    for item in record["examples"]:
        x, proof = item["x"], item["proof"]
        contract = dict(producer=item["id"], scope=item["scope"], roles=[dict(family=item["family"], port=[[x, 2, 4]])])
        frames[item["ref"]] = before = [[0]*8 for _ in range(8)]
        before[2][x] = item["color"]
        row = role_cells(contract, before, frames[proof["proved_at"]], proof)
        require(row["expected"] is proof["value"]["entailed"] and row["verified_inputs"], "50 assignment disagrees")
        require(proof["reused"] == (row["physical"] in queries), "50 changed physical query")
        queries[row["physical"]] = row["elapsed_ns"]
        results.append(dict(ref=item["ref"], source=proof["proved_at"], **row))
    frame = [[8]*12 for _ in range(5)]
    frame[2][2:10] = [11]*4+[6]*4
    for item in record["meters"]:
        proof = item["proof"]
        row = role_cells(item["contract"], frame, frame, proof)
        require(row["expected"] is proof["value"]["entailed"], "50 wrong reading")
        for operation in [row, *([row["measurement"]] if "measurement" in row else [])]:
            queries[operation["physical"]] = operation["elapsed_ns"]
        results.append(dict(ref=proof["receipt"], **row))
    models = record["models"]
    bits = record["bits"]
    distinct = list(dict.fromkeys(bits))
    operations, slots, checks = 0, 0, 0
    for row in record["batches"]:
        order = row["order"]
        truth = [list(x) in models for x in product((0, 1), repeat=len(order))]
        require(truth == row["truth"], "50 assignment order changed truth")
        rows = [tuple(bool(m[i]) for i in order) for m in models]
        expected = exact_literal_counts(order, set(rows), {rows[0]}, distinct, "natural_count", [])
        require(compare_slots(expected, row["raw"])["exact"], "51 kernel batch mismatch")
        restored = dict(expected, literals=[expected["literals"][distinct.index(bit)] for bit in bits])
        require(compare_slots(restored, row["answer"])["exact"], "51 slot restoration mismatch")
        operations += len(distinct)
        checks += len(truth)
        slots += len(bits)
    return dict(roles=results, physical=len(queries), evaluation_ns=sum(queries.values()), assignments=checks,
                batches=len(record["batches"]), unique_per_batch_total=operations, restored_slots=slots)


def counting(record, failures):
    args = record["event"], record["before"], record["response"]
    _, rows = literals(*args, record["dispatch"], dict(question_settlement=record["settled"]))
    variants = {k: literals(*args, dict(task_arbitration=arb), {})[1] for k, arb in failures.items()}
    require(rows and all(r["delivered"] for r in rows) and variants and
            all(not r["delivered"] and not r["readers"] for v in variants.values() for r in v),
            "51 wrong payment on a failed batch")
    return dict(success=rows, rejected=variants)


def probability(record):
    q = next(p for p in record["probes"] if p["preimage"]["quantifier"] == "probability")
    event, action = record["event"], record["candidate"]["action"]
    records = {b["event"]["event_id"]: (b["event"], b["response"]) for b in record["records"]}
    goals = [o["goal"] for o in record["probes"] if o["preimage"]["quantifier"] == "guaranteed"]
    alt = dict(definition=q["goal"]["preparation"]["risk"]["parent"], risk_reader=q["goal"]["definition"],
               action=action, reads=q["preimage"]["reads"], operation=q["operation"])
    decision = dict(task_arbitration=dict(candidates=record["offers"]), candidates=[record["candidate"]],
                    goal_producers=dict(goals=goals, before_ref=event["before_ref"], alternatives=[alt]),
                    goal_probability_version=1)
    distribution = q["preimage"]["preimage"]["distribution"]
    visits = {distribution["context"]: [k for k, (e, _) in records.items() if e["action"] == action]}
    _, rows = preimages(event, records[event["before_ref"]][1], {}, decision, {},
                        dict(event_reads=q["preimage"]["reads"]), records.__getitem__, visits, record["groups"])
    return dict(offers=rows, aliases=len(distribution["aliases"]), outcomes=len(distribution["partition"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("kernel", "design", "failure", "goal"):
        parser.add_argument(key, type=Path)
    files = {k: path.read_bytes() for k, path in vars(parser.parse_args()).items()}
    results = {"50": diagram(json.loads(files["kernel"])),
               "51": counting(json.loads(files["design"]), json.loads(files["failure"])),
               "54": probability(json.loads(files["goal"]))}
    print(json.dumps(dict(kind="offline_fixture", inputs={k: sha256(v).hexdigest() for k, v in files.items()},
                          tasks=results), ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
