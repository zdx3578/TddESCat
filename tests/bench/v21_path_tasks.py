"""Read historical full-task predictions, SDK dispatches and public replies. Never starts a session."""

from collections import Counter, defaultdict, deque
from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import json

import numpy as np

from tests.bench.v21_inverse_receipts import Transcript, predict
from tests.bench.v21_inverse_review_audit import Ledger, prefix_history
from tests.bench.v21_path_metrics import HORIZONS, difference
from tests.bench.v21_unseen_protocol import digest, require, save


def read(path):
    return json.loads(path.read_bytes())


def covers(chain, targets):
    """Per-stage index 0 is the binding at entry. Stability runs through the last in-scope frame."""
    result = []
    for target in targets:
        flags = [target in s for s in chain]
        first = next((i for i, yes in enumerate(flags) if yes), None)
        last_gap = max((i for i, yes in enumerate(flags) if not yes), default=-1)
        losses = [i for i in range(1, len(flags)) if flags[i-1] and not flags[i]]
        result.append(dict(site=target, first=first, stable=last_gap+1 if flags[-1] else None, losses=losses))
    return result


def image_of(stage):
    return np.array(stage["reference"], dtype=np.uint8).reshape(stage["extent"], order="F")


def locations(stage, image):
    """Decode public occupancy and independent reference pixels, with one-based slot identifiers."""
    require(image.shape == tuple(stage["extent"]), "bad stage extent")
    q = stage["question"]
    require(all(image[y, x] == ref.get("color", q["color"]) for ref in q["refs"] for x, y in ref["pixels"]),
            "invalid target reference")
    values = []
    for (x, y), group in zip(stage["sites"], stage["members"], strict=True):
        value = int(image[y, x])
        require([x, y] in group and all(image[b, a] == value for a, b in group), "member split")
        values.append(value)
    occupied = tuple(index for index, v in enumerate(values, 1) if v == q["color"])
    require(len(occupied) == len(q["start"]), "population changed")
    return occupied, values


def occurrence(stage, trial, bound):
    """A complete segment from its own sealed reference, before any actual image is read."""
    initial = image_of(stage)
    start, _ = locations(stage, initial)
    require(list(start) == stage["question"]["start"], "bad initial state")
    steps = []
    for _, image, projected, row in predict(stage, trial):
        occupied, member_values = locations(stage, image)
        require(list(occupied) == projected and member_values == row["values"], "inconsistent task path")
        steps.append((row["command"], occupied, member_values, image, row["side"]))
    require(steps and len(steps) == len(trial["steps"]), "missing precommitment")
    return stage, steps, initial, start, bound


def segments(frozen):
    stages = frozen["stages"]
    cases = [("first", "goal", int(stages["initial"]["before"]), [("initial", stages["initial"])])]
    for trial in frozen["probes"]:
        cases.append((trial["name"], trial["kind"], int(stages["joint"]["before"]), [("joint", trial)]))
    for index in range(1, 4):
        cases.append((f"rebind-{index}", "rebind", 0,
                      [(name, stages[name]) for name in ("initial_rebound", "joint_rebound")]))
    return [(name, kind, anchor, [occurrence(stages[key], trial, key) for key, trial in plans])
            for name, kind, anchor, plans in cases]


def facts(rows, levels):
    """Score the commitment over the tested segment only. Prefix costs are reported separately."""
    require(rows and len(rows) == len(levels), "inconsistent public progress")
    return dict(actions=len(rows), member_all=all(r["member"] for r in rows),
                single_return=sum(r["frames"] == 1 for r in rows), transitions=sum(levels),
                comparable_screen_all=all(r["screen"] for r, changed in zip(rows, levels, strict=True) if not changed)
                if not all(levels) else None,
                first_screen_all=all(r["screen"] for r in rows),
                first_screen_error=next((i for i, row in enumerate(rows, 1) if not row["screen"]), None))


