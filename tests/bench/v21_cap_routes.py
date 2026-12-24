"""Compare four frozen routing views using only matched public executions."""
import argparse
from collections import Counter
from hashlib import sha256
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ARMS = ("full", "no_revision", "no_frame", "veto_only")


def events(path):
    with gzip.open(path) as stream:
        for line in stream:
            yield json.loads(line)


def encode(path, output, *, include_issued=False):
    from v21_cap_stream import observation, command_from_dispatch, require

    print("start", path.name.removesuffix(".jsonl.gz"), file=output)
    prior = pending = None
    step = 0
    for event in events(path):
        kind, value = event["kind"], event["value"]
        if kind in ("settlement", "window"):
            continue
        if kind == "reset":
            require(pending is None and event["number"] == step, "misplaced reset")
            pending = [0, -1, -1]
        elif kind == "dispatch":
            step += 1
            require(prior and pending is None and event["number"] == step, "misplaced dispatch")
            pending = command_from_dispatch(value, legal)
            menu = value["route"]["commands"]
            for item in menu:
                command_from_dispatch({"action": item}, legal)
            require(pending in menu and len(set(map(tuple, menu))) == len(menu), "invalid menu")
            commands = [pending, *menu] if include_issued else menu
            print("choose", step, *(",".join(map(str, item)) for item in commands), file=output)
        else:
            require(kind == "receipt" and pending and event["number"] == step, "misplaced receipt")
            prior, legal, aligned, pixels = observation(value, pending, prior)
            print("observe", step, aligned, *pending, *prior[2:], pixels, file=output)
            pending = None
    require(step and pending is None, "unfinished capture")



def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def integers(text):
    return tuple(map(int, text.split(",")))


def read_routes(stream, name, step, menu, prior):
    from v21_cap_stream import require

    routes = {}
    for expected in ARMS:
        source, number, arm, command, cells, scores = next(stream).rstrip("\n").split("\t")
        require((source, int(number), arm) == (name, step, expected), "misaligned frozen data")
        command = integers(command)
        target = [integers(item) for item in cells.split(";") if item]
        ranks = [integers(item) for item in scores.split(";")]
        require(len(menu) == len(ranks) and all(len(rank) == 3 for rank in ranks), "wrong score count")
        winner = ranks.index(max(ranks)) if max(ranks)[0] else 0
        require(menu[winner] == command and len(target) == ranks[winner][0], "wrong frozen choice")
        require(len(set((item[1], item[2]) for item in target)) == len(target), "duplicate target")
        for phase, column, row, before, after in target:
            require(phase == 0 and 0 <= row < len(prior) and 0 <= column < len(prior[row])
                    and prior[row][column] == before != after, "invalid frozen target")
        routes[arm] = (command, target, ranks)
    return routes


def measured(prior, receipt, command, target):
    from v21_cap_stream import observation

    frame = prior["frame"][-1]
    state = prior["state"], prior["levels_completed"], len(frame), len(frame[0])
    _, _, aligned, _ = observation(receipt, command, state)
    if not aligned:
        return None
    endpoint = receipt["frame"][-1]
    return sum(endpoint[row][column] == after for _, column, row, _, after in target)


def compare(receipts, full, control):
    selected, target, _ = full
    opponent = control[0]
    if selected == opponent:
        return "same_command", None, None
    if not target:
        return "no_full_target", None, None
    if selected not in receipts or opponent not in receipts:
        return "missing_receipt", None, None
    first = receipts[selected]
    second = receipts[opponent]
    if first is None or second is None:
        return "boundary", first, second
    if first == len(target):
        return ("both" if second == len(target) else "full_only"), first, second
    return ("control_only" if second == len(target) else "neither"), first, second


