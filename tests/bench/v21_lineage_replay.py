"""Use a separate verifier on committed rows, both revisions and a transitive withdrawal."""
import json
from copy import deepcopy
from pathlib import Path
import sys

from scripts.v19_discovery import checked_transfers, window_generator
from scripts.v21_cover_revisions import checked_revision_window
from scripts.v21_generator_ledger import check_transition, logical_ledger
from scripts.v21_generator_lineage import active_lineage, verify_transfer
from scripts.v21_method_pairs import checked_pairs
from tests.bench.v14_computation_process import digest


def verify(suite):
    records = suite["records"]
    groups = suite["groups"]
    done, ledger = {}, {}
    load = records.__getitem__
    for tx in suite["receipts"]:
        event, ref, before, after = tx["event"], tx["ref"], tx["before"], tx["after"]
        invalid = set(tx["invalid"])
        if ledger != before:
            raise ValueError("Detached generator ledger")
        record = load(ref)
        if ref not in done:
            d = record["discovery"]
            state = logical_ledger(before)
            parent = active_lineage(state, invalid, load)
            checked_revision_window(record, groups, done)
            verify_transfer(record, parent, state, groups, invalid, load)
            checked_transfers(record["preservation_problems"], d["methods"], [], 5, generator=window_generator(d))
            for task, audit in zip(record["preservation_problems"], d["methods"], strict=True):
                checked_pairs(task, audit["audit"])
            done[ref] = record
        receipt = dict(version=1, event=event["event_id"], source=ref, results=tx["results"],
                       before=digest(before), after=digest(after))
        check_transition(before, after, receipt, ref, event["event_id"], event["sequence"], invalid,
                         load, groups, "scope")
        ledger = after
    return dict(windows=len(done), commits=len(suite["receipts"]))


def mutate(suite):
    def change(n, path, value):
        case = deepcopy(suite)
        row = case["records"][f"w{n}"]["discovery"]
        for key in path[:-1]:
            row = row[key]
        row[path[-1]] = value
        return case

    # Preserve the proof body, but place the second draft before the
    # first adoption. Its parent did not exist at the stated cutoff.
    case = deepcopy(suite)
    case["records"]["w3"]["source_sequence"] = case["receipts"][1]["event"]["sequence"] - 1
    yield case
    for n in (2, 4):
        prefix = ["generator", "transfer"]
        proof = suite["records"][f"w{n}"]
        trial = proof["discovery"]["generator"]["transfer"]
        for own_output in (f"w{n}", suite["receipts"][n-1]["event"]["event_id"]):
            yield change(n, prefix+["target", "reads"], trial["target"]["reads"] + [own_output])
        case = deepcopy(suite)
        case["records"][f"w{n}"]["source_sequence"] = trial["claim"]["sequence"]
        yield case
        for k in ("sources", "groups", "reads"):
            yield change(n, prefix+["target", k], [])
        for i in range(3):
            for k, v in [("supplied", 0), ("allocated", -1), ("generator", "forged")]:
                yield change(n, prefix+["arms", i, k], v)
        yield change(n, prefix+["arms", 1, "call", "recovery"], [1])
        yield change(n, prefix+["status"], "no_reduction")
    for n in (3, 5):
        yield change(n, ["generator", "active", "claims"], [])
        yield change(n, ["generator", "parent"], "stale")
        yield change(n, ["methods", 0, "audit", "execution", "generator", "body", "solver"], "original")
    for i, tx in enumerate(suite["receipts"]):
        case = deepcopy(suite)
        case["receipts"][i]["after"]["cursor"] = "stale"
        yield case


if __name__ == "__main__":
    suite = json.loads(Path(sys.argv[1]).read_bytes())
    result = verify(suite)
    rejected = 0
    for variant in mutate(suite):
        try:
            verify(variant)
        except (KeyError, TypeError, ValueError, IndexError):
            rejected += 1
        else:
            raise AssertionError(f"Accepted mutation {rejected}")
    print(json.dumps(dict(result, rejected=rejected)))