def historical(folder, capture, catalog):
    record = folder / "committed.json.gz"
    data = gzip.decompress(record.read_bytes()) if record.exists() else (folder / "committed.json").read_bytes()
    frozen = json.loads(data)
    summary = read(folder / "summary.json")
    raw = folder / "interventions.jsonl.gz"
    require(sha256(data).hexdigest() == summary["sealed"] and digest(raw) == summary["ledger"]
            and summary["catalog"] == catalog["catalog_sha256"] and summary["sdk"] == catalog["sdk"]
            and frozen["source"] == digest(capture) and summary["game"] == capture.name.removesuffix(".jsonl.gz"),
            "input identity changed")
    trials = segments(frozen)
    prefix = prefix_history(capture, max(anchor for _, _, anchor, _ in trials))
    reports, horizons, groups = {}, defaultdict(Counter), defaultdict(Counter)
    with gzip.open(raw) as stream:
        book = Transcript(stream)
        for name, kind, anchor, plans in trials:
            require(name not in reports, "duplicate session")
            header, frame = book.begin(name, anchor, summary["sealed"], prefix)
            index = anchor
            trial_rows, increases, details = [], [], []
            for stage, steps, initial, start, key in plans:
                require(np.array_equal(frame, initial), "different declared starting image")
                previous = header["levels_completed"]
                chain = [start]
                for n, (cmd, wanted, colours, predicted, side) in enumerate(steps, 1):
                    require(previous == header["levels_completed"] and header["state"] == "NOT_FINISHED"
                            and sorted(header["available_actions"]) == sorted(stage["menu"]),
                            "cannot dispatch here")
                    index += 1
                    header, frames = book.sample(name, index, cmd, header, n)
                    observed = np.asarray(frames[0])
                    state, actual = locations(stage, observed)
                    chain.append(state)
                    require(state == wanted and actual == colours, "occupancy or physical member mismatch")
                    complete = list(state) == stage["question"]["targets"]
                    advanced = header["levels_completed"] - previous
                    require(advanced == int(complete) and (not advanced or n == len(steps)) and
                            len(frames) == 1 + advanced and not header["full_reset"], "unexpected stage crossing")
                    fault = difference(predicted, observed)
                    trial_rows.append(dict(step=index-anchor, stage=key, depth=n, frames=len(frames), member=True,
                                           screen=side != "unknown" and fault is None, side=side, error=fault))
                    increases.append(advanced)
                    frame = np.asarray(frames[-1])
                details.append(dict(stage=key, actions=len(steps), reached=bool(increases[-1]),
                                    targets=covers(chain, stage["question"]["targets"])))
            book.take("finish", trial=name)
            summary_row = facts(trial_rows, increases)
            reports[name] = dict(kind=kind, stages=details, scores=summary_row,
                                 errors=[r for r in trial_rows if not r["screen"]])
            groups[kind].update(sessions=1, transitions=sum(increases), actions=len(trial_rows),
                                all_members=int(summary_row["member_all"]),
                                all_first_screens=int(summary_row["first_screen_all"]))
            for span in (*HORIZONS, "task"):
                n = len(trial_rows) if span == "task" else span
                if n > len(trial_rows):
                    continue
                stats = facts(trial_rows[:n], increases[:n])
                horizons[str(span)].update(eligible=1, actions=n, all_members=int(stats["member_all"]),
                                            all_first_screens=int(stats["first_screen_all"]),
                                            transitions=stats["transitions"])
        require(next(book.rows, None) is None and summary["costs"] == book.costs
                and set(summary["trials"]) == set(reports), "incomplete task ledger")
    return dict(commit=summary["commit"], seal=summary["sealed"], ledger=summary["ledger"], costs=book.costs,
                by_kind=groups, horizons=horizons, trials=reports)


def hold_edges(cases, targets):
    """Reverse distance on the observed holding graph. No oracle edges or reverse commands."""
    active = {}
    incoming = defaultdict(set)
    queue = deque()
    distance = {}
    wanted = set(targets)
    for row in cases:
        origin, cmd, outcome = row["origin"], row["action"], row["outcome"]
        held, = wanted.intersection(origin)
        require(row["target"] == held and (origin, cmd) not in active, "fork collision")
        active[origin, cmd] = row
        if held in outcome:
            if set(outcome) == wanted and outcome not in distance:
                queue.append(outcome)
                distance[outcome] = 0
            incoming[outcome].add(origin)
    while queue:
        state = queue.popleft()
        for start in incoming[state]:
            if start not in distance:
                distance[start] = distance[state]+1
                queue.append(start)
    costs, classes, remaining = Counter(), Counter(), Counter()
    for start in {s for s, _ in active}:
        remaining[distance.get(start, -1)] += 1
    for row in active.values():
        state, dest, held = row["origin"], row["outcome"], row["target"]
        d = distance.get(state, -1)
        if held not in dest:
            label = "lost"
        elif dest == state:
            label = "unchanged"
        elif d > 0 and distance.get(dest, -1) == d-1:
            label = "advance"
        else:
            label = "blocked" if dest not in distance else "nonminimal"
        require(d == row["signed_distance"] and (label == "advance") == row["signed_advance"],
                "different holding commitment")
        if label == "advance":
            require(held in state and all(held in t and distance.get(t) == d-n
                                          for n, t in enumerate(row["suffix"], 1)) and row["completed"]
                    and len(row["suffix"]) == d, "missing sustained suffix")
            costs["advance_actions"] += d
        else:
            require(not row["completed"] and len(row["suffix"]) == 1, "undeclared continuation")
        classes[label] += 1
        costs["inferred_exchange"] += int(held in dest and not row["model_fixed"])
        row["observed"] = label
    return dict(outcomes=classes, starts=sum(remaining.values()), distances=remaining, costs=costs)


