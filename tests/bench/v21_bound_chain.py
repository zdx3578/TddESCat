"""Test new multi-click bindings of proven trajectories, separately from cold exploration."""
import argparse
from collections import Counter, defaultdict
import gzip
from importlib.metadata import version
import json
import logging
from pathlib import Path

from arc_agi import Arcade, OperationMode

from v21_progress_transfer import PublicRuns, sources
from v21_transfer_audit import index_receipt
from v21_progress_causes import digest, fingerprint
from v21_adjacent_interventions import archive, load, require


class BindingRuns(PublicRuns):
    def __init__(self, arcade, ledger):
        super().__init__(arcade, ledger)
        self.frames = {}
        self.observations = {}
        self.levels = {}

    def store(self, header, images):
        mark = super().store(header, images)
        if mark not in self.frames:
            self.frames[mark] = images[-1].copy()
            self.levels[mark] = header["levels_completed"]
            visible = {key: value for key, value in header.items() if key != "action_input"}
            self.observations[mark] = fingerprint(visible, images)
        return mark


def plans(causes, composed, summary):
    """Replace dependent single stages by a verified concatenation. Never read substitution results."""
    checked = load(composed / "summary.json")
    require(checked["causes_sha256"] == digest(causes / "summary.json") and
            checked["composition_sha256"] == digest(composed / "composition.jsonl.gz"), "composition origin")
    with gzip.open(composed / "composition.jsonl.gz") as stream:
        confirmed = [{key: value for key, value in row.items() if key not in ("kind", "time_ns")}
                     for row in map(json.loads, stream) if row["kind"] == "result"]
    require(confirmed == checked["results"], "composition records")
    joined = {row["game"]: row for row in confirmed if row["verified"]}
    stages = defaultdict(list)
    for case, _, marks in sources(causes, summary):
        if case["result"] == "single_deletion_irreducible":
            stages[case["game"]].append((case, marks))
    for game, records in stages.items():
        commands = [command for case, _ in records for command in case["actions"]]
        expected = [mark for _, marks in records for mark in marks]
        arrivals = []
        length = 0
        for case, _ in records:
            length += len(case["actions"])
            arrivals.append([length, case["level"]])
        if len(records) > 1:
            require(game in joined and joined[game]["actions"] == commands and
                    [[point["end"], point["level"]] for point in joined[game]["checkpoints"]] == arrivals,
                    "unverified junction")
        yield game, commands, expected, arrivals


def region_candidates(screen, command):
    """Same-value four-connected addresses and adjacent addresses of a different value."""
    require(screen.shape == (64, 64), "unverified screen coordinates")
    _, origin_column, origin_row = command
    value = int(screen[origin_row, origin_column])
    queue = [(origin_column, origin_row)]
    interior, exterior = set(queue), set()
    for column, row in queue:
        for point in ((column-1, row), (column+1, row), (column, row-1), (column, row+1)):
            horizontal, vertical = point
            if not (0 <= horizontal < 64 and 0 <= vertical < 64) or point in interior:
                continue
            if screen[vertical, horizontal] == value:
                interior.add(point)
                queue.append(point)
            else:
                exterior.add(point)
    interior.remove((origin_column, origin_row))
    return value, sorted(interior), sorted(exterior)


def distance(point, origin):
    return sum(abs(left-right) for left, right in zip(point, origin))


def dimensions(point, origin):
    return tuple(left != right for left, right in zip(point, origin))


def preferred(point, origin, supported=None):
    axes = dimensions(point, origin)
    return (sum(axes), supported is not None and axes != dimensions(supported, origin),
            -distance(point, origin), point)


def compare(runner, game, target, source, trace, commands, stage):
    """Commit all commands before the first intervention. Validate two fresh sessions."""
    changed = [position for position, (old, new) in enumerate(zip(source, commands)) if old != new]
    require(changed and len(source) == len(commands) and
            all(source[position][0] == commands[position][0] == 6 for position in changed),
            "expected changed click bindings")
    trial = runner.costs["sessions"] + 1
    pair = [runner.run(game, target, commands, stage, trace, min(changed)+1) for _ in range(2)]
    status, observed = pair[0]
    require(pair[0] == pair[1] and status in ("below", "reached", "boundary"), "incomparable probe")
    different = [position for position, (prior, actual) in enumerate(zip(trace, observed))
                 if runner.observations[prior] != runner.observations[actual]]
    if len(trace) != len(observed):
        different.append(min(len(trace), len(observed)))
    return dict(trial=trial, stage=stage, actions=commands, status=status,
                changed=[position+1 for position in changed], executed=len(observed)-1,
                different=different, arrivals=[[position, runner.levels[current]]
                    for position, current in enumerate(observed) if position and
                    runner.levels[current] > runner.levels[observed[position-1]]]), observed


