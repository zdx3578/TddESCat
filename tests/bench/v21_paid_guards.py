"""Join original, paid singleton deliveries to the generator actually committed at dispatch."""

from collections import Counter
from functools import lru_cache
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob
from scripts.v14_public_validation import audit_game
from scripts.v20_target_audit import require
from scripts.v21_generator_ledger import check_transition, logical_ledger, read_state
from scripts.v21_generator_lineage import active_lineage
from scripts.v21_guard_readers import verify_receipt
from tests.bench.v14_computation_process import canonical


def export(public, output):
    require(not output.exists(), "Refuse to overwrite a guard audit")
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    head = public / "learning/cognitive-current.json"
    pointer = head.read_bytes()
    groups, controls = {}, {}
    audited = audit_game(public, game, measure_costs=True, replay_groups=groups, control_links=controls)
    proof = audited["receipt_guards"]
    require(proof["adopted_calls"] and not audited["P46_unverified_questions"], "No verified guard evidence")

    @lru_cache(maxsize=24)
    def blob(ref):
        return public_blob(public, ref)

    def load(ref):
        return json.loads(blob(ref))

    by_event = {}
    raw = []
    for r in audited["receipt_hashes"]:
        ref, cmd = r["event"], r["command"]
        e = json.loads((public / "events" / (ref + ".json")).read_bytes())
        require(e["response_blob"] == r["response_sha256"] and e["event_id"] == ref,
                "Different receipt from guarded action")
        row = dict(event=e, after=load(e["response_blob"]))
        if e["action"]["id"]:
            check = json.loads((public / "checks" / (cmd + ".json")).read_bytes())
            decision = json.loads((public / "decisions" / (cmd + ".json")).read_bytes())
            row.update(check={k: check[k] for k in ("discovery_sources", "receipt_guard") if k in check},
                       isolated="isolated_probe" in decision)
        by_event[ref] = e
        raw.append(row)

    ref = json.loads(pointer)["manifest"]
    records, transactions, seen, ingestion = {}, [], set(), {}
    while ref:
        require(ref not in seen, "Circular guard epoch")
        seen.add(ref)
        epoch = load(ref)
        ref = epoch["parent"]
        record = (epoch.get("self_diagnosis") or {}).get("record")
        if record and record not in records:
            records[record] = load(record)
        if epoch["changes"]["phase"] == "source_semantics" and ref and load(ref)["changes"]["phase"] == "dispatch":
            parent = load(ref)
            before, _, _ = read_state(parent["graph"], blob)
            ledger, invalid, live = read_state(epoch["graph"], blob)
            event = epoch["event"]
            require(live and parent["event"] == by_event[event]["before_ref"] and before == ledger
                    and event not in ingestion, "Changed guard ingestion")
            ingestion[event] = dict(parent=ref, ledger=ledger, invalid=sorted(invalid))
        if not (ticket := epoch.get("generator_revision")):
            continue
        parent = load(ref)
        e = by_event[epoch["event"]]
        old, _, _ = read_state(parent["graph"], blob)
        new, invalid, live = read_state(epoch["graph"], blob)
        require(live and epoch["changes"]["phase"] == "settled" and epoch["sequence"] == e["sequence"]
                and parent["self_diagnosis"]["record"] == ticket["source"], "Unpaid generator update")
        check_transition(old, new, ticket, ticket["source"], e["event_id"], e["sequence"], invalid, load, groups, game)
        transactions.append(dict(before=old, after=new, ref=ticket["source"], event=e,
                                 invalid=sorted(invalid), results=ticket["results"], epoch=epoch["parent"]))
    transactions.reverse()
    ledger = {}
    for tx in transactions:
        require(ledger == tx["before"] and tx["ref"] in records, "Incomplete publication history")
        ledger = tx["after"]
    require(pointer == head.read_bytes(), "Capture changed during export")
    require(all(x["event"] in ingestion for x in proof["calls"]), "Missing paid guard dispatch")
    chain = dict(groups=groups, records=records, receipts=transactions, ingestion=ingestion)
    output.mkdir()
    for name, data in (("raw", raw), ("chain", chain), ("proof", proof), ("control", controls)):
        with (output / (name+".json")).open("x") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return dict(events=len(raw), payments=len(transactions), groups=len(groups), head=json.loads(pointer),
                calls=proof["adopted_calls"], disjoint=len(proof["disjoint_in_order"]))


def semantic(delivery):
    if delivery is None:
        return None
    fields = {"allocated", "elapsed_ns"}
    require(all(type(delivery[k]) is int and delivery[k] >= 0 for k in fields), "Invalid cost")
    return {k: v for k, v in delivery.items() if k not in fields}