def read_members(graph, stage, image, target):
    occupied, values = locations(stage, np.asarray(image))
    state = tuple(i-1 for i in occupied)
    pixels = [v for group, v in zip(graph["cells"], values, strict=True) for _ in group]
    require(set(graph["targets"]) == set(i-1 for i in target), "foreign target")
    return state, pixels


def review_members(folder, control, capture, catalog):
    start = read(folder / "sdk/start.json")
    finish = read(folder / "sdk/finish.json")
    plans = folder / "seal/plans.json.gz"
    ledger = folder / "sdk/sdk.jsonl.gz"
    frozen = gzip.decompress((control / "committed.json.gz").read_bytes())
    production = gzip.decompress((control / "production-inverse.json.gz").read_bytes())
    commitments = json.loads(frozen)
    inverse = json.loads(production)
    declared = json.loads(gzip.decompress(plans.read_bytes()))
    require(start["mode"] == "offline" and all(finish[k] == v for k, v in start.items())
            and digest(plans) == start["seal"] and digest(ledger) == finish["ledger"]
            and digest(capture) == commitments["source"] == start["capture"] == declared["capture"]
            and start["forecast"] == declared["forecast"] == sha256(frozen).hexdigest() == inverse["forecast"]
            and start["inverse"] == declared["inverse"] == sha256(production).hexdigest()
            and start["rust_binary"] == declared["binary"] == commitments["binary"]
            and start["sdk"] == catalog["sdk"] and start["catalog"] == catalog["catalog_sha256"]
            and digest(capture.parent / "identity.json") == start["base_ledger_hash"], "mismatched seals")
    stages = commitments["stages"]
    prefixes = prefix_history(capture, max(int(row["before"]) for row in stages.values()))
    by_state, sections, held, histories = {}, {}, [], {}
    joint_paths = defaultdict(set)
    initial_states = {}
    for key, stage in stages.items():
        graph = declared["studies"][key.removesuffix("_rebound")]["graph"]
        require(graph["bindings"] == stage["bindings"] and graph["cells"] == stage["members"]
                and graph["sites"] == stage["sites"] and graph["color"] == stage["question"]["color"]
                and graph["moves"] == [[i-1 for i in permutation] for permutation in stage["moves"]]
                and stage["path"] == inverse["stages"][key]["path"], "detached production graph")
        origin = image_of(stage)
        target = stage["question"]["targets"]
        initial_states[key], _ = read_members(graph, stage, origin, target)
        by_state[key] = {tuple(s): i for i, s in enumerate(graph["states"])}
    counters, counts, horizon = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    trials = defaultdict(list)
    with gzip.open(ledger) as stream:
        book = Ledger(stream)
        book.take("seal", **start)
        for batch in ("arrivals", "held"):
            for trial, job in enumerate(declared["plans"][batch]):
                ticket = dict(batch=batch, trial=trial)
                key = job["stage"]
                stage = stages[key]
                target = stage["question"]["targets"]
                graph = declared["studies"][key.removesuffix("_rebound")]["graph"]
                anchor = int(stage["before"])
                book.take("open", **ticket, anchor=anchor)
                ids = []
                for n, (command, expected, pictures) in enumerate(prefixes[:anchor+1]):
                    sample, header, frames, _ = book.receipt(command, **ticket, side="prefix", step=n)
                    require((header, frames) == (expected, pictures), "different branch prefix")
                    ids.append(sample)
                require(np.array_equal(frames[-1], image_of(stage)), "different task binding")
                counts[batch].update(sessions=1, resets=1, prefix_actions=anchor, verified_prefix_receipts=anchor+1)
                chain = [initial_states[key]]
                level = header["levels_completed"]
                readings = counters[batch]
                steps = len(job["path"])
                require(steps > 0, "empty intervention")
                action_ids = []
                for n, (choice, forecast) in enumerate(zip(job["path"], job["forecasts"], strict=True), 1):
                    cmd = forecast["command"]
                    require(cmd == graph["bindings"][choice] and cmd[0] in header["available_actions"]
                            and sorted(header["available_actions"]) == sorted(stage["menu"])
                            and header["state"] == "NOT_FINISHED" and header["levels_completed"] == level,
                            "illegal branch command")
                    sample, header, frames, _ = book.receipt(cmd, **ticket, side="test", step=n)
                    action_ids.append(sample)
                    counts[batch]["test_actions"] += 1
                    state, pixels = read_members(graph, stage, frames[0], target)
                    expected = tuple(sorted(graph["moves"][choice][i] for i in chain[-1]))
                    require(expected == state and pixels == forecast["values"]
                            and forecast["state"] == by_state[key][state], "different member answer")
                    chain.append(state)
                    completed = list(state) == graph["targets"]
                    require(header["levels_completed"] == level + int(completed)
                            and not header["full_reset"] and len(frames) == 1 + int(completed)
                            and (not completed or n == steps), "unpredicted advance")
                    readings.update(first_frames=1, windows=len(frames), transition_images=int(completed),
                                    member_reads=len(pixels))
                book.take("close", **ticket, issued=steps, after=header["levels_completed"])
                readings.update(tasks=1, member_all=1, progressed=int(completed))
                for h in (*HORIZONS, "task"):
                    if h == "task" or steps >= h:
                        horizon[f"{batch}/{h}"].update(segments=1, all_members=1,
                                                       actions=steps if h == "task" else h)
                if batch == "arrivals":
                    one_based = [tuple(i+1 for i in s) for s in chain]
                    chosen = [i+1 for i in job["path"]] == stage["path"]
                    if job["kind"] == "joint":
                        path = tuple(job["path"])
                        require(path not in joint_paths[key], "duplicate joint trial")
                        joint_paths[key].add(path)
                    row = dict(trial=trial, kind=job["kind"], length=steps, completed=completed,
                               chosen=chosen, targets=covers(one_based, target))
                    trials[key].append(row)
                else:
                    cut = job["cut"]
                    state, choice = chain[cut], job["choice"]
                    require(by_state[key][state] == job["state"] and job["path"][cut] == choice,
                            "different intervention point")
                    history = tuple(ids + action_ids[:cut])
                    require(histories.setdefault(state, history) == history, "unequal branch prehistories")
                    site = job["target"]
                    held.append(dict(trial=trial, origin=state, action=choice, outcome=chain[cut+1], target=site,
                                     suffix=chain[cut+1:], completed=completed, signed_advance=job["advances"],
                                     signed_distance=job["remaining"], model_fixed=graph["moves"][choice][site] == site))
        book.take("finish", counts=counts, samples=len(book.samples))
        require(next(book.rows, None) is None and counts == finish["counts"] and len(book.samples) == finish["samples"],
                "trailing or incomplete SDK data")
    for key, rows in trials.items():
        joint = [row for row in rows if row["kind"] == "joint"]
        selected = [row for row in joint if row["chosen"]]
        meta = inverse["stages"][key]
        require(len(selected) == 1 and int(meta["count"]) == len(joint)
                and all(row["length"] == len(meta["path"]) and row["completed"] for row in joint),
                "missing declared best plan")
        sections[key] = dict(shortest=len(joint), length=len(meta["path"]), chosen=selected[0], arrivals=rows)
    graph = declared["studies"]["joint"]["graph"]
    needed = {tuple(state) for state in graph["states"] if len(set(state).intersection(graph["targets"])) == 1}
    require(set(histories) == needed and len(held) == len(needed)*len(graph["bindings"]), "missing holding fork")
    summary = hold_edges(held, graph["targets"])
    return dict(commit=start["solver_commit"], seal=start["seal"], ledger=finish["ledger"], counts=counts,
                readings=counters, horizons=horizon, arrivals=sections, holding=summary, forks=held)


def run(evidence, output):
    folder = evidence / "inverse-review"
    name = read(folder / "sdk/start.json")["game"]
    capture = evidence / "joint/live" / (name + ".jsonl.gz")
    catalog = read(capture.parent / "identity.json")
    tested = {key: historical(evidence / key, capture, catalog) for key in ("common-control", "inverse-control")}
    comparison = review_members(folder, evidence / "inverse-control", capture, catalog)
    save(output, dict(public=digest(capture), identity=digest(capture.parent / "identity.json"),
                     interventions=tested, member_only=comparison))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.evidence, args.output)