def judge(args, paths):
    from v21_cap_stream import require

    totals = Counter()
    contrasts = {arm: Counter() for arm in (*ARMS[1:], "issued", "menu_first")}
    hashes = {}
    with (args.output / "frozen.tsv").open() as stream, (args.output / "comparisons.jsonl").open("w") as report:
        for path in paths:
            name = path.name.removesuffix(".jsonl.gz")
            paired = args.interventions / path.name
            hashes[name] = {"source_sha256": digest(path), "interventions_sha256": digest(paired)}
            trials = events(paired)
            start, verified = next(trials), next(trials)
            require(start["kind"] == "start" and start["game"] == name
                    and start["source_sha256"] == hashes[name]["source_sha256"], "source mismatch")
            require(verified["kind"] == "selected" and verified["mismatch"] is None
                    and verified["expected"] == verified["matched"], "replay mismatch")
            position = changes = 0
            dispatch = prior = None
            for event in events(path):
                if event["kind"] == "dispatch":
                    dispatch = event["value"]
                if event["kind"] != "receipt":
                    continue
                receipt, step = event["value"], event["number"]
                if dispatch:
                    issued = tuple(dispatch["action"])
                    menu = list(map(tuple, dispatch["route"]["commands"]))
                    require(issued in menu and list(menu[0]) == dispatch["route"]["baseline"], "bad baseline")
                    routes = read_routes(stream, name, step, menu, prior["frame"][-1])
                    full = routes["full"]
                    selected, target, ranks = full
                    totals["issued"] += 1
                    totals["has_full_target"] += bool(target)
                    totals["full_matches_issued"] += selected == issued
                    totals["full_equals_issued_target"] += target == list(map(tuple, dispatch["route"]["target"]))
                    totals["full_matches_scores"] += ranks == list(map(tuple, dispatch["route"]["scores"]))
                    receipts = {issued: measured(prior, receipt, issued, target)}
                    if issued != menu[0]:
                        changes += 1
                        commit, outcome = next(trials), next(trials)
                        require(commit["kind"] == "commit" and outcome["kind"] == "intervention"
                                and commit["time_ns"] < outcome["time_ns"]
                                and commit["step"] == step == outcome["step"]
                                and tuple(commit["action"]) == issued == tuple(outcome["action"])
                                and tuple(commit["baseline"]) == menu[0] == tuple(outcome["baseline"])
                                and outcome["prefix_receipts"] == position, "bad command pair")
                        other = dict(outcome["header"], frame=outcome["frame"])
                        receipts[menu[0]] = measured(prior, other, menu[0], target)
                        totals["paired_receipts"] += 1
                    routes["issued"] = (issued, None, None)
                    routes["menu_first"] = (menu[0], None, None)
                    for arm, counts in contrasts.items():
                        control = routes[arm]
                        if control[1] is not None:
                            counts["target_changed"] += control[1] != target
                            counts["scores_changed"] += control[2] != ranks
                        status, actual, alternative = compare(receipts, full, control)
                        counts[status] += 1
                        if status != "same_command":
                            counts["different_command"] += 1
                            counts["two_receipts_available"] += selected in receipts and control[0] in receipts
                            row = dict(source=name, step=step, control=arm, issued=issued, baseline=menu[0],
                                       selected=selected, alternative=control[0], full_target=target,
                                       status=status, selected_hits=actual, alternative_hits=alternative)
                            print(json.dumps(row, separators=(",", ":")), file=report)
                position += 1
                prior = receipt
                dispatch = None
            require(position == verified["matched"] and changes == start["count"]
                    and next(trials, None) is None, "missing or excess interventions")
        require(next(stream, None) is None, "unused frozen routes")
    results = dict(totals=totals, contrasts=contrasts, inputs=hashes,
                   frozen_sha256=digest(args.output / "frozen.tsv"),
                   comparisons_sha256=digest(args.output / "comparisons.jsonl"))
    (args.output / "routes.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(dict(totals=totals, contrasts=contrasts), indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("julia", "capture", "output"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--interventions", type=Path, help="Also judge pairs in the archived menu-first interventions.")
    args = parser.parse_args()
    kernel = args.root / "julia/TddESCat/src/AdjacentEffects.jl"
    sys.path.insert(0, str(args.root / "tests/bench"))
    paths = sorted(args.capture.glob("*.jsonl.gz"))
    if not paths or (args.interventions and [path.name for path in paths] !=
                     sorted(path.name for path in args.interventions.glob("*.jsonl.gz"))):
        raise ValueError("missing or mismatched capture names")
    args.output.mkdir(exist_ok=False)
    with tempfile.TemporaryFile(mode="w+") as source:
        for path in paths:
            encode(path, source)
        source.seek(0)
        with (args.output / "frozen.tsv").open("w") as out:
            subprocess.run([args.julia, "--startup-file=no", Path(__file__).with_suffix(".jl"),
                            kernel, args.output / "conflicts.tsv"],
                           stdin=source, stdout=out, check=True)
    if args.interventions:
        judge(args, paths)


if __name__ == "__main__":
    main()
