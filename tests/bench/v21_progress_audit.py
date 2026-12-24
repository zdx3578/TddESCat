"""Independent public log audit. No solver, game runtime or private state required.

Commands and repeated screens are counted across all issued actions within
a reset episode. Prediction scores only cover continuous same-level steps.
Coordinates are distinct per game. Peak levels never double count a replay.
"""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import tomllib


ROOT = Path(__file__).resolve().parents[2]
COUNTERS = ("changed", "windows", "pairs", "abstractions", "revisions", "predicted", "hits",
            "continuous", "exact", "covered", "adopted", "target_hit")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked_events(path, digest):
    previous = -1
    with gzip.open(path) as stream:
        for line in stream:
            digest.update(line)
            event = json.loads(line)
            require(event["time_ns"] >= previous, "inverted event time")
            previous = event["time_ns"]
            yield event


def next_record(events, kind, step):
    event = next(events, None)
    require(event and (event["kind"], event["number"]) == (kind, step), f"expected {kind} {step}")
    return event["value"]


def decode(receipt, command):
    echoed = receipt["action_input"]
    require(echoed["id"] == command[0], "action echo")
    if command[0] == 6:
        require([echoed["data"]["x"], echoed["data"]["y"]] == command[1:], "click echo")
    images = receipt["frame"]
    height, width = len(images[0]), len(images[0][0])
    require(height and width and all(len(image) == height and all(len(row) == width for row in image)
                                    for image in images), "invalid public extent")
    return (height, width), [b"".join(map(bytes, image)) for image in images]


def edits(before, after, width):
    require(len(before) == len(after), "incomparable frames")
    if before == after:
        return set()
    delta = set()
    rebuilt = bytearray(before)
    for offset, (old, new) in enumerate(zip(before, after)):
        if old != new:
            row, column = divmod(offset, width)
            delta.add((column, row, old, new))
            rebuilt[row * width + column] = new
    require(rebuilt == after, "frame reconstruction")
    return delta


def check_score(dispatch, outcome, continuous, before, images, width):
    forecast, route = dispatch["forecast"], dispatch["route"]
    predicted = {tuple(edit[1:]) for edit in forecast["edits"] if edit[0] == 0}
    require(len(predicted) == len({edit[:2] for edit in predicted}) == forecast["predicted"],
            "duplicate or conflicting predictions")
    target = {tuple(edit[1:]) for edit in route["target"] if edit[0] == 0}
    require(len(target) == len(route["target"]) and target <= predicted, "uncommitted target")
    expected = dict(continuous=continuous, windows=len(images), adopted=route["changed"],
                    target_hit=False, exact=False, covered=False, predicted=0, hits=0, changed=0)
    extras = Counter()
    if continuous:
        actual = edits(before, images[-1], width)
        windows = [edits(left, right, width) for left, right in zip([before] + images[:-1], images)]
        claims = [(phase, tuple(edit)) for phase, *edit in forecast["edits"] if phase != 0]
        correct = sum(1 <= phase <= len(windows) and edit in windows[phase-1] for phase, edit in claims)
        covered = bool(predicted) or forecast["expects_empty"]
        hits = len(predicted & actual)
        expected.update(changed=len(actual), predicted=len(predicted), hits=hits, covered=covered,
                        exact=covered and predicted == actual, missed=len(actual)-hits,
                        wrong=len(predicted)-hits, phase_claims=len(claims), phase_hits=correct,
                        target_hit=bool(target) and target <= actual)
        size = "empty" if not actual else "single" if len(actual) == 1 else "multiple"
        extras.update({size: 1, size+"_exact": int(expected["exact"]), size+"_abstained": int(not covered),
                       size+"_edits": len(actual), size+"_hits": hits, size+"_wrong": len(predicted)-hits})
        extras.update(abstained=int(not covered), empty_forecasts=int(covered and not predicted),
                      phase_claims=len(claims), phase_hits=correct, restored=int(not actual and any(windows)),
                      missed=len(actual)-hits, wrong=len(predicted)-hits, verified_windows=len(windows))
    else:
        expected.update(pairs=0, abstractions=0, revisions=0)
        extras["boundary"] = 1
    for key, value in expected.items():
        require(outcome[key] == value, f"{key} recorded {outcome[key]} expected {value}")
    counts = Counter({key: int(outcome[key]) for key in COUNTERS})
    counts.update(actions=1, changed_steps=int(counts["changed"] > 0),
                  predicted_steps=int(counts["predicted"] > 0),
                  exact_changed=int(counts["exact"] and counts["changed"] > 0),
                  covered_changed=int(counts["covered"] and counts["changed"] > 0),
                  adopted_target_hit=counts["adopted"] * counts["target_hit"])
    return counts, extras


