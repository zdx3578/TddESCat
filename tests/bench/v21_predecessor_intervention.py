"""Replace the predecessor of a public observation conflict in two fresh SDK sessions."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import logging
from pathlib import Path
import tomllib

import numpy as np
from arc_agi import Arcade, OperationMode

from v21_evidence_integrity import BATCHES, NEWER, ROOT, SUITE
from v21_progress_causes import digest, fingerprint, history
from v21_adjacent_interventions import archive, issue, load, replay, require, unpack
from v21_local_run import check_bundle


def continuous(before, command, after):
    return (1 <= command[0] <= 6 and not after["full_reset"]
            and before["state"] == after["state"] == "NOT_FINISHED"
            and before["levels_completed"] == after["levels_completed"])


def clashes(rows):
    """Enumerate every unordered same-input pair with different ordered outputs."""
    groups = defaultdict(list)
    for position in range(1, len(rows)):
        before, current = rows[position-1], rows[position]
        if not continuous(before["header"], current["action"], current["header"]):
            continue
        key = before["header"]["levels_completed"], before["images"][-1].tobytes(), tuple(current["action"])
        for earlier in groups[key]:
            other = rows[earlier]["images"]
            if not np.array_equal(current["images"], other):
                yield earlier, position, not np.array_equal(current["images"][-1], other[-1])
        groups[key].append(position)


def replacements(original, donor):
    if original[0] == donor[0] == 6:
        if original[1] != donor[1] and original[2] != donor[2]:
            yield "both_coordinates", donor
            yield "column", [6, donor[1], original[2]]
            yield "row", [6, original[1], donor[2]]
        else:
            yield "column" if original[1] != donor[1] else "row", donor
    else:
        yield "action", donor


def candidates(rows, counts):
    for earlier, later, different in clashes(rows):
        counts["ordered_conflicts"] += 1
        counts["endpoint_conflicts"] += int(different)
        if not all(position >= 2 and continuous(rows[position-2]["header"], rows[position-1]["action"],
                                               rows[position-1]["header"]) for position in (earlier, later)):
            counts["missing_predecessor"] += 1
            continue
        if rows[earlier-1]["action"] == rows[later-1]["action"]:
            counts["identical_predecessor"] += 1
            continue
        both_clicks = rows[earlier-1]["action"][0] == rows[later-1]["action"][0] == 6
        counts["different_clicks" if both_clicks else "different_actions"] += 1
        for current, other in ((earlier, later), (later, earlier)):
            original, donor = rows[current-1]["action"], rows[other-1]["action"]
            if donor[0] not in rows[current-2]["header"]["available_actions"]:
                counts["unavailable_direction"] += 1
                continue
            for axis, replacement in replacements(original, donor):
                counts["proposals"] += 1
                yield current, other, axis, replacement


def plans(sources, counts):
    """Use the integrity witness index only for selecting files, then recompute all pairs."""
    unique = {}
    for batch, parent in BATCHES.items():
        directory = parent / batch
        reference = sources[batch]
        check = sha256()
        for game in SUITE:
            path = directory / (game + ".jsonl.gz")
            check.update(bytes.fromhex(digest(path)))
        require(check.hexdigest() == reference["capture_sha256"], "source archive changed")
        scope = counts[batch]
        for game in sorted({row["capture"] for row in reference["witnesses"]}):
            rows = history(directory / (game + ".jsonl.gz"))[0]
            prefix = sha256()
            marks = []
            for row in rows:
                prefix.update(fingerprint(row["header"], row["images"]))
                marks.append(prefix.hexdigest())
            for current, other, axis, replacement in candidates(rows, scope):
                key = game, marks[current], tuple(replacement)
                if key in unique:
                    scope["duplicates"] += 1
                    continue
                task = dict(trial=len(unique)+1, batch=batch, game=game, step=rows[current]["step"],
                            donor_step=rows[other]["step"], prefix_receipts=current-1, axis=axis,
                            original=rows[current-1]["action"], replacement=replacement, final=rows[current]["action"],
                            reference_sha256=marks[current])
                unique[key] = task
                scope["unique_trials"] += 1
                yield task, rows, current, other
        for label, field in (("endpoint", "endpoint_conflicts"), ("windows", "ordered_conflicts")):
            require(scope[field] == reference["context"][label]["command"]["discordant_pairs"],
                    "incomplete pair enumeration")


def comparable_input(reference, variant):
    """The action echo must differ. All other public fields and final pixels must agree."""
    if not np.array_equal(reference["images"][-1], variant["images"][-1]):
        return False
    return all(reference["header"][field] == variant["header"][field]
               for field in reference["header"] if field != "action_input")


def receive(environment, command, costs, side):
    header, images = issue(environment, command, costs, side)
    return dict(header=header, images=images)


def observe_trial(arcade, task, rows, current, costs):
    """A matched original branch must reproduce the entire archived observation stream."""
    record = {}
    for side in ("reference", "variant"):
        stop = current + 1 if side == "reference" else current - 1
        session, matched, mismatch = replay(arcade, task["game"], rows, stop, side, costs)
        record[side + "_matched"] = matched
        if mismatch is not None:
            record["mismatch"] = mismatch
            return record
    before = receive(session, task["replacement"], costs, "variant")
    record["before"] = dict(**before["header"], frame=before["images"].tolist())
    if comparable_input(rows[current-1], before):
        after = receive(session, task["final"], costs, "variant")
        record["after"] = dict(**after["header"], frame=after["images"].tolist())
    return record


def checked(receipt, command):
    header, images = unpack(receipt)
    code, column, row = command
    expected = {"x": column, "y": row} if code == 6 else {}
    require(header["action_input"] == {"id": code, "data": expected}
            and images.ndim == 3 and images.shape[1:] == (64, 64) and len(images)
            and images.tolist() == receipt["frame"], "invalid public reply")
    return dict(header=header, images=images)


def classify(task, rows, current, other, record):
    if "mismatch" in record:
        return dict(result="prefix_or_reference_mismatch")
    require(record["reference_matched"] == current + 1 and record["variant_matched"] == current - 1,
            "unconfirmed prefix")
    before = checked(record["before"], task["replacement"])
    original = rows[current-1]
    common = comparable_input(original, before)
    require(("after" in record) == common, "terminal command without matching input")
    if not continuous(rows[current-2]["header"], task["replacement"], before["header"]):
        return dict(result="predecessor_boundary")
    if not common:
        return dict(result="changed_input")
    after = checked(record["after"], task["final"])
    if not continuous(before["header"], task["final"], after["header"]):
        return dict(result="terminal_boundary")
    reference = rows[current]["images"]
    source = original["images"][-1]
    donor = rows[other]["images"]
    images = after["images"]
    different = int(np.count_nonzero(reference[-1] != images[-1]))
    return dict(result="different_endpoint" if different else "same_endpoint",
                same_predecessor_windows=np.array_equal(original["images"], before["images"]),
                different_output_windows=not np.array_equal(reference, images),
                matches_donor_endpoint=np.array_equal(donor[-1], images[-1]),
                matches_donor_windows=np.array_equal(donor, images),
                reference_changes=int(np.count_nonzero(source != reference[-1])),
                variant_changes=int(np.count_nonzero(source != images[-1])),
                different_cells=different)


def evaluate(directory, arcade=None):
    source = NEWER / "integrity/summary.json"
    counts, outcomes, costs = defaultdict(Counter), defaultdict(Counter), Counter()
    path = directory / "trials.jsonl.gz"
    writing = arcade is not None
    with gzip.open(path, "xt" if writing else "rt", encoding="utf-8") as stream:
        for task, rows, current, other in plans(load(source), counts):
            if writing:
                archive(stream, "commit", **task)
                record = observe_trial(arcade, task, rows, current, costs)
                score = classify(task, rows, current, other, record)
                archive(stream, "result", trial=task["trial"], record=record, score=score)
            else:
                commit, result = json.loads(next(stream)), json.loads(next(stream))
                require(commit["kind"] == "commit" and result["kind"] == "result"
                        and commit["time_ns"] < result["time_ns"] and task["trial"] == result["trial"]
                        and all(commit[field] == value for field, value in task.items()), "trial identity")
                score = classify(task, rows, current, other, result["record"])
                require(result["score"] == score, "altered result")
                for side, stop in (("reference", current + 1), ("variant", current - 1)):
                    key = side + "_matched"
                    if key not in result["record"]:
                        continue
                    matched = result["record"][key]
                    costs[side + "_sessions"] += 1
                    costs[side + "_matched_receipts"] += matched
                    for row in rows[:min(stop, matched+1)]:
                        costs[side + ("_actions" if row["action"][0] else "_resets")] += 1
                costs["variant_actions"] += sum(key in result["record"] for key in ("before", "after"))
            for scope in ("all", task["axis"]):
                summary = outcomes[scope]
                summary[score["result"]] += 1
                if "different_cells" in score:
                    summary["comparable"] += 1
                    summary["same_predecessor_windows"] += int(score["same_predecessor_windows"])
                    summary["different_output_windows"] += int(score["different_output_windows"])
                    summary["strict_different"] += int(score["same_predecessor_windows"] and score["different_cells"] > 0)
                    summary["different_and_matches_donor"] += int(score["matches_donor_endpoint"]
                                                                 and score["different_cells"] > 0)
        if not writing:
            require(next(stream, None) is None, "extra unaccounted trial")
    return dict(candidates=counts, outcomes=outcomes, costs=costs,
                source_sha256=digest(source), trials_sha256=digest(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--bundle", type=Path)
    operation.add_argument("--verify", action="store_true", help="Recompute from saved public replies")
    options = parser.parse_args()
    directory = options.directory.resolve()
    if not options.verify:
        bundle = options.bundle.resolve()
        build = check_bundle(bundle)
        expected = tomllib.loads((ROOT / "config/v21_local_run.toml").read_text())["versions"]
        sdk = {key: version(key) for key in ("arc-agi", "arcengine", "numpy")}
        require(all(expected[key] == value for key, value in sdk.items()), "SDK version changed")
        directory.mkdir(parents=True, exist_ok=False)
        arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(bundle / "environment_files"),
                        recordings_dir=str(directory / "sdk"), logger=logging.getLogger("predecessor"))
        require(arcade.operation_mode == OperationMode.OFFLINE, "offline SDK required")
        measured = evaluate(directory, arcade)
        (directory / "summary.json").write_text(json.dumps(dict(build=build, sdk=sdk, measured=measured),
                                                           indent=2, sort_keys=True) + "\n")
    saved = load(directory / "summary.json")
    require(evaluate(directory) == saved["measured"], "independent ledger recomputation failed")
    print(json.dumps(saved["measured"], indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
