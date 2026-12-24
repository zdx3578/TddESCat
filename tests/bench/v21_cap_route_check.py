"""Recompute both public endpoints from committed goals, without the SDK or solver."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("capture", "trials"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(args.root / "tests/bench")]
    from v21_cap_stream import require
    from v21_cap_routes import digest, events, measured, compare

    directory = args.trials
    summary = json.loads((directory / "projection.json").read_bytes())
    ledger = directory / "projection.jsonl.gz"
    require(digest(ledger) == summary["projection_sha256"], "changed projection archive")
    stream = events(ledger)
    start = next(stream)
    require(start["kind"] == "start" and start["stats"] == summary["routes"]
            and start["inputs"] == summary["inputs"] and start["frozen_sha256"] == summary["frozen_sha256"]
            and start["native_sha256"] == summary["native_sha256"], "unbound source")
    outcomes = Counter()
    seen = set()
    for expected in summary["results"]:
        case = next(stream)
        name, number = case["game"], case["step"]
        key = (name, number)
        require(case["kind"] == "commit" and key not in seen and case["full"] != case["veto_only"],
                "invalid intervention")
        seen.add(key)
        capture = args.capture / (name + ".jsonl.gz")
        require(digest(capture) == case["source_sha256"] == summary["inputs"][name], "source mismatch")
        prior = None
        receipts = 0
        for event in events(capture):
            if event["kind"] == "receipt":
                receipts += 1
                prior = event["value"]
            if event["kind"] == "dispatch" and event["number"] == number:
                dispatch = event["value"]
                require(case["issued"] == dispatch["action"] and case["menu"] == dispatch["route"]["commands"]
                        and case["prefix_receipts"] == receipts, "prefix mismatch")
                break
        else:
            raise ValueError("missing source step")
        targets = case["targets"]
        for phase, column, row, before, after in targets:
            require(phase == 0 and row >= 0 and column >= 0 and prior["frame"][-1][row][column] == before != after,
                    "bad target")
        scores = {}
        previous_time = case["time_ns"]
        for side in ("full", "veto_only"):
            action = tuple(case[side])
            ranks = case[side + "_scores"]
            index = ranks.index(max(ranks)) if max(ranks)[0] else 0
            require(list(action) == case["menu"][index] and action[0] in prior["available_actions"],
                    "command not selected by the committed scores")
            record = next(stream)
            require(record["kind"] == "receipt" and record["time_ns"] > previous_time
                    and (record["game"], record["step"]) == key and record["matched"] == receipts
                    and record["side"] == side and record["command"] == list(action), "missing receipt")
            previous_time = record["time_ns"]
            raw = dict(record["header"], frame=record["frame"])
            scores[action] = measured(prior, raw, action, targets) if targets else None
            require(scores[action] == record["hits"] == expected["hits"][side], "miscounted goal")
        status, _, _ = compare(scores, (tuple(case["full"]), targets, None), (tuple(case["veto_only"]),))
        entry = next(stream)
        require(entry["kind"] == "result" and entry["time_ns"] > previous_time
                and entry["status"] == status == expected["status"]
                and all(entry[field] == value for field, value in expected.items()), "incorrect verdict")
        outcomes[status] += 1
    require(next(stream, None) is None and outcomes == Counter(summary["outcomes"])
            and len(seen) == summary["routes"]["veto_only_command_changes"], "incomplete trial set")
    print(json.dumps(dict(mode=summary["mode"], verified=len(seen), outcomes=outcomes)))


if __name__ == "__main__":
    main()