def compare(raw, proof, computed, chain):
    original = {r["event"]["event_id"]: r for r in raw}
    active = {x["event"]: x for x in proof["calls"]}
    require(len(original) == len(raw) and len(active) == proof["adopted_calls"] == len(proof["calls"]),
            "Repeated receipt")
    load = chain["records"].__getitem__
    groups = chain["groups"]
    snapshots, ledger = {}, {}
    transactions = iter(chain["receipts"])
    tx = next(transactions, None)
    targets = {}
    for item in raw:
        e = item["event"]
        ref = e["event_id"]
        while tx and tx["event"]["sequence"] < e["sequence"]:
            require(tx["before"] == ledger and tx["event"] == original[tx["event"]["event_id"]]["event"],
                    "Changed generator prefix")
            ledger = tx["after"]
            tx = next(transactions, None)
        if "check" not in item or item["isolated"]:
            continue
        inputs = [s for s in item["check"].get("discovery_sources", []) if
                  s["material"]["family"] == "numeric_guard" and "receipt" in s["material"]]
        if not inputs:
            continue
        checkpoint = chain["ingestion"][ref]
        require(len(inputs) == 1 and checkpoint["ledger"] == ledger, "Guard read a different committed parent")
        targets[ref] = inputs[0]["definition"]
        snapshots[ref] = (logical_ledger(ledger), set(checkpoint["invalid"]))
    require([r["event"] for r in computed] == list(targets), "Missing or reordered guard including an unused reader")
    counters, seen = Counter(), set()
    for row in computed:
        event = row["event"]
        require(event in original and event not in seen and row["sequence"] == original[event]["event"]["sequence"],
                "Moved paid guard")
        seen.add(event)
        prior = original[event]["check"].get("receipt_guard")
        require(row["target"] == targets[event], "Replaced original question")
        trial = row["trial"]["delivered"]
        require(row["baseline"]["delivered"] is None and canonical(semantic(prior)) == canonical(semantic(trial))
                and (event in active) == bool(trial), "Guard differs from original input")
        if trial is None:
            require(not row["paired"] and not row["omit"] and row["restored"] is None, "Invented comparison")
            continue
        require(canonical(semantic(row["restored"]["delivered"])) == canonical(semantic(prior)),
                "Restoration lost an original guard or witness")
        record = active[event]
        require(row["target"] == trial["target"] and all(record[k] == v for k, v in prior.items())
                and record["used_at"] > record["sequence"], "Unverified guard adoption")
        require(len(row["omit"]) == len({v["uid"] for v in row["omit"]}) == 3
                and all(v["delivered"] is None for v in row["omit"]), "Broken withdrawal")
        ledger, withdrawn = snapshots[event]
        parent = active_lineage(ledger, withdrawn, load)
        needed = [parent["claims"][0], prior["reader"], prior["record"]]
        require([v["uid"] for v in row["omit"]] == needed, "Wrong ancestor revoked")
        e = original[event]["event"]
        q = dict(event=event, before=e["before_ref"], sequence=e["sequence"], rows=prior["rows"],
                 report=prior, target=targets[event], witness=prior["witness"])
        checked = verify_receipt(q, ledger, withdrawn, groups, load)
        require(canonical(record) == canonical(checked), "Changed independently paid result")
        for uid in needed:
            require(verify_receipt(dict(q, report=None), ledger, withdrawn | {uid}, groups, load) is None,
                    "Withheld evidence still active")
        counters["paid"] += 1
        counters["withdrawals"] += len(row["omit"])
        counters["original_rows"] += trial["rows"]
        counters["supplied"] += trial["supplied"]
        measures = row["paired"]
        require(all(type(m["round"]) is int and type(m["enabled"]) is bool for m in measures)
                and [(m["round"], m["enabled"]) for m in measures] ==
                [(n, flag) for n in range(1, 13) for flag in ((False, True) if n % 2 else (True, False))],
                "Changed timing order")
        for m in measures:
            key = "with_" if m["enabled"] else "without_"
            for k in ("elapsed_ns", "allocated"):
                require(type(m[k]) is int and m[k] >= 0, "Invalid measurement")
                counters[key+k] += m[k]
        counters["pairs"] += len(measures)//2
    require({r["event"]["event_id"] for r in raw if r.get("check", {}).get("receipt_guard")} == set(active)
            and set(active) <= seen and counters["original_rows"] == proof["original_rows"]
            and counters["supplied"] == proof["supplied"], "Lost a paid comparison")
    return counters


if __name__ == "__main__":
    import sys
    first, second = map(Path, sys.argv[1:])
    if first.is_file():
        print(json.dumps(compare(*[json.loads(p.read_bytes()) for p in
                                   (second/"raw.json", second/"proof.json", first, second/"chain.json")])))
    else:
        print(json.dumps(export(first, second)))
