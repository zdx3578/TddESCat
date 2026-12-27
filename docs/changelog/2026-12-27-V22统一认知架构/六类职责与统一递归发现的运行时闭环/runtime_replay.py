"""逐笔校验公开归档的事前承诺、实收、双路分叉和未发提议。无环境调用。"""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path


def check(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def fingerprint(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False).encode()
    return sha256(encoded).hexdigest()


def read_stream(archive, checksum):
    check(sha256(archive.read_bytes()).hexdigest() == checksum, str(archive))
    with gzip.open(archive) as stream:
        for line in stream:
            yield json.loads(line)


def difference(before, after):
    check(len(before) == len(after) and all(len(old) == len(new)
          for old, new in zip(before, after)), "incomparable grid")
    return {(column, row, old, after[row][column])
            for row, line in enumerate(before) for column, old in enumerate(line)
            if old != after[row][column]}


def load_actions(directory, manifest, totals):
    anchors = {}
    for game, checksum in sorted(manifest["captures"].items()):
        history = read_stream(directory / "public" / (game + ".jsonl.gz"), checksum)
        prefix, before, step = [], None, 0
        for issued in history:
            receipt, settled = next(history), next(history)
            check(receipt["kind"] == "receipt" and settled["kind"] == "settlement"
                  and issued["number"] == receipt["number"] == settled["number"], "order")
            after_hash = fingerprint(receipt["value"])
            command = [0, -1, -1]
            if issued["kind"] != "reset":
                step += 1
                entry = issued["value"]
                decision = entry["decision"]
                command = decision["command"]
                check(issued["kind"] == "dispatch" and issued["number"] == step
                      and entry["action"] == command and before is not None, "issue")
                grid = bytes(color for line in before["frame"][-1] for color in line)
                check(sha256(grid).hexdigest() == entry["input"], "input")
                if decision["lift_decision"] or decision["rejected"]:
                    anchors[game, step] = (tuple(prefix), before, decision, after_hash)
            prefix.append((command, after_hash))
            before = receipt["value"]
        check(step == 50, "incomplete history")
        totals.update(games=1, actions=step)
    check(totals["games"] == 25, "missing game")
    return anchors


def compare_arm(events, name, command, prefix, before, expected_hash, totals):
    for index, (historic_command, receipt_hash) in enumerate(prefix):
        record = next(events)
        fact = record["value"]
        check(record["kind"] == "prefix" and fact["equal"] and fact["arm"] == name
              and fact["index"] == index and fact["command"] == historic_command
              and fact["receipt_sha256"] == receipt_hash, "different prefix")
        totals["prefix_checks"] += 1
    issued, received = next(events), next(events)
    check(issued["kind"] == "issue" and issued["value"] == dict(arm=name, command=command)
          and received["kind"] == "receipt" and received["value"]["arm"] == name, "wrong arm")
    output = received["value"]["value"]
    action, column, row = command
    echo = {"x": column, "y": row} if action == 6 else {}
    check(fingerprint(output) == expected_hash and action in before["available_actions"]
          and output["action_input"] == dict(id=action, data=echo)
          and output["state"] == "NOT_FINISHED" and not output["full_reset"]
          and output["levels_completed"] == before["levels_completed"], "unmatched receipt")
    return difference(before["frame"][-1], output["frame"][-1])


def review(directory):
    totals, details = Counter(), []
    source = (directory / "final" / "summary.json").read_bytes()
    anchors = load_actions(directory / "final", json.loads(source), totals)
    for folder, key, issued_name, other_name in [
            ("contrast-final", "pairs", "selected", "baseline"),
            ("withdrawn-final", "cases", "actual", "proposed")]:
        root = directory / folder
        data = json.loads((root / "summary.json").read_bytes())
        check(data["complete"] and data.get("original_sha256", data.get("source"))
              == sha256(source).hexdigest(), "wrong source")
        expected = Counter()
        for (game, step), (_, _, decision, _) in anchors.items():
            if key == "pairs" and decision["lift_decision"]:
                expected[game, step, tuple(decision["command"])] += 1
            if key == "cases":
                for rejected in decision["rejected"]:
                    expected[game, step, tuple(rejected["proposal"])] += 1
        for case in data[key]:
            location = case["game"], case["step"]
            prefix, before, decision, actual_hash = anchors[location]
            selection = key == "pairs"
            identifier = location + (tuple(case["selected" if selection else "proposed"]),)
            check(expected[identifier] > 0, "missing or repeated proposal")
            expected[identifier] -= 1
            goals = set(map(tuple, case["targets"]))
            check(goals and len(goals) == len(case["targets"])
                  and case[issued_name] == decision["command"]
                  and case[issued_name] != case[other_name], "invalid target or command")
            events = read_stream(root / case["archive"], case.get("archive_sha256", case.get("digest")))
            if selection:
                check(next(events)["kind"] == "pair" and decision["base"] == case["baseline"]
                      and case["targets"] == decision["lift_targets"], "unfrozen comparison")
            else:
                check(any(item["proposal"] == case["proposed"] and case["targets"]
                          == [cell[1:] for cell in item["targets"]] for item in decision["rejected"]),
                      "unfrozen withdrawal")
            results = {}
            for name in ((issued_name, other_name) if selection else (other_name, issued_name)):
                checksum = case["arms"][name]["receipt_sha256"]
                if name == issued_name:
                    check(checksum == actual_hash, "issued branch did not reproduce")
                results[name] = compare_arm(events, name, case[name], prefix, before, checksum, totals)
            if selection:
                check(next(events)["kind"] == "contrast", "missing contrast")
            check(next(events, None) is None, "trailing records")
            issued_edits, other_edits = results[issued_name], results[other_name]
            prediction = set(map(tuple, decision["composed"]))
            exact = prediction == issued_edits
            issued_hit, other_hit = goals <= issued_edits, goals <= other_edits
            if selection:
                totals.update(selected=1, selected_goal=int(issued_hit), baseline_goal=int(other_hit),
                              selected_only=int(issued_hit and not other_hit),
                              selected_prediction_exact=int(exact),
                              selected_only_with_inexact_prediction=int(issued_hit and not other_hit and not exact))
            else:
                totals.update(withdrawn=1, withdrawn_proposal_goal=int(other_hit))
            details.append(dict(game=location[0], step=location[1], comparison=key,
                                issued=case[issued_name], alternative=case[other_name],
                                target_count=len(goals), issued_hits=len(goals & issued_edits),
                                alternative_hits=len(goals & other_edits),
                                prediction_missing=len(issued_edits - prediction),
                                prediction_extra=len(prediction - issued_edits)))
        check(not any(expected.values()), "untested frozen proposals")
    return dict(source_sha256=sha256(source).hexdigest(), totals=dict(totals), details=details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="包含 final、contrast-final、withdrawn-final 的历史目录")
    print(json.dumps(review(parser.parse_args().archive), ensure_ascii=False, indent=2))
