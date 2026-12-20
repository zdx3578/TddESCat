"""Re-evaluate every captured order operation from tests/julia/v21_order_replay.jl."""
import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from scripts.v14_public_prefix import continuous_history, public_blob, read_public_file
from tests.bench.v14_program_process import Evidence, order_read, verify


def original_prefixes(public, sample, frames=None):
    """Reconstruct causal inputs from the ordered receipts, ignoring the operation's own history."""
    previous = prior = None
    history = []
    result = {}
    for index, (ref, position) in enumerate(sorted(sample["seq"].items(), key=lambda p: p[1]), 1):
        event = json.loads(read_public_file(public, Path("events") / (ref + ".json"))[0])
        response = json.loads(public_blob(public, event["response_blob"]))
        action = event["action"]["id"]
        verify(index == position and ref == event["event_id"] and event["before_ref"] == previous
               and event["completion"] == "confirmed" and response["game_id"] == sample["game"]
               and response["action_input"]["id"] == action, "Incorrect original order prefix")
        result[ref] = (action, list(history) if 1 <= action <= 6 else [])
        if frames is not None and prior:
            command = event["action"]
            click = [command["x"], command["y"]] if action == 6 else None
            frames[ref] = prior["frame"][-1], click, response["frame"][-1]
        if prior is not None and continuous_history(event, prior, response):
            history.append(str(action))
        else:
            history.clear()
        previous, prior = ref, response
    return result


def check_prefixes(info, originals):
    verify(info["order_schema"] in (5, 6, 7), "Legacy order does not certify a continuous prefix")
    verified = set()
    for row in info["input"]["contents"]["rows"]:
        value = row["value"]
        if value["axis"] != "time":
            continue
        ref = row["bindings"]["event"]
        action, prefix = originals[ref]
        verify(value["domain"] == f"public-association/v1/{action}/time"
               and value["known"] == value["possible"] == prefix, "Changed ordinary action suffix")
        verified.add(ref)
    return verified


def compare_selection(counts, info):
    """Replay the old first separating projection on the same verified slice."""
    study = info["contrasts"]
    rivals = study["eligible"]
    counts.update(row["reason"] for row in study["unresolved"])
    counts.update(eligible_pairs=len(rivals), multiple_minima=len(study["alternatives"]) > 1)
    if not rivals:
        return
    subjects = {row["bindings"]["instance"]: list(map(json.loads, row["value"]["known"]))
                for row in info["input"]["contents"]["rows"] if row["value"]["axis"] == "object"}

    def missed(columns):
        def values(i):
            return {tuple(v[c - 1] for c in columns) for v in subjects[i]}

        target = values(study["ref"])
        return sum(target <= values(i) for i in rivals)

    before = len(rivals)
    for columns in ([5], [4], [3], [4, 5], [3, 5], [3, 4]):
        before = missed(columns)
        if before < len(rivals):
            break
    after = missed(study["selected"])
    counts.update(old_missed=before, new_missed=after, improved_queries=before > after)


def audit(root, originals=None):
    counts = Counter()
    evidence = Evidence()
    for path in sorted(root.glob("*/audit.json")):
        sample = json.loads(path.read_bytes())
        verify(sample["game"] == path.parent.name, "Different public game")
        if originals:
            frames = {}
            prefixes = original_prefixes(originals / sample["game"] / sample["game"] / "public", sample, frames)
            seen = set()
        checked = dynamic = 0
        for receipt in sorted((path.parent / "learning" / "operations").glob("*.json")):
            raw = receipt.read_bytes()
            entry = json.loads(raw)
            verify(entry.get("family") == "orders" and entry.get("operation") == "recall"
                   and sha256(raw).hexdigest() == receipt.stem, "Changed or omitted order operation")
            info = entry["body"]
            order_read(info, evidence, {}, sample["seq"], entry["cutoff"])
            if originals:
                seen.update(check_prefixes(info, prefixes))
                if info.get("spatial"):
                    counts["position_ties"] += 1
                    counts["position_conflicts"] += len(info["spatial"]["conflicts"])
                    for s in info["spatial"]["sources"]:
                        before, _, after = frames[info["eligible"][s["id"]]]
                        x, y = s["origin"]
                        verify(all(0 <= y+b < len(before) and 0 <= x+a < len(before[y+b])
                                   and before[y+b][x+a] == c and after[y+b][x+a] == v
                                   for a, b, c, v in s["pixels"]), "Reassigned a pixel endpoint")
                if info.get("context") is not None:
                    from tests.bench.v21_order_context import original_context, original_peers

                    ctx = info["context"]
                    cells = {r["bindings"]["instance"]: r["value"]["known"] for r in
                             info["input"]["contents"]["rows"] if r["value"]["axis"] == "object"}
                    peers = {r["bindings"]["instance"]: r["value"]["possible"] for r in
                             info["input"]["contents"]["rows"] if r["value"]["axis"] == "attribute"}
                    for name, r in zip(ctx["tested"], ctx["readings"], strict=True):
                        grid, click, _ = frames[info["eligible"][name]]
                        verify(click == r["click"] and original_context(grid, cells[name], r["origin"]) == r["entries"],
                               "Directional evidence differs from the original public predecessor")
                        verify(original_peers(grid, cells[name], r["origin"]) == peers[name],
                               "Lost a public component or changed its relative location")
                    counts.update("used_"+ctx["predicates"][k-1]["op"] for k in ctx["used"])
                    counts["context_queries"] += 1
                    counts["context_"+ctx["status"]] += 1
            if info.get("order_schema") in (4, 5, 6, 7):
                compare_selection(counts, info)
            checked += 1
            dynamic += int(len(info["requests"]) > 6)
        verify(checked == sample["calls"] and dynamic == sample["dynamic"], "Incomplete replay")
        counts.update(games=1, checked=checked, dynamic=dynamic, reported_reorders=sample["changed"])
        if originals:
            counts.update(verified_history_events=len(seen))
    verify(counts["games"] and counts["checked"], "No order operations")
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--originals", type=Path, help="Original bounded native diagnostic root")
    args = parser.parse_args()
    print(json.dumps(audit(args.root, args.originals), sort_keys=True))
