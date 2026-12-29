"""Independent scoring of complete-command support, old answers and precommitted frequency estimates."""
import argparse
from collections import Counter
from fractions import Fraction
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import digest, require
from scripts.v22_partial_roles import compile_roles, partitions
from scripts.v22_reader_isolation import load
from scripts.v22_sdk_branches import read_arm
from scripts.v22_transfer_scope import predict, target_key
from scripts.v22_whole_role import edits
from scripts.v22_whole_trials import inspect, seal, source_prefix


def archive_equivalence(directory):
    """Replay each previously sealed exhaustive comparison with demand projection."""
    panels, request, issued = [load(directory, n) for n in ("panels", "binding", "scope-components")]
    require(issued["training"] == file_digest(directory/"panels.json") and
            issued["application"] == file_digest(directory/"binding.json"), "foreign exhaustive comparison")
    results = []
    for hashed, group in zip((False, True), issued["answers"], strict=True):
        require(group["hashed"] is hashed, "different partition")
        totals = Counter()
        for (k, active, training, target), recorded in zip(
                partitions(panels, request, issued["n"], hashed), group["plans"], strict=True):
            prior, all_rules = compile_roles(training)
            full = predict(prior, all_rules, target)
            require(k == recorded["k"] and active == recorded["active"] and digest(training) == recorded["training"]
                    and full == recorded["claims"] and all_rules == recorded["rules"], "altered exhaustive program")
            current, rules = compile_roles(training, application=target)
            projected = predict(current, rules, target)
            require(semantics(full, all_rules) == semantics(projected, rules), "different paid-role support")
            totals.update(commands=len(target["commands"]), full_rules=len(all_rules), applied_rules=len(rules),
                          full_keys=sum(len(r["proof"]["keys"]) for r in all_rules),
                          applied_keys=sum(len(r["proof"]["keys"]) for r in rules), uses=len(projected))
            totals.update(c["status"] for c in projected)
        results.append(dict(hashed=hashed, **totals))
    return results


def semantics(claims, rules):
    """Bind all members and original events; program identifiers change with pruning."""
    lookup = {r["id"]: r for r in rules}
    output = []
    for row in claims:
        r = lookup[row["rule"]]
        events = r["proof"]["events"]
        output.append(dict(command=row["command"], members=row["members"], before=row["before"], new=row["new"],
                           after=row["after"], status=row["status"], shape=r["shape"], key=r["key"],
                           support=[events[i-1] for i in row["support"]]))
    return output


def actuals(directory, game, prefix, cohort=True):
    plan = load(directory, "plan")
    meta = load(directory, "receipts") if cohort else load(directory, "outcomes")["trials"]
    stamp = file_digest(directory/"plan.json")
    items = {}
    for i, (cmd, row) in enumerate(zip(plan["commands"], meta, strict=True), 1):
        path = directory/((directory.name+"-" if cohort else "")+f"trial-{i:03d}.jsonl.gz")
        record, response = read_arm(game, prefix, tuple(cmd), path, stamp)
        require(record == row, "unpaid answer or crossed assignment")
        items[tuple(cmd)] = response["frame"] if row["status"] == "aligned" else None
    require(len(items) == len(meta) and stamp == file_digest(directory/"plan.json"), "duplicate or altered plan")
    return items


def common_and_residual(frame, answers, common):
    counts = Counter(commands=len(answers), unknown=0, complete=0, shared=0, crossed=0, missing=0)
    basis = set(map(tuple, common))
    residual, trajectories = Counter(), Counter()
    for cmd, frames in answers.items():
        if not frames:
            counts["unknown"] += 1
            continue
        actual = set(map(tuple, edits(frame, frames[-1])))
        extra = actual-basis
        absent = basis-actual
        trajectory = tuple(tuple(map(tuple, edits(a, b))) for a, b in zip([frame]+frames[:-1], frames, strict=True))
        residual[tuple(sorted(extra))] += 1
        trajectories[trajectory] += 1
        counts.update(complete=actual == basis, shared=not absent, crossed=len(extra), missing=len(absent))
    return dict(**counts, residuals=len(residual), windows=len(trajectories),
                distribution=sorted([len(k), n] for k, n in residual.items()))


