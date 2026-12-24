"""Delete commands from actual public level advances and rerun every trial from reset.

A certificate is conditional on the verified prefix, unchanged suffix commands and
the observed SDK. Single deletions need not find a globally shortest subsequence.
"""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import logging
from pathlib import Path
import sys
import tomllib

import numpy as np
from arc_agi import Arcade, OperationMode

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from v21_adjacent_interventions import archive, issue, load, public_data, require, unpack


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def history(path):
    rows, goals = [], []
    pending = None
    step = peak = 0
    with gzip.open(path) as records:
        for event in map(json.loads, records):
            kind, value = event["kind"], event["value"]
            if kind in ("dispatch", "reset"):
                require(pending is None, "overlapping dispatch")
                if kind == "dispatch":
                    step += 1
                    action = value["action"]
                    require(rows and action[0] in rows[-1]["header"]["available_actions"]
                            and action == value["forecast"]["command"], "action not committed")
                    require(1 <= action[0] <= 7 and len(action) == 3 and
                            (all(0 <= point < 64 for point in action[1:]) if action[0] == 6
                             else action[1:] == [-1, -1]), "invalid command")
                else:
                    action = [0, -1, -1]
                require(event["number"] == step, "dispatch order")
                pending = event["time_ns"]
            elif kind == "receipt":
                require(event["number"] == step and pending is not None and event["time_ns"] > pending,
                        "receipt without prior dispatch")
                header, images = unpack(value)
                require(header["action_input"]["id"] == action[0], "wrong action echo")
                level = header["levels_completed"]
                if level > peak and action[0]:
                    anchor = len(rows)-1
                    prior = rows[anchor]["header"]["levels_completed"]
                    # Prior levels, restarts and repeated attempts remain in the fixed prefix.
                    while (anchor > 0 and rows[anchor]["action"][0] and not rows[anchor]["header"]["full_reset"]
                           and rows[anchor-1]["header"]["levels_completed"] == prior):
                        anchor -= 1
                    goals.append((anchor, len(rows), level))
                peak = max(peak, level)
                rows.append(dict(step=step, action=action, header=header, images=images))
                pending = None
    require(rows and pending is None and not rows[0]["action"][0], "incomplete public stream")
    return rows, goals, peak, step


def fingerprint(header, images):
    require(images.ndim == 3 and images.dtype.kind in "iu" and 0 <= images.min() <= images.max() <= 255,
            "invalid SDK frame")
    summary = json.dumps([header, images.shape], sort_keys=True, separators=(",", ":")).encode()
    return sha256(summary + images.astype(np.uint8, copy=False).tobytes()).digest()


