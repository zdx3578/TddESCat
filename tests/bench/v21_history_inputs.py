"""Rebuild historical public observations and form projections before the current receipt."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
import json

import numpy as np

from tests.bench import v21_cap_stream, v21_unseen_protocol
from tests.bench.v21_history_cap import digest, require
from tests.bench.v21_unseen_protocol import BATCHES, RESET, Issue, development, events

LEVELS = ("family", "bound", "previous_command", "previous_1", "previous_2", "previous_4", "previous_8")
EXTRA = ("commands_2", "commands_lengths_2", "previous_1_plus_command", "preimages_2")
PURPOSES = ("endpoint", "path", "length", "successor", "joint")
GATED = Path("docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/gated-generated")
REFERENCE = "c837622a6b1586f083110130b07e2dbbc603f83f96ecadaecee51e89b4346356"
CONFLICT = object()


def check_sources(experiment, implementation, reference):
    require(digest(reference) == REFERENCE, "wrong 9b4444ae reference")
    result = dict(reference=REFERENCE, validator=digest(Path(v21_cap_stream.__file__)),
                  stream=digest(Path(v21_unseen_protocol.__file__)), captures={}, manifests={})
    for batch in BATCHES:
        manifest = implementation / GATED / batch / "manifest.json"
        data = json.loads(manifest.read_bytes())
        require(result["validator"] == data["code"]["v21_cap_stream.py"], "different public validator")
        result["manifests"][batch] = digest(manifest)
        root = development(experiment, batch)
        rows = {p.name: digest(p) for p in sorted(root.glob("*.jsonl.gz"))}
        require(rows == data["captures"] and len(rows) == 25, "changed or incomplete public captures")
        result["captures"][batch] = rows
    require(all(set(r) == set(result["captures"]["first"]) for r in result["captures"].values()),
            "mixed game builds")
    return result


def summaries(current, history):
    """Neither capture nor step ID is a feature. Ordered history restarts on any excluded action."""
    pair = history[-2:]
    values = dict(family=current, bound=current,
                  previous_command=(current, history[-1][1] if history else None),
                  commands_2=(current, tuple(r[1] for r in pair)),
                  commands_lengths_2=(current, tuple((c, len(p) // len(s[2])) for s, c, p in pair)),
                  previous_1_plus_command=(current, history[-1:], history[-2][1] if len(history) > 1 else None),
                  preimages_2=(current, tuple((s, c) for s, c, p in pair)))
    for n in (1, 2, 4, 8):
        values[f"previous_{n}"] = (current, history[-n:])
    return values


@dataclass
class Example:
    location: tuple
    prior: tuple
    inputs: dict
    command: tuple
    track: bytes
    successor: dict

    def query(self, level, purpose):
        image = self.successor["bound"][2]
        if purpose == "endpoint":
            answer = image
        elif purpose == "path":
            answer = self.track
        elif purpose == "length":
            answer = len(self.track) // len(image)
        elif purpose == "successor":
            answer = self.successor[level]
        elif purpose == "joint":
            answer = (self.track, self.successor[level])
        else:
            raise ValueError("unknown purpose")
        command = self.command[0] if level == "family" else self.command
        return self.inputs[level], command, answer


class Earlier:
    """Single-capture diagnostic bank. Refine only after disagreement already known at issue time."""

    def __init__(self):
        self.bank = defaultdict(dict)

    def prepare(self, inputs, command):
        keys = {name: (state, command[0] if name == "family" else command) for name, state in inputs.items()}
        answers = {label: self.bank[label].get(key) for label, key in keys.items()}
        answers["refine_after_conflict"] = next((answers[k] for k in LEVELS[1:] if answers[k] is not CONFLICT), None)
        return keys, answers

    def settle(self, prepared, actual, initial, scores):
        keys, answers = prepared
        last = actual[-len(initial):]
        for label, result in answers.items():
            known = result is not None and result is not CONFLICT
            predicted = result[-len(initial):] if known else None
            scores[label].update(cases=1, answered=int(known), exact_path=int(known and result == actual),
                                 exact_end=int(predicted == last),
                                 nonempty_correct=int(predicted == last and last != initial),
                                 false_hold=int(predicted == initial and last != initial),
                                 false_change=int(known and predicted != initial and last == initial))
        for label, key in keys.items():
            self.bank[label][key] = actual if answers[label] is None or answers[label] == actual else CONFLICT


def time_counts(initial, path, counts):
    """Sparse writes use adjacent old values. Cumulative writes always refer to the same initial grid."""
    initial = np.frombuffer(initial, dtype=np.uint8)
    windows = np.frombuffer(path, dtype=np.uint8).reshape(-1, initial.size)
    state = initial.copy()
    adjacent = differing = 0
    for frame in windows:
        changed = np.flatnonzero(state != frame)
        cumulative = np.flatnonzero(initial != frame)
        differing += (not np.array_equal(changed, cumulative)
                      or not np.array_equal(state[changed], initial[cumulative]))
        adjacent += changed.size
        state[changed] = frame[changed]
        require(np.array_equal(state, frame), "ordered reconstruction mismatch")
    net = int(np.count_nonzero(initial != state))
    counts.update(continuous=1, windows=len(windows), nonempty=int(net != 0), multi_frame=int(len(windows) > 1),
                  unequal_windows=differing, adjacent_edits=int(adjacent), unequal_actions=int(differing != 0),
                  changed_cells=net, unchanged=int(adjacent == 0), fully_restored=int(adjacent != 0 and net == 0))


def trajectory(path, batch, counts, coverage, scores):
    memory = Earlier()
    history = ()
    previous = None
    rows = []
    last = 0
    for item in events(path):
        if isinstance(item, Issue):
            command = item.command
            last = item.step
            if command == RESET:
                coverage["resets"] += 1
            else:
                coverage["dispatch"] += 1
                coverage["isolated"] += int(command[0] == 7)
                inputs = summaries(previous, history)
                proposal = memory.prepare(inputs, command)
            continue
        current = (item.current, item.menu, item.image)
        coverage["receipts"] += 1
        coverage["returned_frames"] += len(item.pixels) // len(item.image)
        if not item.aligned:
            history = ()
            coverage["boundaries"] += int(command != RESET)
        else:
            initial = previous[2]
            time_counts(initial, item.pixels, counts)
            memory.settle(proposal, item.pixels, initial, scores)
            prior = history
            history = (*history[-7:], (previous, command, item.pixels))
            rows.append(Example((batch, path.name, last), tuple(r[1] for r in prior),
                                inputs, command, item.pixels, summaries(current, history)))
        previous = current
    require(last == 300, "incomplete capture")
    return rows


def corpus(experiment, identity):
    totals = {b: Counter() for b in BATCHES}
    scores = defaultdict(Counter)
    coverage = Counter()
    for file in sorted(identity["captures"]["first"]):
        rows = []
        for batch in BATCHES:
            rows.extend(trajectory(development(experiment, batch) / file, batch, totals[batch], coverage, scores))
        yield file, rows, totals, scores, coverage
