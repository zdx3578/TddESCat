"""Collapse repeated invocations only after matching the exact program and member."""
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require
from tests.bench.v22_ordered_query import bind
from tests.bench.v22_reproof_native import REPROOF
from tests.bench.v22_source_reproof import REPORT, SEAL, replay
from tests.bench.v22_transfer_source_rule import CHOSEN


def correction_evidence(refutations, programs, usages):
    totals = Counter()
    changed = set()
    visited = set()
    for row in refutations:
        key = row["reader"], row["member"], row["when"]
        require(key not in visited, "repeated parent contradiction")
        visited.add(key)
        if not row.get("repaired"):
            totals["deferred"] += 1
            continue
        reader = row["repaired"]
        changed.add(reader)
        calls = usages.get((reader, row["member"]), [])
        require(row["when"] <= row["active_at"] and all(time > row["active_at"] for time, _ in calls),
                "non-independent test")
        resolved = [k for _, k in calls if k != "unknown"]
        outcome = resolved[0] if resolved else "only_unknown" if calls else "no_call"
        totals["first_"+outcome] += 1
        totals[programs[reader]+"_"+outcome] += 1
        if row["first"]:
            totals["initial_"+outcome] += 1
    totals["programs"] = len(changed)
    totals["rejected"] = len(visited)
    return totals


def phases(records):
    totals = defaultdict(Counter)
    for game, experiment in records.items():
        if game == "source":
            continue
        for label, cost in experiment["cost"].items():
            name, _ = label.split("/")
            totals[name].update(cost)
    return totals


def count(root, game, identity, archive, independent):
    counts = archive["counts"]
    paid, all_third, origins = defaultdict(list), Counter(), {}
    stream = replay(root, game, identity)
    next(stream)
    for _, _, _ in stream:
        args, row, _ = next(stream)
        for r in row["closed"]["paid"]["repairs"]:
            require(r["id"] not in origins, "reader resurfaced")
            origins[r["id"]] = r["origin"]
        for u in row["closed"]["paid"]["uses"]:
            for member in u["members"]:
                paid[u["id"], member].append((args[0], u["status"]))
    first = {}
    for example in archive["examples"]:
        if example["kind"] != "third":
            continue
        n = example["member"]
        require((example["sequence"], example["status"]) in paid[example["id"], n], "misassigned use")
        if example["status"] == "unknown":
            all_third["unknown"] += 1
            continue
        require(example["first_origin"] > 20 and example["generated"] < example["sequence"]
                and example["event"] == example["group"], "overlapping donor")
        first.setdefault(example["status"], example)
        all_third[example["status"]] += 1
        if "definition" in example:
            # A later descendant probe also records other members on the
            # same command. Keep these apart from the very first payment.
            earliest = min(archive["first"].get("third_"+k, 10**6) for k in ("supported", "refuted"))
            prefix = "" if example["sequence"] == earliest else "incidental_"
            all_third[prefix+"probes"] += 1
            all_third[prefix+"both_missing"] += int(example["definition"] is None and example["same_arity"] is None)
        for name, value in example["alternatives"].items():
            result = "same" if value == example["alternatives"]["live"] else "missing" if value is None else "different"
            all_third[name+"_"+result] += 1
    post = correction_evidence(independent["refutations"], origins, paid)
    require(all(all_third[k] == counts.get("third_"+k, 0) for k in ["supported", "unknown", "refuted"])
            and all_third["probes"] == counts.get("third_erased", 0)
            and post["rejected"] == all_third["refuted"] and post["programs"] == counts.get("corrections_reuse", 0),
            "missing or unrelated third correction")
    return dict(first=archive["first"], counts=counts, comparisons=archive["comparisons"], trial=all_third,
                corrections=post, examples=first, lineage=independent["offspring"], revoked=independent["account"],
                overlap=independent["compared"], menu=archive["menu"], level=archive["level"], wire=archive["wire"])


def run(root, reproof, performance):
    require(file_digest(root/"identity.json") == SEAL and file_digest(root/"report.json") == REPORT
            and file_digest(reproof) == REPROOF, "unregistered assessment")
    identity = json.loads((root/"identity.json").read_bytes())
    reference = json.loads((root/"report.json").read_bytes())
    linked = json.loads(reproof.read_bytes())
    measured = json.loads((performance/"results.json").read_bytes())
    require(measured["seal"] == SEAL and measured["audit"] == REPROOF and
            measured["time"] == file_digest(performance/"timing.jsonl") and
            measured["log"] == file_digest(performance/"native.log") and len(measured["warm"]) == 3,
            "missing native checks or changed performance log")
    batches = [measured["measure"], *measured["warm"]]
    games = {}
    for title in CHOSEN:
        path = root/(title+".json")
        data = json.loads(path.read_bytes())
        require(reference["games"][title] == file_digest(path) and
                data["wire"] == file_digest(root/(title+".jsonl.gz")), "changed source")
        recovered = linked["games"][title]
        require(all(batch[title]["commands"] == 50 and batch[title]["suffix"] == len(recovered["variant"]) and
                    batch[title]["retired"] == bool(recovered["account"]["retirement"])
                    for batch in batches), "incomplete native comparison")
        games[title] = count(root, title, identity, data, recovered)
    return dict(scope="signed_cold_protocol_7", authority=False, audit=REPROOF, history=reference,
                measurement=file_digest(performance/"results.json"), cold=phases(batches[0]),
                warm=[phases(b) for b in batches[1:]], games=games,
                corrections=sum((x["corrections"] for x in games.values()), Counter()),
                trials=sum((x["trial"] for x in games.values()), Counter()))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root", "reproof", "performance", "output"):
        parser.add_argument(field, type=Path)
    a = parser.parse_args()
    print(bind(a.output, run(a.root, a.reproof, a.performance), not a.output.exists()))
