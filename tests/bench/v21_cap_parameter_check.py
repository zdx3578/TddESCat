"""Recheck nearest-parameter menus, timings, paired receipts and overlap by target cell."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path.cwd() / "tests/bench")]
from v21_cap_routes import digest, events, measured
from v21_cap_stream import require


def check(capture, interventions, report):
    counts = Counter()
    by_field = defaultdict(Counter)
    by_target_size = defaultdict(Counter)
    by_distance = defaultdict(Counter)
    unique = defaultdict(set)
    for game, item in report["games"].items():
        if "sha256" not in item:
            require(not item["counts"].get("nonempty"), "omitted non-empty game")
            continue
        path = interventions / (game + ".jsonl.gz")
        original = capture / path.name
        require(digest(path) == item["sha256"], "changed intervention archive")
        records = events(path)
        start = next(records)
        require(start["kind"] == "start" and start["source_sha256"] == digest(original), "source mismatch")
        position = 0
        prior = proposal = None
        for entry in events(original):
            if entry["kind"] == "dispatch":
                proposal = entry["value"]
            if entry["kind"] != "receipt":
                continue
            current = entry["value"]
            dispatch = proposal
            proposed_at, position = position, position + 1
            before, prior, proposal = prior, current, None
            if not dispatch:
                continue
            chosen = dispatch["action"]
            targets = [edit for edit in dispatch["forecast"]["edits"] if edit[0] == 0]
            menu = dispatch["route"]["commands"]
            if chosen != menu[0] or max(chosen[1:]) < 0 or not targets:
                continue
            counts["nonempty"] += 1
            commit, response = next(records), next(records)
            require(commit["kind"] == "commit" and commit["time_ns"] < response["time_ns"]
                    and entry["number"] == commit["step"] == response["step"]
                    and commit["selected"] == chosen and commit["targets"] == targets
                    and commit["prefix_receipts"] == proposed_at, "misplaced parameter trial")
            candidates = []
            for other in menu:
                if other[0] != chosen[0]:
                    continue
                delta = [abs(left - right) for left, right in zip(chosen[1:], other[1:])]
                if sum(distance > 0 for distance in delta) == 1:
                    candidates.append((other, max(delta), delta.index(max(delta)) + 1))
            selected = measured(before, current, chosen, targets)
            require(selected == response["selected_hits"], "selected receipt mismatch")
            if not candidates:
                require(commit["match"] is None and response["kind"] == "missing", "false nearest match")
                counts["missing"] += 1
                continue
            counts["paired"] += 1
            other, distance, field = min(candidates, key=lambda nonzero: nonzero[1])
            ties = sum(candidate[1] == distance for candidate in candidates)
            counts["ties"] += ties > 1
            require(commit["match"] == dict(alternative=other, distance=distance, field=field, ties=ties)
                    and response["command"] == other and response["kind"] == "receipt"
                    and response["matched"] == proposed_at, "wrong intervention or prefix")
            alternative = dict(response["header"], frame=response["frame"])
            substitute = measured(before, alternative, other, targets)
            require(substitute == response["alternative_hits"], "alternative receipt mismatch")
            if selected is None or substitute is None:
                require(response["status"] == "boundary", "boundary incorrectly included")
                counts["boundary"] += 1
                continue
            total = len(targets)
            outcomes = {(True, False): "selected_only", (False, True): "alternative_only",
                        (True, True): "both", (False, False): "neither"}
            status = outcomes[(selected == total, substitute == total)]
            require(status == response["status"], "incorrect paired result")
            counts["comparable"] += 1
            counts[status] += 1
            counts["target_cells"] += total
            by_field[field][status] += 1
            by_target_size["single" if total == 1 else "multiple"][status] += 1
            by_distance["adjacent" if distance == 1 else "nonadjacent"][status] += 1
            for side, hits in (("selected", selected), ("alternative", substitute)):
                counts[side + "_cells"] += hits
                level = "full" if hits == total else "partial" if hits > 0 else "zero"
                counts[side + "_" + level] += 1
                if level == "partial":
                    counts[side + "_partial_targets"] += total
                    counts[side + "_partial_hits"] += hits
            for _, column, row, color, after in targets:
                require(before["frame"][-1][row][column] == color != after, "bad preimage")
                common = current["frame"][-1][row][column] == after, response["frame"][-1][row][column] == after
                counts[outcomes[common] + "_cells"] += 1
            key = (game, before["levels_completed"], tuple(before["available_actions"]),
                   bytes(pixel for row in before["frame"][-1] for pixel in row),
                   tuple(chosen), tuple(other), tuple(sorted(map(tuple, targets))))
            unique[key].add(status)
        require(next(records, None) is None and position == start["selected_matched"], "unmatched receipts")
    require(all(value == report["counts"].get(key, 0) for key, value in counts.items()), "summary mismatch")
    return dict(verified=counts, by_field=by_field, by_target_size=by_target_size,
                by_distance=by_distance, distinct=len(unique),
                discordant=sum(len(labels) > 1 for labels in unique.values()),
                unique=Counter(next(iter(labels)) for labels in unique.values() if len(labels) == 1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--trials", type=Path, required=True)
    args = parser.parse_args()
    summary = json.loads((args.trials / "summary.json").read_bytes())
    print(json.dumps(check(args.capture, args.trials, summary), indent=2))
