"""Pair an actual quotient override with its frozen baseline on two fresh SDK instances.

This experiment runs after the 25 × 50 trial. It never trains the live learner.
All preceding public observations must match. One mismatch excludes the pair.
"""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import tomllib

from tests.bench.v21_quotient_live import PINS, ROOT, freeze, grid_to_screen, score, take, verify_bundle
from tests.bench.v21_unseen_protocol import Issue, RESET, canonical, digest, require, save, validate_reply
from tests.bench.v21_unseen_stream import PublicSDK, append


def read_trial(path, length):
    """Recover the exact reset/decision ordering including all public windows."""
    events, prior, step = [], None, 0
    with gzip.open(path, "rb") as stream:
        while step < length:
            opening = prior is None or prior.current[0] in ("GAME_OVER", "WIN")
            if opening:
                stamp = take(stream, "reset", step)
                require(stamp == dict(initial=prior is None), "unexpected reset record")
                command = RESET
            else:
                step += 1
                stamp = take(stream, "dispatch", step)
                require(canonical(freeze(stamp["decision"], prior)) == canonical(stamp), "invalid dispatch")
                command = tuple(stamp["action"])
            issue = Issue(step, command, stamp)
            value = take(stream, "receipt", step)
            reply = validate_reply(value, issue, prior)
            settled = take(stream, "settlement", step)
            counts = {} if opening else score(stamp, prior, reply)
            require(settled["aligned"] is reply.aligned and canonical(counts) == canonical(settled["counts"]),
                    "original score does not match public receipt")
            events.append((issue, value, reply))
            prior = reply
        require(not stream.read(1), "trailing trial records")
    return events


def arm(game, prefix, treatment, bundle, output, stream, name):
    sdk = PublicSDK(bundle, output / "sdk" / game / str(treatment.step) / name)
    prior = None
    for index, (issue, expected, _) in enumerate(prefix):
        fresh = issue.command == RESET and prior is not None and prior.current[0] == "WIN"
        replay = Issue(0, RESET, issue.record) if fresh else issue
        if issue.command != RESET:
            grid_to_screen(issue.command, prior)
        actual = sdk.call(game, replay)
        raw = canonical(actual)
        same = raw == canonical(expected)
        append(stream, "prefix", issue.step, dict(arm=name, index=index, command=issue.command,
               receipt_sha256=sha256(raw).hexdigest(), equal=same))
        if not same:
            append(stream, "divergent_receipt", issue.step, dict(arm=name, value=actual))
            return dict(status="prefix_mismatch", first=index, step=issue.step), None
        prior = validate_reply(actual, issue, prior)
    require(prior is not None and grid_to_screen(treatment.command, prior) == treatment.command,
            "intervention is not in the public action space")
    append(stream, "issue", treatment.step, dict(arm=name, command=treatment.command), durable=True)
    value = sdk.call(game, treatment)
    append(stream, "receipt", treatment.step, dict(arm=name, value=value), durable=True)
    reply = validate_reply(value, treatment, prior)
    return dict(status="aligned" if reply.aligned else "boundary",
                prefix_receipts=len(prefix), receipt_sha256=sha256(canonical(value)).hexdigest()), reply


def contrast(game, events, index, bundle, output):
    issue, observed, original = events[index]
    stamp = issue.record
    decision = stamp["decision"]
    targets = decision["lift_targets"]
    baseline = tuple(decision["base"])
    require(stamp["changed"] and targets and baseline != issue.command and
            all(1 <= cmd[0] <= 6 for cmd in (issue.command, baseline)), "invalid intervention pair")
    path = output / f"{game}-{issue.step:02}.jsonl.gz"
    record = dict(game=game, step=issue.step, input=stamp["input"], selected=issue.command, baseline=baseline,
                  varied=[field for field, left, right in zip(("action", "column", "row"), issue.command,
                          baseline, strict=True) if left != right], targets=targets,
                  source_receipt=sha256(canonical(observed)).hexdigest())
    with gzip.open(path, "xb", compresslevel=3) as stream:
        append(stream, "pair", issue.step, record, durable=True)
        results, replies = {}, {}
        for name, command in (("selected", issue.command), ("baseline", baseline)):
            alternative = Issue(issue.step, command, dict(action=list(command)))
            results[name], replies[name] = arm(game, events[:index], alternative, bundle, output, stream, name)
        record["arms"] = results
        if any(side["status"] == "prefix_mismatch" for side in results.values()):
            record["status"] = "prefix_mismatch"
        elif results["selected"]["receipt_sha256"] != record["source_receipt"]:
            record["status"] = "selected_drift"
        elif not original.aligned or not all(reply.aligned for reply in replies.values()):
            record["status"] = "boundary"
        else:
            record["status"] = "comparable"
            cells = []
            for column, row, old, goal in targets:
                values = {name: reply.image[row * reply.width + column] for name, reply in replies.items()}
                hit, rival = values["selected"] == goal, values["baseline"] == goal
                category = ("both" if rival else "selected_only") if hit else ("baseline_only" if rival else "neither")
                cells.append(dict(target=[column, row, old, goal], **values, outcome=category))
            record["cells"] = cells
            record["counts"] = Counter(cell["outcome"] for cell in cells)
        append(stream, "contrast", issue.step, record)
    record["archive"] = path.name
    record["archive_sha256"] = digest(path)
    return record