def audit_game(path, limit):
    digest = sha256()
    events = checked_events(path, digest)
    counts, side, pending = Counter(), Counter(), Counter()
    by_action = defaultdict(Counter)
    seen, clicks, recent = set(), set(), []
    last_command = None
    step = peak = 0
    state = None
    milestones = []
    while step < limit and state != "WIN":
        if state in (None, "GAME_OVER"):
            reset = next_record(events, "reset", step)
            require(reset["initial"] == (step == 0), "reset order")
            previous = next_record(events, "receipt", step)
            extent, frames = decode(previous, [0, -1, -1])
            require(next_record(events, "settlement", step) == {}, "nonempty reset")
            last_command = None
            recent = [(extent, frames[-1])]
            seen = set(recent)
            side["resets"] += 1
            peak = max(peak, previous["levels_completed"])
        step += 1
        dispatch = next_record(events, "dispatch", step)
        command, route = dispatch["action"], dispatch["route"]
        allowed = previous["available_actions"]
        require(previous["state"] == "NOT_FINISHED" and command[0] in allowed and 1 <= command[0] <= 7,
                "action outside public menu")
        require(len(command) == 3 and all(type(entry) is int for entry in command) and
                (all(0 <= entry < 64 for entry in command[1:]) if command[0] == 6 else command[1:] == [-1, -1]),
                "command parameters")
        require(command == dispatch["forecast"]["command"] == route["proposal"] and
                command in route["commands"] and route["changed"] == (command != route["baseline"]),
                "route differs from commitment")
        require(all(0 <= int(source) < step for source in dispatch["forecast"]["reads"]), "future read")
        receipt = next_record(events, "receipt", step)
        extent, images = decode(receipt, command)
        state, level = receipt["state"], receipt["levels_completed"]
        continuous = (command[0] != 7 and not receipt["full_reset"] and state == "NOT_FINISHED"
                      and previous["levels_completed"] == level and extent == recent[-1][0])
        outcome = next_record(events, "settlement", step)
        score, extras = check_score(dispatch, outcome, continuous, recent[-1][1], images, extent[1])
        current = extent, images[-1]
        extras.update(revisited=int(current in seen), unchanged=int(current == recent[-1]),
                      reversed=int(len(recent) == 2 and current == recent[-2] != recent[-1]),
                      consecutive=int(command == last_command),
                      reduced_menu=int(set(allowed) - {entry[0] for entry in route["commands"]} != set()),
                      new_peak=max(level-peak, 0))
        if level > peak:
            milestones.append(dict(step=step, prior_peak=peak, level=level, action=command))
            peak = level
        if command[0] == 6:
            extras["distinct_clicks"] += int(tuple(command) not in clicks)
            clicks.add(tuple(command))
        counts.update(score)
        pending.update(score)
        side.update(extras)
        by_action[str(command[0])].update(score)
        by_action[str(command[0])].update(extras)
        recent = [recent[-1], current]
        seen.add(current)
        previous, last_command = receipt, command
        if step % 5 == 0 or step == limit or state == "WIN":
            expected = dict(first=step-pending["actions"]+1, last=step, counts=dict(pending))
            require(next_record(events, "window", step) == expected, "diagnostic window mismatch")
            side["diagnostics"] += 1
            pending.clear()
    require(next(events, None) is None, "extra records")
    side.update(peak_levels=peak, wins=int(state == "WIN"), games_with_progress=int(peak > 0))
    return counts, side, by_action, milestones, digest.hexdigest()


def audit(directory):
    suite = tomllib.loads((ROOT / "config/acceptance/arc_public25.toml").read_text())["game_ids"]
    identity = json.loads((directory / "identity.json").read_bytes())
    summary = json.loads((directory / "summary.json").read_bytes())
    require(suite == identity["games"] and len(suite) == summary["complete"] == 25 and
            summary["worker_exit"] == 0 and identity["ordinary_actions"] >= 300, "incomplete suite")
    totals, extras = Counter(), Counter()
    actions, games = defaultdict(Counter), {}
    for game in suite:
        try:
            result = audit_game(directory / (game + ".jsonl.gz"), identity["ordinary_actions"])
        except Exception as error:
            raise ValueError(f"{game} {error}") from error
        counts, side, by_action, milestones, digest = result
        totals.update(counts)
        extras.update(side)
        for action, values in by_action.items():
            actions[action].update(values)
        games[game] = dict(counts={**counts, **side}, milestones=milestones, uncompressed_sha256=digest)
    require(summary["totals"] == dict(totals) and summary["issued"] == totals["actions"] and
            all(summary[key] == extras[key] for key in ("peak_levels", "wins", "resets")), "run totals")
    require(set(summary["by_action"]) == set(actions) and
            all({key: values[key] for key in totals} == summary["by_action"][action]
                for action, values in actions.items()), "action totals")
    return dict(totals={**totals, **extras}, by_action=actions, games=games)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = audit(args.capture)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report["totals"], sort_keys=True))