def historical(prior, request, issued, actual):
    """Compare old local applicability with identical-command outcomes on the next prefix."""
    old, frame = prior["frame"], request["frame"]
    responses = {tuple(a["command"]): a["frames"][-1] for a in prior["arms"]}
    claims = set(map(target_key, issued["claims"]))
    require(list(map(tuple, request["commands"])) == list(actual), "unmatched history")
    data = []
    for c, frames in actual.items():
        if frames and c in responses:
            data.append((c, set(map(tuple, edits(old, responses[c]))), set(map(tuple, edits(frame, frames[-1])))))
    before = set.intersection(*(a for c, a, b in data)) if data else set()
    after = set.intersection(*(b for c, a, b in data)) if data else set()
    same, stable = 0, 0
    for cmd, group in sorted(claims):
        if cmd in responses and actual.get(cmd):
            stable += all(old[y][x] == frame[y][x] for x, y in group)
            same += all(responses[cmd][y][x] == actual[cmd][-1][y][x] for x, y in group)
    return dict(commands=len(actual), matched=len(data), groups=len(claims), prior_held=stable, answer_held=same,
                raw_same=sum(a == b for c, a, b in data), residual_same=sum(a-before == b-after for c, a, b in data),
                pre=edits(old, frame), old=list(map(list, sorted(before))), new=list(map(list, sorted(after))))


def calibration(issued, estimates, answers, frame):
    common = None if issued["common"]["missing"] else issued["common"]["edits"]
    predictions = {tuple(row["command"]): row["edits"] for row in issued["forecasts"]}
    require(list(answers) == list(map(tuple, issued["proposal"]["held"])) ==
            [tuple(row["command"]) for row in estimates], "future assignments crossed")
    selected = Counter()
    scores = dict(whole=[], common=[], calibrated=[])
    for entry in estimates:
        cmd = tuple(entry["command"])
        answer = answers[cmd]
        n, choice = entry["n"], entry["choice"]
        require(0 <= entry["common"] <= n and 0 <= entry["whole"] <= n, "invalid empirical frequency")
        if answer is None or choice is None:
            selected["unknown" if answer is None else "withheld"] += 1
            continue
        require(choice == ("common" if entry["common"] > entry["whole"] else "whole") and n > 0,
                "unsupported preference")
        selected[choice] += 1
        observed = edits(frame, answer[-1])
        candidates = {"whole": predictions[cmd], "common": common}
        for name in scores:
            policy = choice if name == "calibrated" else name
            require(candidates[policy] is not None, "unissued empirical prediction")
            scores[name].append((Fraction(entry[policy], n), int(observed == candidates[policy])))

    def summarize(pairs):
        if not pairs:
            return None
        return dict(n=len(pairs), exact=sum(y for p, y in pairs), expected=str(sum(p for p, y in pairs)),
                    brier=str(sum((p-y)**2 for p, y in pairs)/len(pairs)))

    return dict(choice=dict(selected), scores={k: summarize(v) for k, v in scores.items()})


def verify(source, directory):
    state = inspect(source, directory)
    meta, prefix, panels, request = source_prefix(source)
    frame = request["frame"]
    prior = source/"refine"
    game = meta["game"]
    original = historical(panels[-1], load(prior, "binding"), load(prior, "scope-model"),
                          actuals(prior, game, prefix, False))
    study, held = (actuals(directory/k, game, prefix) for k in ("study", "held"))
    issued = load(directory/"study", "issued")
    fitted = load(directory/"held", "calibration")
    require(fitted["source"] == state["study"]["paid"], "foreign calibration")
    selected = calibration(issued, fitted["estimates"], held, frame)
    common = issued["common"]["edits"]
    return dict(projection=file_digest(directory/"summary.json"), original=original, archive=archive_equivalence(prior),
                study=common_and_residual(frame, study, common), held=common_and_residual(frame, held, common),
                selection=selected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--audit", required=True, type=Path)
    args = parser.parse_args()
    result = verify(args.source, args.output)
    print(seal(args.audit, result, not args.audit.exists()))
