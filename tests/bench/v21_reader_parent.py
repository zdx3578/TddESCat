"""Compare methods, including every counterexample, after removing only the ancestor."""

from collections import Counter
import json
from pathlib import Path

from scripts.v20_target_audit import require
from scripts.v21_cover_readers import _answers, _derivation, _inputs, _program, _timed, verify_reader
from scripts.v21_generator_ledger import logical_ledger
from scripts.v21_generator_lineage import active_lineage, original
from tests.bench.v14_computation_process import canonical, digest


def verify(data, chain, raw):
    groups = chain["groups"]
    load = chain["records"].__getitem__
    training, held = ([tx for tx in chain["receipts"] if any(r.get("kind") == kind for r in tx["results"])]
                      for kind in ("reader", "reader_adoption"))
    require(len(training) == len(held) == 1, "Ambiguous parent study")
    tx, comparison = training[0], held[0]
    r, h = load(tx["ref"]), load(comparison["ref"])
    require(tx["ref"] == data["source"] and comparison["ref"] == data["check"]
            and r["source_sequence"] < tx["event"]["sequence"] < h["source_sequence"]
            < comparison["event"]["sequence"], "Wrong training or validation window")
    ledger = logical_ledger(tx["before"])
    invalid = set(tx["invalid"])
    live = active_lineage(ledger, invalid, load)
    removed = active_lineage(ledger, invalid | {data["removed"]}, load)
    require(live["claims"] and live["claims"][0] == data["removed"] and removed == original(),
            "Wrong parent withheld")
    offer = verify_reader(r, live, ledger, groups, invalid)
    require(offer["status"] == "proposed", "Missing offered reader")
    learned = {k: offer[k] for k in ("roots", "trials", "program")}
    base = dict(learned, program=_program(removed))
    if "derivation" in data["learned"] or "derivation" in offer:
        trace = _derivation(live, learned["program"], learned["trials"])
        learned["derivation"] = trace
        # A fresh universal deletion has just one feasible loss bit.
        # Inverting its extent visits the empty choice and that singleton.
        seed = [x for x in offer["trials"] if x["reader"]["kind"] == "all"]
        allowed = {j for j in range(4) if all(not t["feasible"][j] for t in seed if t["accepted"])}
        obligations = [{j for j in allowed if t["feasible"][j]} for t in seed if not t["accepted"]]
        require(obligations and all(v == obligations[0] and len(v) == 1 for v in obligations), "Bad deletion seed")
        base["derivation"] = dict(trace, inherited=False, source=base["program"]["body"]["rules"][0]["method"],
                                  inversions=1, work=1+len(obligations[0]))
    for key, arm in (("base", base), ("learned", learned), ("restored", base)):
        require(canonical(data[key]) == canonical(arm), "Changed trial, source or fold")
    costs = Counter()
    if "derivation" in learned:
        require("direct" in data, "Missing original search")
    for prefix, measures in [("", data["times"])] + ([("direct_", data["direct"])] if "direct" in data else []):
        require(len(measures) == 40, "Incomplete pairs")
        for i, t in enumerate(measures):
            active = (i % 4 in (1, 2))
            require(type(t["round"]) is int and t["enabled"] is active
                    and _timed(t) == dict(round=i//2+1, enabled=active), "Changed alternation")
            for name in ("allocated", "elapsed_ns"):
                costs[prefix+("learned_" if active else "base_")+name] += t[name]
    later = logical_ledger(comparison["before"])
    denied = set(comparison["invalid"])
    parent = active_lineage(later, denied, load)
    target = verify_reader(h, parent, later, groups, denied)
    require(parent == live and target["status"] == "verified" and target["claim"] == offer["id"],
            "Changed parent at validation")
    adopted = logical_ledger(comparison["after"])["fold/"+offer["id"]]
    require(adopted["record"] == data["check"] and adopted["sequence"] == comparison["event"]["sequence"],
            "Wrong adoption")

    def examine(row, source, extra):
        subject, m = source
        answers = _answers(m)
        expected = []
        for program in (None, base["program"], learned["program"], None):
            expected.append(dict(method=program["definition"] if program else None, answers=answers,
                                 supplied=1 if program else len(m["pairs"])))
        actual = dict(row, arms=[_timed(a) for a in row["arms"]])
        require(canonical(actual) == canonical(dict(extra, target=subject, proof=digest(m["proof"]), arms=expected)),
                "Different validation, root, solution or cost")

    source, = _inputs(h, groups, denied, later["reader/"+offer["id"]]["groups"], 1)
    examine(data["validation"], source, {})
    events = [entry for entry in raw if entry.get("check", {}).get("receipt_guard")]
    require(events and len(events) == len(data["after"]), "Missing an actual consumer")
    for item, row in zip(events, data["after"]):
        e = item["event"]
        ref = e["event_id"]
        receipt = item["check"]["receipt_guard"]
        before = chain["ingestion"][ref]
        require(e["sequence"] > adopted["sequence"] and receipt["reader"] == learned["program"]["definition"]
                and logical_ledger(before["ledger"])["fold/"+offer["id"]] == adopted, "Changed paid reader")
        sources = [s for s in item["check"]["discovery_sources"] if s["definition"] == receipt["target"]]
        require(len(sources) == 1, "Missing consumer")
        source, = _inputs({"interventions": [{"discovery": {"sources": sources}}]},
                          groups, set(before["invalid"]), adopted["groups"], 1)
        examine(row, source, dict(event=ref, sequence=e["sequence"]))
    return dict(costs, equivalent=True, training=len(offer["roots"]), observations=len(offer["trials"]),
                successors=len(events), heldout=target["target"]["id"])


if __name__ == "__main__":
    import sys
    study, folder = map(Path, sys.argv[1:])
    print(json.dumps(verify(*(json.loads(p.read_bytes()) for p in (study, folder/"chain.json", folder/"raw.json")))))
