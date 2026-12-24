"""Recalculate paired CAP evidence using public screens, commands and issued responses."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path


def check(test, reason):
    if not test:
        raise ValueError(reason)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def records(path):
    with gzip.open(path) as rows:
        for row in rows:
            yield json.loads(row)


def signature(game, frame, commands):
    identity = [game, [len(frame), len(frame[0])], sorted(commands)]
    return sha256(json.dumps(identity).encode() + b"".join(map(bytes, frame))).hexdigest()


def inputs(capture, game):
    path = capture / (game + ".jsonl.gz")
    source = digest(path)
    index = {}
    position = 0
    prior = None
    for row in records(path):
        if row["kind"] == "receipt":
            prior = row["value"]
            position += 1
        if row["kind"] == "dispatch":
            dispatch = row["value"]
            current = prior["frame"][-1]
            step = row["number"]
            check(step not in index and prior["state"] == "NOT_FINISHED", "invalid source")
            index[step] = (prior["levels_completed"], current, dispatch["action"],
                           dispatch["route"]["commands"], position, source)
    return index


def predictions(directory):
    groups = defaultdict(list)
    with (directory / "predictions.tsv").open() as data, (directory / "kinds.txt").open() as kinds:
        for row, kind in zip(data, kinds, strict=True):
            game, step, *items = row.split()
            values = list(map(int, items))
            chosen, alternate, column, vertical, before, after, other = (
                values[:3], values[3:6], *values[6:])
            classification = "unknown" if other < 0 else "distinct" if after != other else "shared"
            check(classification == kind.strip(), "bad classification")
            groups[game, int(step)].append((chosen, alternate, [0, column, vertical, before, after], other))
    return groups


def result(first, second):
    return {(True, False): "chosen_only", (False, True): "alternate_only",
            (True, True): "both", (False, False): "neither"}[first, second]


def audit(directory, batches, seen):
    summary = json.loads((directory / "replication.json").read_bytes())
    check(len(seen) == summary["reference_conditions"], "wrong initial exclusions")
    reference = seen.copy()
    proposed = set()
    ledger = records(directory / "pairs.jsonl.gz")
    totals, by_game, unissued = Counter(), defaultdict(Counter), Counter()
    accounting = {}
    games = set()
    used = set()
    for batch, capture, frozen in batches:
        expected = summary["batches"][batch]
        check(all(digest(frozen / name) == value for name, value in expected["frozen"].items()),
              "changed forecasts")
        rows = predictions(frozen)
        counts, costs = Counter(), Counter()
        previous_game = None
        for game, step in sorted(rows):
            edits = [entry for entry in rows[game, step] if entry[-1] >= 0 and entry[-1] != entry[-2][-1]]
            if not edits:
                continue
            case = next(ledger)
            check((batch, game, step) == (case["batch"], case["game"], case["step"]), "wrong order")
            if game != previous_game:
                index = inputs(capture, game)
                previous_game = game
            level, frame, issued, menu, position, source = index[step]
            first, second = case["chosen"], case["alternate"]
            check(first in menu and second in menu and first != second and source == case["source"],
                  "unbound intervention")
            check(first == issued or batch == "live", "historical decision mismatch")
            check(len(edits) == len(case["targets"]) == len(case["other_values"]), "missing cells")
            check(len({tuple(row[1:3]) for row in case["targets"]}) == len(edits), "repeated pixel")
            for prediction, target, other in zip(edits, case["targets"], case["other_values"], strict=True):
                _, column, vertical, before, after = target
                check(prediction == (first, second, target, other) and column >= 0 and vertical >= 0
                      and frame[vertical][column] == before != after, "target not frozen")
            condition = signature(game, frame, [first, second])
            check(condition == case["condition"], "wrong public condition")
            counts["proposed"] += 1
            counts["proposed_cells"] += len(edits)
            proposed.add(condition)
            if condition in seen:
                check(case["kind"] == "duplicate", "resampled condition")
                counts["duplicate"] += 1
                totals["prior_duplicate" if condition in reference else "within_duplicate"] += 1
                continue
            check(case["kind"] == "commit", "new pair silently removed")
            seen.add(condition)
            used.add(condition)
            games.add(game)
            group = by_game[game]
            group["tried"] += 1
            totals["tried"] += 1
            is_new = issued not in (first, second)
            totals["neither_previously_issued"] += is_new
            group["neither_previously_issued"] += is_new
            totals["original_was_chosen"] += first == issued
            totals["original_was_alternate"] += second == issued
            check(position >= step, "invalid number of prefix receipts")
            clock = case["time_ns"]
            replies = []
            valid = True
            for side in ("chosen", "alternate"):
                response = next(ledger)
                check(response["kind"] == "response" and response["side"] == side
                      and response["time_ns"] > clock and response["matched"] == position, "bad receipt")
                clock = response["time_ns"]
                header, final = response["header"], response["frame"][-1]
                action, column, vertical = case[side]
                check(header["action_input"] == {"id": action, "data": {"x": column, "y": vertical}},
                      "receipt disagrees with command")
                valid &= (header["state"] == "NOT_FINISHED" and not header["full_reset"]
                          and level == header["levels_completed"] and len(final) == len(frame)
                          and len(final[0]) == len(frame[0]))
                replies.append(final)
                costs[side + "_sessions"] += 1
                costs[side + "_actions"] += step
                costs[side + "_resets"] += position - step + 1
                costs[side + "_matched_receipts"] += position
            if not valid:
                counts["boundary"] += 1
                group["boundary"] += 1
                continue
            hits = []
            for target, alternate_value in zip(case["targets"], case["other_values"], strict=True):
                _, column, vertical, _, requested = target
                chosen_value, actual_alternate = (reply[vertical][column] for reply in replies)
                selected = chosen_value == requested
                alternative = actual_alternate == requested
                opposite = actual_alternate == alternate_value
                hits.append((selected, alternative, opposite))
                cell = result(selected, alternative)
                counts[cell] += 1
                counts["cells"] += 1
                counts["both_values_right"] += selected and opposite
                group[cell] += 1
                group["cells"] += 1
                if is_new:
                    unissued[cell] += 1
                    unissued["cells"] += 1
            full, other, correct_opposite = (all(column) for column in zip(*hits))
            whole = "whole_" + result(full, other)
            counts["comparable"] += 1
            counts["whole_chosen_only"] += full and not other
            group[whole] += 1
            if full and not other:
                kind = "strict_exclusive" if not any(row[1] for row in hits) else "whole_with_shared_cells"
                group[kind] += 1
                if is_new:
                    unissued[kind] += 1
            group["comparable"] += 1
            group["whole_both_values_right"] += full and correct_opposite
            if is_new:
                unissued[whole] += 1
                unissued["comparable"] += 1
        check(counts == Counter(expected["counts"]) and costs == Counter(expected["costs"]), "summary mismatch")
        accounting[batch] = {"counts": counts, "costs": costs}
    check(next(ledger, None) is None and set(accounting) == set(summary["batches"]), "extra events")
    grouped = sum(by_game.values(), Counter())
    check(len(used) == totals["tried"] == grouped["tried"], "duplicate pairs")
    return dict(initial_exclusions=len(reference), distinct_proposals=len(proposed), distinct_trials=len(used),
                games=len(games), strict_games=sum(row["strict_exclusive"] > 0 for row in by_game.values()), totals=totals, grouped=grouped, neither_issued=unissued,
                by_game=by_game, batches=accounting, archive_sha256=digest(directory / "pairs.jsonl.gz"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("live", "history", "work"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    reference = set()
    all_pairs = set()
    previous_game = None
    for (game, step), rows in sorted(predictions(args.work / "live").items()):
        if game != previous_game:
            originals = inputs(args.live, game)
            previous_game = game
        _, frame, issued, menu, _, _ = originals[step]
        first, second = rows[0][:2]
        check(first == issued and second in menu, "bad reference")
        condition = signature(game, frame, [first, second])
        all_pairs.add(condition)
        if any(other >= 0 and other != target[-1] for _, _, target, other in rows):
            reference.add(condition)
    historical = [(name, args.history / name, args.work / name)
                  for name in ("first", "second", "third")]
    paired = audit(args.work / "replication", historical, reference)
    live = [("live", args.live, args.work / "menu/selected")]
    active = audit(args.work / "menu/trials", live, all_pairs | reference)
    print(json.dumps(dict(paired=paired, active=active), indent=2))


if __name__ == "__main__":
    main()