def assess(runner, game, source, expected, arrivals):
    target = arrivals[-1][1]
    original = runner.run(game, target, source, "reference")
    status, trace = original
    require(original == runner.run(game, target, source, "repeat") and status == "reached" and
            trace[1:] == expected, "reference failed to reproduce archived replies")
    require([[position, runner.levels[current]] for position, current in enumerate(trace) if position
             and runner.levels[current] > runner.levels[trace[position-1]]] == arrivals, "wrong milestones")
    positions = [position for position, action in enumerate(source) if action[0] == 6]
    report = dict(game=game, source=source, arrivals=arrivals, clicks=len(positions), probes=[])
    if not positions:
        report["scope"] = "no_parameters"
        require(runner.run(game, target, source, "closing") == original, "original reference drift")
        return report
    original_addresses = {tuple(source[position][1:]) for position in positions}
    candidates, boundaries, readings = {}, {}, []
    for position in positions:
        value, inside, outside = region_candidates(runner.frames[trace[position]], source[position])
        interior = [point for point in inside if point not in original_addresses]
        boundaries[position] = [point for point in outside if point not in original_addresses]
        candidates[position] = interior + boundaries[position]
        readings.append(dict(position=position+1, value=value, area=len(inside)+1,
                             interior_options=len(interior), boundary_options=len(boundaries[position])))
    report["readings"] = readings
    archive(runner.ledger, "bindings", game=game, source=source, readings=readings, arrivals=arrivals)
    used = set(original_addresses)

    def priority(position, point, supported=None):
        # A different visible value can still act on the same control.
        # Preserve the strongest relation available, then minimize the
        # change across the boundary if its necessity remains unresolved.
        origin = source[position][1:]
        if point in boundaries[position]:
            return (1, sum(dimensions(point, origin)), distance(point, origin), point)
        return (0, *preferred(point, origin, supported))

    def propose(reserved, previous=None):
        commands = source.copy()
        for position in positions:
            supported = previous[position][1:] if previous else None
            remaining = [point for point in candidates[position] if point not in reserved]
            if not remaining:
                return None
            chosen = min(remaining, key=lambda point: priority(position, point, supported))
            commands[position] = [6, *chosen]
        return commands

    def test(commands, stage):
        observation, observed = compare(runner, game, target, source, trace, commands, stage)
        observation["outside_region"] = [position+1 for position in positions
                                         if tuple(commands[position][1:]) in boundaries[position]]
        report["probes"].append(observation)
        used.update(tuple(command[1:]) for command in commands if command[0] == 6)
        return observation, observed

    commands = propose(used)
    rejected = defaultdict(set)
    while commands:
        outcome, _ = test(commands, "initial" if not rejected else "revised")
        if outcome["status"] == "reached" and not outcome["different"]:
            report["certified"] = outcome["trial"]
            break
        # Locate the first differing observation, then isolate that binding
        # against the complete original prefix AND suffix before excluding it.
        position = outcome["different"][0] - 1
        if position not in positions:
            report["unresolved"] = "difference_after_unchanged_action"
            break
        isolated = source.copy()
        isolated[position] = commands[position]
        check, _ = test(isolated, "isolate")
        if not check["different"] or check["different"][0] != position+1:
            report["unresolved"] = "interaction_between_bindings"
            break
        rejected[position].add(tuple(commands[position][1:]))
        remaining = [point for point in candidates[position] if point not in rejected[position]]
        if not remaining:
            report["unresolved"] = "region_exhausted"
            break
        next_point = min(remaining, key=lambda point: priority(position, point))
        commands = commands.copy()
        commands[position] = [6, *next_point]
    if not commands:
        report["unresolved"] = "no_complete_rebinding"
    if "certified" in report:
        # One prospective test with no coordinate previously tried in this experiment.
        unseen = propose(used, commands)
        if unseen:
            report["prospective"] = test(unseen, "unseen")[0]["trial"]
        # Vary only one binding of the validated chain. Keep every other binding,
        # including earlier verified advances, exactly as issued in that chain.
        reference = runner.run(game, target, commands, "control_reference")
        require(reference[0] == "reached" and len(reference[1]) == len(trace) and
                all(runner.observations[left] == runner.observations[right]
                    for left, right in zip(reference[1], trace)), "lost positive reference")
        for position in positions:
            origin, bound = source[position][1:], commands[position][1:]
            contrast = [point for point in boundaries[position] if point != tuple(bound)]
            if not contrast:
                continue
            def rank(point):
                axes = dimensions(point, origin)
                return (sum(axes), axes != dimensions(bound, origin),
                        abs(distance(point, origin)-distance(bound, origin)), distance(point, bound), point)
            outside = min(contrast, key=rank)
            control = commands.copy()
            control[position] = [6, *outside]
            observation, _ = compare(runner, game, target, commands, reference[1], control, "outside")
            report["probes"].append(observation)
            used.add(outside)
            # Restore only the disputed relation. Find an address that has
            # never been issued in this experiment, keeping every other binding.
            if observation["status"] == "below":
                alternatives = [point for point in candidates[position]
                                if point not in used and point not in boundaries[position]]
                if alternatives:
                    chosen = min(alternatives, key=lambda point: priority(position, point, bound))
                    revised = control.copy()
                    revised[position] = [6, *chosen]
                    recovery, _ = compare(runner, game, target, commands, reference[1], revised, "repair")
                    recovery["counterexample"] = observation["trial"]
                    report["probes"].append(recovery)
                    used.add(chosen)
        require(runner.run(game, target, commands, "control_closing") == reference,
                "control reference drift")
    require(runner.run(game, target, source, "closing") == original, "original reference drift")
    return report


