"""Regrade the frozen Julia/Rust control export without running the SDK or fitting a new rule."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from scripts.v21_common_actions import require, verify_purpose, verify_worker
from scripts.v21_inverse_actions import canonical
from tests.bench.v21_inverse_review_audit import prefix_history


def verify_export(stage):
    backend = stage["backend"]
    command = verify_worker(backend, stage["before"])
    i = backend["result"]["selected"] - 1
    proof = backend["input"]["proof"]
    require(verify_purpose(dict(plan=stage, backend=backend)) == stage["purpose"]
            and command == stage["steps"][0]["command"]
            and proof["initial"] == stage["question"]["start"]
            and proof["targets"] == stage["question"]["targets"]
            and proof["moves"] == stage["moves"] and proof["bindings"] == stage["bindings"]
            and proof["paths"][i] == stage["path"]
            and backend["result"]["traces"][i] == stage["trace"], "detached worker verdict")


def verify_variation(chosen, trial):
    path, alt = chosen["path"], trial["path"]
    require(len(path) == len(alt), "different length")
    changed = [i for i, (a, b) in enumerate(zip(path, alt)) if a != b]
    if trial["kind"] == "swap":
        require(len(changed) == 2 and Counter(alt) == Counter(path), "not a two-command exchange")
    if trial["kind"] == "one_binding":
        require(changed == [0], "changed more than the first binding")
    if trial["kind"] == "without_holding":
        require(alt == chosen["purpose"]["baseline"], "different no-holding plan")
    if trial["kind"] == "goal":
        require(all(chosen[key] == trial[key] for key in ("path", "steps", "trace", "goal")),
                "different selected plan")
    return changed


def point(image, p):
    x, y = p
    require(0 <= x < image.shape[1] and 0 <= y < image.shape[0], "off-screen binding")
    return int(image[y, x])


def predict(stage, trial):
    """Use only the original reference and successive permutations. No observations."""
    sites = stage["sites"]
    members = stage["members"]
    q = stage["question"]
    sizes = [len(role["start"]) for role in q.get("components", [q])]
    screen = np.asarray(stage["reference"]).reshape(stage["extent"], order="F")
    values = [point(screen, site) for site in sites]
    coords = {tuple(p) for group in members for p in group}
    require(len(coords) == sum(map(len, members))
            and all(site in group and all(point(screen, p) == value for p in group)
                    for site, group, value in zip(sites, members, values, strict=True)), "conflicting members")
    previous = q["start"]
    for key, step, projected in zip(trial["path"], trial["steps"], trial["trace"], strict=True):
        require(1 <= key <= len(stage["moves"]) and stage["bindings"][key-1] == step["command"],
                "unbound permutation")
        move = stage["moves"][key-1]
        moved = [None] * len(sites)
        for i, value in zip(move, values, strict=True):
            require(1 <= i <= len(moved) and moved[i-1] is None, "not a bijection")
            moved[i-1] = value
        previous = list(canonical([move[j-1] for j in previous], sizes))
        require(moved == step["values"] and previous == projected, "prediction contradicts permutation")
        forecast = screen.copy()
        written = set()
        for x, y, old, new in step["writes"]:
            require((x, y) not in written and point(screen, (x, y)) == old != new, "invalid frozen write")
            written.add((x, y))
            forecast[y, x] = new
        require(all(point(forecast, p) == val for val, group in zip(moved, members) for p in group),
                "incomplete pixel restoration")
        yield screen, forecast, projected, step
        screen, values = forecast, moved
    require(trial["goal"] is (previous == q["targets"]), "wrong forecast target")


def window(image, stage, projected, predicted, step):
    q = stage["question"]
    roles = q.get("components", [q])
    observed = []
    assigned = references = True
    for role in roles:
        occupied = [i for i, p in enumerate(stage["sites"], 1) if point(image, p) == role["color"]]
        observed.extend(occupied)
        assigned &= len(occupied) == len(role["start"])
        references &= all(point(image, p) == row.get("color", role["color"])
                          for row in role["refs"] for p in row["pixels"])
    complete = all(len({point(image, p) for p in group}) == 1 for group in stage["members"])
    missed = sum(point(image, p) != point(predicted, p) for group in stage["members"] for p in group)
    screen = int(np.count_nonzero(image != predicted))
    return dict(observed=observed, complete=complete, references=references, projected=assigned and observed == projected,
                goal=complete and assigned and references and observed == q["targets"], members=missed, screen=screen,
                outside=screen-missed, covered=step["side"] != "unknown")


class Transcript:
    def __init__(self, stream):
        self.rows = map(json.loads, stream)
        self.last = 0
        self.costs = Counter()

    def take(self, kind, **expected):
        row = next(self.rows, None)
        require(row and row["kind"] == kind and all(row.get(k) == v for k, v in expected.items()),
                f"missing or changed {kind} at {expected}")
        require(row["time_ns"] >= self.last, "out-of-order receipt")
        self.last = row["time_ns"]
        return row

    def sample(self, name, index, command, last, distance=None):
        side = "prefix" if distance is None else "tested"
        key = dict(trial=name, index=index, side=side)
        action, x, y = command
        if index:
            require(action in last["available_actions"], "illegal dispatch")
            extra = {} if distance is None else dict(distance=distance)
            self.take("dispatch", **key, command=command, **extra)
            self.costs[side + "_actions"] += 1
        row = self.take("receipt", **key)
        data = dict(x=x, y=y) if action == 6 else {}
        require(row["header"]["action_input"] == dict(id=action, data=data) and row["frames"], "wrong echo")
        return row["header"], row["frames"]

    def begin(self, name, stop, digest, history):
        self.take("start", trial=name, prefix=stop, sealed=digest)
        self.costs["sessions"] += 1
        header = None
        require(0 <= stop < len(history), "missing public source")
        for index, (action, prior, frames) in enumerate(history[:stop+1]):
            header, images = self.sample(name, index, action, header)
            require(header == prior and images == frames, "different pre-intervention public history")
            self.costs["verified_prefix_receipts"] += 1
        return header, np.asarray(images[-1])


def grade_segment(book, name, start, stage, trial, header, initial, stats):
    level = header["levels_completed"]
    require(initial.shape == tuple(stage["extent"]) and initial.flatten(order="F").tolist() == stage["reference"]
            and sorted(header["available_actions"]) == sorted(stage["menu"]), "different stage start")
    edits = 0
    scores = []
    prior = initial
    exact = members = True
    for distance, (baseline, prediction, projected, step) in enumerate(predict(stage, trial), 1):
        require(header["levels_completed"] == level and header["state"] == "NOT_FINISHED", "crossed boundary")
        header, frames = book.sample(name, start+distance, step["command"], header, distance)
        images = np.asarray(frames)
        require(images.shape[1:] == initial.shape and np.all((0 <= images) & (images <= 255)), "invalid screen")
        windows = [window(im, stage, projected, prediction, step) for im in images]
        advanced = header["levels_completed"] > level
        j = 0 if advanced else len(images)-1
        scores.append(dict(distance=distance, windows=windows, checked=j,
                           progress=header["levels_completed"], advanced=advanced))
        current = images[j]
        actual = current != prior
        proposed = prediction != baseline
        hits = proposed & actual & (prior == baseline) & (current == prediction)
        writes = int(proposed.sum())
        changes = int(actual.sum())
        edits += changes
        exact &= windows[j]["screen"] == 0
        members &= windows[j]["members"] == 0
        stats["transition" if advanced else "ordinary"].update(dict(
            actions=1, frames=len(images), edits=changes, writes=writes, hits=int(hits.sum()),
            exact=int(windows[j]["screen"] == 0), member_exact=int(windows[j]["members"] == 0),
            empty=int(changes == 0), projected=int(windows[j]["projected"]), unknown_side=int(not windows[j]["covered"]),
            outside_errors=windows[j]["outside"], member_errors=windows[j]["members"]))
        stats[f"prefix_{distance}"].update(paths=1, exact=int(exact), member_exact=int(members))
        prior = current
    require(scores, "empty control sequence")
    stats[f"length_{len(scores)}"].update(paths=1, exact=int(exact), member_exact=int(members))
    goal = windows[j]["goal"]
    return dict(start_level=level, actions=len(scores), scores=scores, forecast=trial["goal"], reached=goal,
                advanced=advanced, edits=edits, net=int(np.count_nonzero(prior != initial))), header, images[-1], prior


def contrasts(probes, results, ends):
    answers = {}
    for trial in probes:
        name = trial["name"]
        if trial["kind"] in ("swap", "one_binding"):
            answers[name] = {}
            for field in ("reached", "advanced"):
                index = 2*int(results["selected"][0][field]) + int(results[name][0][field])
                answers[name][field] = ("neither", "alternative_only", "selected_only", "both")[index]
        if trial["kind"] == "pair":
            a, b = trial["path"]
            if a < b:
                reverse = f"pair-{b}-{a}"
                answers[name] = dict(reverse=reverse, different_pixels=int(np.count_nonzero(ends[name] != ends[reverse])))
    return answers


def audit(directory, capture):
    summary = json.loads((directory/"summary.json").read_bytes())
    sealed = gzip.decompress((directory/"committed.json.gz").read_bytes())
    frozen = json.loads(sealed)
    ledger = directory/"interventions.jsonl.gz"
    identity = json.loads((capture.parent/"identity.json").read_bytes())
    require(summary["sdk"] == identity["sdk"] and summary["catalog"] == identity["catalog_sha256"]
            and summary["game"] == capture.name.split(".")[0]
            and sha256(capture.read_bytes()).hexdigest() == frozen["source"]
            and sha256(sealed).hexdigest() == summary["sealed"]
            and sha256(ledger.read_bytes()).hexdigest() == summary["ledger"], "mismatched source or experiment")
    stages = frozen["stages"]
    for stage in stages.values():
        verify_export(stage)
    first, joint = stages["initial"], stages["joint"]
    history = prefix_history(capture, int(joint["before"]))
    trials = [("first", int(first["before"]), [(first, first)])]
    variants = {}
    for trial in frozen["probes"]:
        if trial["kind"] in ("goal", "without_holding", "swap", "one_binding"):
            variants[trial["name"]] = verify_variation(joint, trial)
        trials.append((trial["name"], int(joint["before"]), [(joint, trial)]))
    for n in range(1, 4):
        trials.append((f"rebind-{n}", 0, [(stages[k], stages[k]) for k in ("initial_rebound", "joint_rebound")]))
    results, ends = {}, {}
    stats = defaultdict(Counter)
    with gzip.open(ledger) as stream:
        book = Transcript(stream)
        for name, stop, segments in trials:
            require(name not in results, "duplicate intervention")
            header, last = book.begin(name, stop, summary["sealed"], history)
            results[name] = []
            for stage, trial in segments:
                row, header, last, ends[name] = grade_segment(book, name, stop, stage, trial, header, last, stats)
                stop += row["actions"]
                results[name].append(row)
            book.take("finish", trial=name, checks=results[name])
        require(next(book.rows, None) is None, "undeclared trial or trailing receipt")
    matched = contrasts(frozen["probes"], results, ends)
    require(summary["costs"] == book.costs and summary["trials"] == results and summary["comparisons"] == matched,
            "unreproducible intervention summary")
    return dict(commit=summary["commit"], source=frozen["source"], sealed=summary["sealed"],
                ledger=summary["ledger"], workers=len(stages), costs=book.costs,
                changed_indices_zero_based=variants, comparisons=matched, stats=stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("capture", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.directory, args.capture), indent=2, sort_keys=True))