def summarize(records):
    counts, identities, commands = Counter(), set(), set()
    for item in records:
        counts["attempted"] += 1
        counts[item["status"]] += 1
        if item["status"] != "comparable":
            continue
        cells = item["counts"]
        counts["targets"] += len(item["targets"])
        counts.update(cells)
        selected = not (cells["baseline_only"] or cells["neither"])
        baseline = not (cells["selected_only"] or cells["neither"])
        counts["selected_complete"] += selected
        counts["baseline_complete"] += baseline
        counts["selected_exclusive_complete"] += selected and not baseline
        counts["baseline_exclusive_complete"] += baseline and not selected
        counts["all_cells_selected_only"] += cells["selected_only"] == len(item["targets"])
        pair = (item["game"], item["selected"], item["baseline"])
        commands.add(pair)
        identities.add((pair, item["input"], tuple(sorted(map(tuple, item["targets"])))))
    counts["distinct_command_pairs"] = len(commands)
    counts["distinct_screen_pair_targets"] = len(identities)
    return counts


def run(config, live, output):
    config = config.resolve(strict=True)
    profile = tomllib.loads(config.read_text(encoding="utf-8"))["live"]
    games, steps = profile["games"], profile["steps"]
    source = live / "summary.json"
    summary = json.loads(source.read_bytes())
    require(summary["mode"] == "live" and summary["complete"] is True and
            steps == 50 and len(games) == len(set(games)) == 25 and
            set(games) == set(summary["captures"]) and summary["counts"]["commands"] == 1250 and
            summary["identity"]["config"] == digest(config) and summary["identity"]["official_builds"] == digest(PINS)
            and summary["identity"]["runner"] == digest(ROOT / "tests/bench/v21_quotient_live.py"),
            "incomplete or changed official trial")
    bundle = (config.parent / profile["bundle"]).resolve(strict=True)
    verify_bundle(bundle, games)
    sys.path.insert(0, str((config.parent / profile["python_site"]).resolve(strict=True)))
    output.mkdir(exist_ok=False, parents=True)
    save(output / "attempt.json", dict(source_sha256=digest(source), code=digest(Path(__file__)),
                                      config=digest(config), captures=summary["captures"]))
    records = []
    for game in games:
        path = live / "public" / (game + ".jsonl.gz")
        require(digest(path) == summary["captures"][game], f"modified capture {game}")
        events = read_trial(path, steps)
        selected = [index for index, (issue, _, _) in enumerate(events)
                    if issue.command != RESET and issue.record["decision"]["lift_decision"]]
        require(len(selected) == summary["by_game"][game]["counts"]["lift_decisions"], "unaccounted decisions")
        for index in selected:
            result = contrast(game, events, index, bundle, output)
            records.append(result)
            print(game, result["step"], result["status"], result.get("counts", {}), flush=True)
    require(len(records) == summary["counts"]["lift_decisions"], "missing interventions")
    counts = summarize(records)
    save(output / "summary.json", dict(mode="paired_sdk_intervention", complete=True,
         original_sha256=digest(source), counts=counts, pairs=records))
    print(json.dumps(counts, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("live", type=Path)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args()
    run(arguments.config, arguments.live, arguments.output)
