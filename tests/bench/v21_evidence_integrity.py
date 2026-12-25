"""Audit public archives against Julia concrete edits. Never launch games or read game internals."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
OLDER = ROOT / "docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence"
NEWER = ROOT / "docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence"
BATCHES = {"first": OLDER, "second": OLDER, "third": OLDER, "frontier": NEWER, "integrated": NEWER}
SUITE = tomllib.loads((ROOT / "config/acceptance/arc_public25.toml").read_text())["game_ids"]
JULIA = Path(__file__).with_suffix(".jl")


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def frame_bytes(frame):
    check(isinstance(frame, list) and len(frame) == 64, "invalid frame height")
    pixels = bytearray()
    for scanline in frame:
        check(isinstance(scanline, list) and len(scanline) == 64
              and all(type(pixel) is int for pixel in scanline), "invalid scanline")
        pixels.extend(scanline)
    return bytes(pixels)


def reconstruct(before, after, encoded):
    edits = bytes.fromhex(encoded)
    check(len(edits) % 4 == 0, "truncated edit")
    current = bytearray(before)
    for offset in range(0, len(edits), 4):
        column, row, prior, observed = edits[offset:offset + 4]
        check(column < 64 and row < 64, "edit coordinate outside frame")
        address = row * 64 + column
        check(current[address] == before[address] == prior != observed == after[address],
              "duplicate, spurious or incorrect edit")
        current[address] = observed
    check(current == after, "incomplete reconstruction")
    return len(edits) // 4


def round_trip(worker, number, command, initial, frames):
    request = " ".join(map(str, (number, *command, 64, 64, b"".join(frames).hex())))
    worker.stdin.write(request + "\n")
    worker.stdin.flush()
    reply = worker.stdout.readline()
    check(reply.endswith("\n"), "Julia did not return an entire record")
    *windows, endpoint = reply[:-1].split("|")
    if not command[0]:
        initial, frames = frames[0], frames[1:]
        check(windows and windows.pop(0) == initial.hex(), "reset not anchored")
    check(len(windows) == len(frames), "missing or reordered public window")
    previous = initial
    counts = []
    for frame, edits in zip(frames, windows, strict=True):
        counts.append(reconstruct(previous, frame, edits))
        previous = frame
    changed = reconstruct(initial, previous, endpoint)
    return Counter(actions=int(bool(command[0])), windows=len(windows), empty_windows=counts.count(0),
                   window_edits=sum(counts), changed=changed, nonempty=int(changed > 0),
                   restored=int(changed == 0 and any(counts)), static=int(not any(counts)))


def check_command(value, menu):
    command = value["action"]
    check(isinstance(command, list) and len(command) == 3 and all(type(field) is int for field in command)
          and command == value["forecast"]["command"], "bad binding or mismatched forecast")
    action, column, row = command
    check(action in menu, "dispatch absent from prior public menu")
    check((0 <= column < 64 and 0 <= row < 64) if action == 6 else column == row == -1,
          "invalid action coordinates")
    return tuple(command)


def check_receipt(value, command, prior_level):
    action, column, row = command
    echo = value["action_input"]
    data = {"x": column, "y": row} if action == 6 else {}
    check(type(echo["id"]) is int and echo["id"] == action and echo["data"] == data
          and all(type(coord) is int for coord in echo["data"].values()), "mismatched command echo")
    state, level, menu = value["state"], value["levels_completed"], value["available_actions"]
    check(type(level) is int and level >= 0 and state in ("NOT_FINISHED", "WIN", "GAME_OVER")
          and type(value["full_reset"]) is bool, "invalid public state")
    check(isinstance(menu, list) and all(type(item) is int and 1 <= item <= 7 for item in menu)
          and len(menu) == len(set(menu)) and (menu or state != "NOT_FINISHED"), "invalid menu")
    check(isinstance(value["frame"], list) and value["frame"], "missing public frame")
    frames = tuple(map(frame_bytes, value["frame"]))
    if not action:
        check(state == "NOT_FINISHED", "reset did not restore play")
        reason = "anchor"
    elif value["full_reset"]:
        reason = "full_reset"
    elif state != "NOT_FINISHED":
        reason = "terminal"
    elif level != prior_level:
        reason = "level_change"
    elif action == 7:
        reason = "undo"
    else:
        reason = "continuous"
    return state, level, menu, frames, reason


def audit_capture(path, worker, stats, conflicts):
    expected, number, menu = "reset", 0, []
    level = initial = adjacent = None
    five_steps = Counter()
    with gzip.open(path, "rb") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                event = json.loads(line)
                kind, index, value = event["kind"], event["number"], event["value"]
                check(kind == expected and type(index) is int and index == number + int(kind == "dispatch")
                      and isinstance(value, dict), f"expected {expected}, step {number}")
                if kind == "reset":
                    check(value["initial"] is (initial is None), "reset identity")
                    command, expected = (0, -1, -1), "receipt"
                elif kind == "dispatch":
                    command = check_command(value, menu)
                    number, expected = index, "receipt"
                elif kind == "receipt":
                    state, level, menu, frames, reason = check_receipt(value, command, level)
                    result = round_trip(worker, number, command, initial, frames)
                    stats["protocol"]["receipts"] += 1
                    stats["protocol"]["clicks"] += int(command[0] == 6)
                    stats["boundaries"][reason] += 1
                    if reason == "anchor":
                        stats["protocol"]["reset_internal_windows"] += result["windows"]
                        stats["protocol"]["reset_internal_edits"] += result["window_edits"]
                        adjacent = None
                    else:
                        stats["all"].update(result)
                        five_steps.update(actions=1, windows=result["windows"])
                        if reason == "continuous":
                            stats["comparable"].update(result)
                            five_steps.update(continuous=1, changed=result["changed"], changed_steps=result["nonempty"])
                            stats["protocol"]["comparable_clicks"] += int(command[0] == 6)
                            conflicts.append((number, level, initial, command, adjacent, frames, result["changed"]))
                            adjacent = (command, initial, frames, result["changed"])
                        else:
                            adjacent = None
                    initial, expected = frames[-1], "settlement"
                elif kind == "settlement":
                    next_kind = {"NOT_FINISHED": "dispatch", "GAME_OVER": "reset", "WIN": "end"}[state]
                    if reason == "anchor":
                        check(not value, "scored reset")
                        expected = next_kind
                    else:
                        continuous = reason == "continuous"
                        check(value["continuous"] is continuous and value["windows"] == result["windows"]
                              and value["changed"] == (result["changed"] if continuous else 0),
                              "settlement differs from independent reconstruction")
                        expected = "window" if number % 5 == 0 else next_kind
                elif kind == "window":
                    check(value["first"] == number - 4 and value["last"] == number
                          and all(value["counts"][key] == five_steps[key]
                                  for key in ("actions", "windows", "continuous", "changed", "changed_steps")),
                          "inconsistent five-step aggregate")
                    five_steps.clear()
                    stats["protocol"]["five_step_checks"] += 1
                    expected = next_kind
                else:
                    raise ValueError("trailing event")
            except (KeyError, TypeError, ValueError, OverflowError) as error:
                raise ValueError(f"{path}:{line_number}: {error}") from error
    check(number == 300 and expected in ("dispatch", "reset", "end"), f"incomplete capture {path}")


def compare_inputs(capture, observations, totals, witnesses):
    """Keep groups local to one capture. Equalities compare full bytes, not hashes."""
    histories = {
        "command": lambda adjacent: None,
        "previous_count": lambda adjacent: adjacent[3] if adjacent else -1,
        "previous_count_and_binding": lambda adjacent: adjacent and (adjacent[3], adjacent[0][1:]),
        "previous_command": lambda adjacent: adjacent and adjacent[0],
        "previous_endpoint": lambda adjacent: adjacent and adjacent[:2],
        "previous_windows": lambda adjacent: adjacent,
    }
    for context, refine in histories.items():
        for label in ("endpoint", "windows"):
            counts = totals[label][context]
            groups = defaultdict(Counter)
            latest = {}
            for number, level, initial, command, adjacent, frames, _ in observations:
                key = (level, initial, command, refine(adjacent))
                target = frames[-1] if label == "endpoint" else frames
                outcomes = groups[key]
                if outcomes:
                    prior_number, prior_target, prior_adjacent = latest[key]
                    counts["repeated_steps"] += 1
                    counts["repeat_last_correct"] += int(target == prior_target)
                    counts["new_outcome_on_repeat"] += int(target not in outcomes)
                    if context == "command" and target not in outcomes:
                        witnesses.append(dict(capture=capture, level=level, command=command, label=label,
                                              earlier=prior_number, later=number,
                                              previous_commands=[entry and entry[0] for entry in (prior_adjacent, adjacent)],
                                              previous_counts=[entry and entry[3] for entry in (prior_adjacent, adjacent)],
                                              previous_windows_differ=adjacent != prior_adjacent))
                latest[key] = number, target, adjacent
                outcomes[target] += 1
            for key, outcomes in groups.items():
                initial = key[1]
                size = sum(outcomes.values())
                nonempty = [count for target, count in outcomes.items()
                            if (target if label == "endpoint" else target[-1]) != initial]
                counts.update(keys=1, repeated_keys=int(size > 1), conflict_keys=int(len(outcomes) > 1),
                              conflict_steps=size if len(outcomes) > 1 else 0,
                              discordant_pairs=(size**2 - sum(count**2 for count in outcomes.values())) // 2,
                              nonempty_hindsight_correct=max(nonempty, default=0),
                              hindsight_correct=max(outcomes.values()))


def classify_prefix(capture, observations, rows, accounting):
    """Attribute published transfer errors by evidence available before dispatch."""
    screens, actions = set(), set()
    previous = defaultdict(set)
    for number, level, initial, command, _, frames, changed in observations:
        screen = level, initial
        action = screen, command[0]
        bound = screen, command
        if screen not in screens:
            scope = "new_screen"
        elif action not in actions:
            scope = "new_action"
        elif bound not in previous:
            scope = "new_binding"
        elif len(previous[bound]) == 1:
            scope = "one_outcome"
        else:
            scope = "several_outcomes"
        row = next(rows)
        check(row["capture"] == capture and int(row["step"]) == number
              and tuple(int(row[field]) for field in ("action", "column", "row")) == command
              and int(row["changed"]) == changed, "published prediction row is misaligned")
        hits, wrong = int(row["hits"]), int(row["wrong"])
        check(0 <= hits <= changed and wrong >= 0, "invalid recorded prediction")
        accounting[scope].update(actions=1, changed=changed, hits=hits, missed=changed-hits, wrong=wrong,
                                 nonempty=int(changed > 0), full=int(changed > 0 and hits == changed and wrong == 0))
        screens.add(screen)
        actions.add(action)
        previous[bound].add(frames[-1])


def audit_batch(folder, worker):
    stats = defaultdict(Counter)
    totals = {label: defaultdict(Counter) for label in ("endpoint", "windows")}
    witnesses = []
    accounting = defaultdict(Counter)
    fingerprint = sha256()
    check({path.name for path in folder.glob("*.jsonl.gz")} == {name + ".jsonl.gz" for name in SUITE}
          and len(set(SUITE)) == len(SUITE) == 25, "capture suite changed")
    published = json.loads((NEWER / "effects" / "summary.json").read_text())[folder.name]
    table = NEWER / "effects" / folder.name / "effects.tsv.gz"
    check(sha256(table.read_bytes()).hexdigest() == published["sha256"], "published table changed")
    with gzip.open(table, "rt") as recorded:
        rows = csv.DictReader(recorded, delimiter="\t")
        for name in SUITE:
            path = folder / (name + ".jsonl.gz")
            fingerprint.update(sha256(path.read_bytes()).digest())
            observations = []
            audit_capture(path, worker, stats, observations)
            compare_inputs(name, observations, totals, witnesses)
            classify_prefix(name, observations, rows, accounting)
        check(next(rows, None) is None, "extra published prediction")
    check(all(sum(counts[field] for counts in accounting.values()) == published["totals"][field]
              for field in ("changed", "hits", "wrong", "nonempty", "full")), "published totals changed")
    for field in ("all", "comparable"):
        counts = stats[field]
        check(counts["actions"] == counts["static"] + counts["restored"] + counts["nonempty"],
              "incomplete action partition")
    for groups in totals.values():
        for counts in groups.values():
            check(counts["keys"] + counts["repeated_steps"] == stats["comparable"]["actions"],
                  "missing comparison")
    print(folder.name, dict(stats["comparable"]), dict(totals["endpoint"]["command"]), file=sys.stderr)
    return dict(**stats, context=totals, transfer_by_prefix=accounting, witnesses=witnesses,
                capture_sha256=fingerprint.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--julia", default="julia", help="Native Julia executable")
    options = parser.parse_args()
    with subprocess.Popen([options.julia, "--startup-file=no", str(JULIA)], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as worker:
        result = {name: audit_batch(root / name, worker) for name, root in BATCHES.items()}
    check(worker.returncode == 0, "Julia failed")
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