def verify(directory):
    """Rebuild commitments, action echoes, effects and counts from the public evidence."""
    summary = load(directory / "summary.json")
    path = directory / "bindings.jsonl.gz"
    require(digest(path) == summary["ledger_sha256"], "ledger changed")
    headers, screens, trials = {}, {}, {}
    pending = None
    results = []
    totals = Counter()
    with gzip.open(path) as stream:
        for event in map(json.loads, stream):
            kind = event["kind"]
            if kind == "commit":
                require(not pending and event["serial"] == len(trials)+1, "commit order")
                pending = event
            elif kind == "receipt":
                require(pending, "receipt before commitment")
                index_receipt(event, headers, screens)
            elif kind == "outcome":
                require(pending and pending["serial"] == event["serial"]
                        and pending["time_ns"] <= event["time_ns"], "outcome sequence")
                trace = event["receipt_indices"]
                actions = pending["actions"]
                target = pending["level"]
                require(trace and headers[trace[0]]["action_input"]["id"] == 0
                        and event["matched"] == pending["prefix_receipts"], "bad prefix")
                for position, index in enumerate(trace[1:]):
                    action, column, row = actions[position]
                    before = headers[trace[position]]
                    require(before["levels_completed"] < target and before["state"] == "NOT_FINISHED"
                            and (not position or not before["full_reset"])
                            and action in before["available_actions"], "illegal continuation")
                    data = dict(x=column, y=row) if action == 6 else {}
                    require(headers[index]["action_input"] == dict(id=action, data=data), "wrong binding")
                final = headers[trace[-1]]
                reached = final["levels_completed"] >= target
                require(event["peak"] == max(headers[index]["levels_completed"] for index in trace)
                        and (event["status"] == "reached") == reached and len(trace) <= len(actions)+1
                        and (event["status"] != "below" or len(trace) == len(actions)+1), "wrong verdict")
                totals.update(sessions=1, receipts=len(trace), actions=len(trace)-1,
                              frames=sum(screens[index][0][0] for index in trace))
                trials[event["serial"]] = (pending["game"], pending["variant"], actions, trace, event["status"])
                pending = None
            elif kind == "result":
                results.append({key: value for key, value in event.items() if key not in ("kind", "time_ns")})
            else:
                require(kind == "bindings" and not pending, "unknown ledger entry")
    require(results == summary["results"] and not pending, "incomplete evidence")
    for result in results:
        game = result["game"]
        originals = [trial for trial in trials.values() if trial[0] == game
                     and trial[1] in ("reference", "repeat", "closing")]
        require(len(originals) == 3 and all(test[2:] == originals[0][2:] for test in originals)
                and originals[0][4] == "reached", "unstable reference")
        for probe in result["probes"]:
            serial = probe["trial"]
            test = trials[serial]
            require(test == trials[serial+1] and test[:3] == (game, probe["stage"], probe["actions"])
                    and test[4] == probe["status"], "unstable trial")
            reference = trials[result["certified"]] if probe["stage"] in ("outside", "repair") else originals[0]
            modified = [position for position, (old, new) in enumerate(zip(reference[2], test[2]), 1)
                        if old != new]
            require(modified == probe["changed"] and reference[3][:min(modified)] == test[3][:min(modified)],
                    "incorrect intervention prefix")
            def observation(index):
                return screens[index], {key: value for key, value in headers[index].items()
                                        if key != "action_input"}
            different = [position for position, (left, right) in enumerate(zip(reference[3], test[3]))
                         if observation(left) != observation(right)]
            if len(reference[3]) != len(test[3]):
                different.append(min(len(reference[3]), len(test[3])))
            require(different == probe["different"], "wrong effect")
            totals["paired_interventions"] += 1
    require([totals[key] for key in ("sessions", "actions", "frames")] ==
            [summary["costs"][key] for key in ("sessions", "sdk_actions", "public_frames")], "cost mismatch")
    return dict(**totals, unique_receipts=len(headers))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    for name in ("causes", "composed", "bundle", "output"):
        parser.add_argument("--"+name, type=Path)
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(verify(args.verify)))
        return
    if not all((args.causes, args.composed, args.bundle, args.output)):
        parser.error("execution requires --causes, --composed, --bundle and --output")
    summary = load(args.causes / "summary.json")
    pins = load(Path(__file__).resolve().parents[2] / "config/official-public25-sources.json")
    require(digest(args.bundle / "offline_public_games_manifest.json") == summary["catalog_sha256"] ==
            pins["catalog_sha256"], "different build catalog")
    require({name: version(name) for name in summary["sdk"]} == summary["sdk"], "different SDK")
    for game, hashes in pins["games"].items():
        name, revision = game.split("-")
        folder = args.bundle / "environment_files" / name / revision
        require(digest(folder / (name+".py")) == hashes["source_sha256"] and
                digest(folder / "metadata.json") == hashes["metadata_sha256"], "different public build")
    args.output.mkdir(parents=True, exist_ok=False)
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(args.bundle / "environment_files"),
                    recordings_dir=str(args.output / "sdk"), logger=logging.getLogger("bindings"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "offline SDK required")
    ledger_path = args.output / "bindings.jsonl.gz"
    results, totals = [], Counter()
    with gzip.open(ledger_path, "xt", encoding="utf-8") as ledger:
        runner = BindingRuns(arcade, ledger)
        for plan in plans(args.causes, args.composed, summary):
            result = assess(runner, *plan)
            archive(ledger, "result", **result)
            results.append(result)
            totals.update(chains=1, click_chains=int(bool(result["clicks"])), clicks=result["clicks"],
                          certified=int("certified" in result))
            for probe in result["probes"]:
                stage = probe["stage"]
                totals[stage] += 1
                totals[stage+"_"+probe["status"]] += 1
                totals[stage+"_same_observations"] += int(not probe["different"])
            print(result["game"], result["clicks"], result.get("unresolved", "checked"),
                  Counter((item["stage"], item["status"]) for item in result["probes"]), flush=True)
    report = dict(causes_sha256=digest(args.causes/"summary.json"),
                  composed_sha256=digest(args.composed/"summary.json"), source_sha256=digest(Path(__file__)),
                  sdk=summary["sdk"], catalog_sha256=summary["catalog_sha256"],
                  ledger_sha256=digest(ledger_path), costs=runner.costs, totals=totals, results=results)
    (args.output/"summary.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(dict(costs=runner.costs, totals=totals, checked=verify(args.output))))


if __name__ == "__main__":
    main()