def test_goal(arcade, game, rows, anchor, limit, level, ledger, costs):
    source = list(range(anchor + 1, limit + 1))
    goal = dict(game=game, step=rows[limit]["step"], level=level, fixed_prefix_receipts=anchor+1,
                initial_length=len(source))
    archive(ledger, "goal", **goal, actions=[rows[position]["action"] for position in source])
    statuses = Counter()
    initial = []
    final = []

    def run(stage, path, previous, drop=()):
        # The reference may itself be a shortened, verified trace. Compare
        # only up to the first removed occurrence. Changed suffixes are outcomes.
        removed = set(drop)
        retained = [index for index in path if index not in removed]
        shared = path.index(drop[0]) if drop else len(path)
        indices = list(range(anchor + 1)) + retained
        trial = costs["sessions"] + 1
        archive(ledger, "commit", trial=trial, stage=stage, parent=previous["trial"] if previous else None,
                deleted_steps=[rows[index]["step"] for index in drop], retained=len(retained),
                required_matches=anchor + 1 + shared)
        costs["sessions"] += 1
        costs["sdk_resets"] += 1
        trace, receipts = [], []
        matched = issued = 0
        status, reason, current = "below", None, None
        try:
            environment = arcade.make(game)
            require(environment is not None, "session failed")
            for offset, index in enumerate(indices):
                row = rows[index]
                if not offset:
                    header, images = public_data(environment.observation_space)
                else:
                    action = row["action"]
                    if action[0] and (header["state"] != "NOT_FINISHED" or
                                      action[0] not in header["available_actions"]):
                        status = "divergence" if offset <= anchor + shared else "boundary"
                        reason = dict(step=row["step"], state=header["state"], menu=header["available_actions"])
                        break
                    header, images = issue(environment, action, costs, "sdk")
                    issued += int(action[0] != 0)
                current = header["levels_completed"]
                mark = fingerprint(header, images)
                if offset <= anchor + shared:
                    if offset <= anchor or previous is None:
                        equal = header == row["header"] and np.array_equal(images, row["images"])
                    else:
                        equal = mark == previous["trace"][offset-anchor-1]
                    if not equal:
                        status, reason = "divergence", dict(step=row["step"], offset=offset, header=header)
                        break
                    matched += 1
                    costs["matched_receipts"] += 1
                    costs["matched_frames"] += len(images)
                if offset <= anchor:
                    continue
                trace.append(mark)
                if stage == "confirmation":
                    receipts.append(dict(step=row["step"], action=row["action"], header=header, frame=images.tolist()))
                if current >= level:
                    status = "reached"
                    break
                if header["full_reset"] or header["state"] != "NOT_FINISHED":
                    status, reason = "boundary", dict(step=row["step"], state=header["state"],
                                                      full_reset=header["full_reset"])
                    break
        except Exception as error:
            status, reason = "failure", str(error)
        if status in ("below", "reached"):
            require(matched == anchor+1+shared, "prefix incomplete")
        if status == "reached" and stage == "confirmation":
            for item in receipts:
                archive(ledger, "confirmed_receipt", trial=trial, **item)
        statuses[status] += 1
        report = dict(trial=trial, status=status, issued=issued, matched=matched, level=current,
                      executed=len(trace), receipt_sha256=sha256(b"".join(trace)).hexdigest())
        archive(ledger, "outcome", **report, reason=reason)
        return dict(trial=trial, status=status, path=retained[:len(trace)], trace=trace)

    original = run("source", source, None)
    if original["status"] != "reached":
        return dict(**goal, result="source_unverified", trials=statuses)
    current = original
    for index in source:
        attempt = run("original_single", source, original, [index])
        initial.append(dict(step=rows[index]["step"], status=attempt["status"], trial=attempt["trial"]))
        if attempt["status"] == "reached" and len(attempt["path"]) < len(current["path"]):
            current = attempt

    # Delete contiguous blocks first, then restart single deletion after
    # every success. A failure on an older trace never certifies a new trace.
    size = len(current["path"]) // 2
    while size >= 2:
        path = current["path"]
        for start in range(0, len(path)-size+1, size):
            attempt = run("block", path, current, path[start:start+size])
            if attempt["status"] == "reached":
                current = attempt
                break
        else:
            size //= 2
    if current is original:
        final = initial
    else:
        while True:
            final = []
            path = current["path"]
            for index in path:
                attempt = run("shortened_single", path, current, [index])
                final.append(dict(step=rows[index]["step"], status=attempt["status"], trial=attempt["trial"]))
                if attempt["status"] == "reached":
                    current = attempt
                    break
            else:
                break
    confirmation = run("confirmation", current["path"], current)
    confirmed = confirmation["status"] == "reached" and current["trace"] == confirmation["trace"]
    complete = len(final) == len(current["path"]) and all(item["status"] == "below" for item in final)
    return dict(**goal, trials=statuses, original_deletions=initial, final_deletions=final,
                final_steps=[rows[index]["step"] for index in current["path"]],
                actions=[rows[index]["action"] for index in current["path"]],
                final_length=len(current["path"]), confirmed=confirmed, confirmation_trial=confirmation["trial"],
                result="single_deletion_irreducible" if confirmed and complete else "uncertified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    identity = load(args.capture / "identity.json")
    summary = load(args.capture / "summary.json")
    games = identity["games"]
    require(games == tomllib.loads((ROOT / "config/acceptance/arc_public25.toml").read_text())["game_ids"]
            and summary["complete"] == len(set(games)) == 25 and summary["worker_exit"] == 0, "unfinished run")
    pin = load(ROOT / "config/official-public25-sources.json")
    require(identity["catalog_sha256"] == pin["catalog_sha256"] ==
            digest(args.bundle / "offline_public_games_manifest.json"), "wrong catalog")
    require({key: version(key) for key in identity["sdk"]} == identity["sdk"], "SDK mismatch")
    args.output.mkdir(parents=True, exist_ok=False)
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(args.bundle / "environment_files"),
                    recordings_dir=str(args.output / "sdk"), logger=logging.getLogger("progress"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "offline SDK required")
    costs, inputs, results = Counter(), {}, []
    ledger_path = args.output / "trials.jsonl.gz"
    peak_levels = issued = 0
    with gzip.open(ledger_path, "xt", encoding="utf-8", compresslevel=3) as ledger:
        for game in games:
            source = args.capture / (game + ".jsonl.gz")
            inputs[game] = digest(source)
            rows, goals, peak, steps = history(source)
            peak_levels += peak
            issued += steps
            archive(ledger, "input", game=game, sha256=inputs[game], steps=steps, peak=peak)
            for anchor, end, level in goals:
                result = test_goal(arcade, game, rows, anchor, end, level, ledger, costs)
                results.append(result)
                archive(ledger, "result", **result)
                print(game, level, result["initial_length"], result.get("final_length"), result["result"], flush=True)
    require(summary["peak_levels"] == peak_levels and summary["issued"] == issued, "inconsistent source totals")
    require(sum(sum(result["trials"].values()) for result in results) == costs["sessions"], "trial count mismatch")
    report = dict(inputs=inputs, sdk=identity["sdk"], catalog_sha256=identity["catalog_sha256"],
                  source_issued=issued, peak_levels=peak_levels, costs=costs, results=results,
                  counts=Counter(result["result"] for result in results), ledger_sha256=digest(ledger_path))
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(dict(costs=costs, counts=report["counts"])))


if __name__ == "__main__":
    main()
