"""Incremental public outcome measurements. No planner, authority or action I/O."""
from collections import Counter, deque
from hashlib import sha256
import json

import numpy as np


def require(condition, message):
    if not condition:
        raise ValueError("step health: " + message)


def identity(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode()).hexdigest()


def edits(before, after):
    rows, columns = np.nonzero(before != after)
    return {(int(column), int(row), int(before[row, column]), int(after[row, column]))
            for row, column in zip(rows, columns, strict=True)}


def checked_changes(values, before, *, holds=False):
    changes = set()
    for column, row, old, new in values:
        require(0 <= row < before.shape[0] and 0 <= column < before.shape[1]
                and old == before[row, column] and 0 <= new <= 255 and (holds or old != new),
                "invalid preimage or value")
        changes.add((column, row, old, new))
    require(len({item[:2] for item in changes}) == len(values), "repeated position")
    return changes


def observe(before, frames):
    """Phase transitions include cells restored by the last frame."""
    previous = before
    touched, phases = set(), []
    for frame in frames:
        require(frame.shape == before.shape, "non-comparable observation")
        changes = edits(previous, frame)
        phases.append(changes)
        touched.update(change[:2] for change in changes)
        previous = frame
    require(phases, "missing frames")
    truth = edits(before, previous)
    return truth, phases, len(touched)-len(truth)


def grade(predicted, truth):
    """Disjoint errors by coordinate. Wrong colour counts once in the explanation."""
    missing, extra = truth-predicted, predicted-truth
    recoloured = {item[:2] for item in missing} & {item[:2] for item in extra}
    if predicted == truth:
        result = "exact"
    elif not predicted:
        result = "silent"
    elif not extra:
        result = "partial"
    elif not missing:
        result = "overwritten"
    else:
        result = "mixed"
    return dict(result=result, predicted=len(predicted), hits=len(predicted & truth),
                omitted=len(missing)-len(recoloured), spurious=len(extra)-len(recoloured),
                wrong_value=len(recoloured), first_missing=min(missing, default=None),
                first_extra=min(extra, default=None))


def rate(hits, trials):
    return dict(hits=hits, trials=trials, rate=hits/trials if trials else None)


def forecast_metrics(changes, truth, *, final, pairs):
    """All supplied layers share a single actual endpoint. Never impute a missing layer."""
    require(final is None or final in changes, "unobserved final forecast")
    kind = "multi" if len(truth) > 1 else "single" if truth else "empty"
    counts = Counter(continuous=1, actual=len(truth))
    counts[kind] = 1
    observations = {}
    detail = {}
    for layer, predicted in changes.items():
        score = grade(predicted, truth)
        detail[layer] = score
        key = layer+"_"+kind
        exact = int(score["result"] == "exact")
        counts[key] = 1
        counts[key+"_exact"] = exact
        if not exact:
            counts[key+"_error_"+score["result"]] = 1
        counts[layer+"_actual"] = len(truth)
        counts[layer+"_predicted"] = len(predicted)
        for field in ("hits", "omitted", "spurious", "wrong_value"):
            counts[layer+"_"+field] = score[field]
        if layer == final:
            if truth:
                observations[key] = bool(exact)
            else:
                # Absence of predicted writes alone does not establish a validated hold.
                counts["false_empty"] = 1-exact
                observations["no_false_write"] = bool(exact)
    contributions = {}
    for source, target in pairs:
        left, right = changes[source], changes[target]
        label = source+"_to_"+target
        difference = dict(added_correct=len((right-left) & truth), lost_correct=len((left-right) & truth),
                          added_wrong=len((right-left)-truth), removed_wrong=len((left-right)-truth),
                          gain=int(left != truth == right), loss=int(left == truth != right))
        contributions[label] = difference
        counts[label+"_"+kind] = 1
        for field, value in difference.items():
            counts[label+"_"+kind+"_"+field] = value
        if left == truth and target == final and truth:
            observations["preserve_"+source+"_"+kind] = right == truth
    return counts, observations, dict(kind=kind, layers=detail, contributions=contributions)


def rates(counts):
    output = {}
    for layer in ("local", "generated", "members", "registered", "without_members", "final"):
        if layer+"_actual" not in counts:
            continue
        for kind in ("single", "multi"):
            key = layer+"_"+kind
            output[key] = rate(counts.get(key+"_exact", 0), counts.get(key, 0))
        output[layer+"_nonempty"] = rate(sum(output[layer+"_"+k]["hits"] for k in ("single", "multi")),
                                         sum(output[layer+"_"+k]["trials"] for k in ("single", "multi")))
        output[layer+"_precision"] = rate(counts[layer+"_hits"], counts[layer+"_predicted"])
        output[layer+"_recall"] = rate(counts[layer+"_hits"], counts[layer+"_actual"])
    for label, numerator, denominator in (
        ("false_writes", "false_empty", "final_empty"),
        ("ordered", "ordered_exact", "ordered_known"),
        ("ordered_coverage", "ordered_known", "ordered_available"),
        ("explicit_hold", "hold_correct", "hold_promised"),
        ("objects", "object_hits", "object_compared"),
        ("translated", "translated_hits", "translated_compared"),
        ("repeat_group", "repeat_hits", "repeat_compared"),
        ("stable_group", "stable_hits", "stable_compared"),
        ("control", "control_hits", "control_compared"),
        ("control_and_frame", "control_full", "control_frame_compared"),
        ("control_progress", "control_progress", "control_issued"),
        ("programs", "program_hits", "program_compared"),
        ("object_admission", "admitted", "offers"),
        ("independent_selected_only", "selected_only", "paired_trials"),
    ):
        output[label] = rate(counts.get(numerator, 0), counts.get(denominator, 0))
    return output


class History:
    """Per opportunity, not per clock tick. Every update consumes the prior open issue."""
    def __init__(self, width):
        self.width = width
        self.recent = deque(maxlen=3*width)
        self.hits = self.trials = self.streak = 0
        self.start = self.last = None

    def update(self, step, success):
        require(type(success) is bool and (self.last is None or self.last < step), "duplicate or invalid sample")
        prior = self.start
        self.last = step
        self.trials += 1
        self.hits += success
        self.streak = 0 if success else self.streak+1
        self.start = None if success else prior or step
        self.recent.append((step, success))
        result = self.read()
        result["followup_of"] = prior
        result["event"] = ("recovered" if prior else "ok") if success else ("repeated" if prior else "first")
        return result

    def read(self):
        data, width = list(self.recent), self.width
        windows = [data[end-width:end] for end in range(len(data), width-1, -width)]
        failures = [sum(not success for _, success in group) for group in windows]
        trend = "insufficient"
        if len(failures) >= 2:
            trend = ("worse" if failures[0] > failures[1] else
                     "better" if failures[0] < failures[1] else "flat")
        if len(failures) == 3 and failures[0] > failures[1] > failures[2]:
            trend = "worsening_twice"
        return dict(**rate(self.hits, self.trials), streak=self.streak, first_failure=self.start,
                    last=self.last, trend=trend, failures_latest_first=failures,
                    ranges_latest_first=[[group[0][0], group[-1][0]] for group in windows])


class Monitor:
    """One ordered game stream. Segment changes censor pending questions, never credit recovery."""
    def __init__(self, game, width):
        require(type(width) is int and width > 0, "invalid window size")
        self.game, self.width = game, width
        self.totals, self.by_action = Counter(), {key: Counter() for key in range(1, 8)}
        self.histories = {}
        self.steps = self.segment = 0
        self.last = None
        self.segment_start = 1
        self.pending = set()
        self.seen_actions = set()
        self.seen_commands = set()
        self.seen_inputs = set()

    def boundary(self):
        self.seen_actions.clear()
        self.seen_commands.clear()
        self.seen_inputs.clear()
        self.totals["censored_signals"] += len(self.pending)
        self.pending.clear()
        self.histories.clear()
        self.segment += 1
        self.segment_start = self.steps+1

    def record(self, event, command, menu, boundary, counts, observations, details):
        action = command[0]
        require(action in self.by_action and action in menu and len(set(menu)) == len(menu)
                and set(menu) <= self.by_action.keys(), "illegal action or menu")
        require(boundary == "continuous" or not observations, "cross-boundary success")
        self.steps += 1
        current = Counter(counts)
        current.update(issued=1)
        if boundary != "continuous":
            current[boundary] += 1
        else:
            issued = tuple(command)
            exact_input = details.get("public_query")
            exposure = ("first_action" if action not in self.seen_actions else
                        "new_parameter" if issued not in self.seen_commands else
                        "unclassified" if exact_input is None else
                        "same_query" if exact_input in self.seen_inputs else "known_command_new_input")
            details["experience"] = exposure
            self.seen_actions.add(action)
            self.seen_commands.add(issued)
            if exact_input is not None:
                self.seen_inputs.add(exact_input)
            if current["final_multi"]:
                current[exposure+"_multi"] = 1
                current[exposure+"_multi_exact"] = current["final_multi_exact"]
                if not current["final_multi_exact"] and "layers" in details:
                    current[exposure+"_multi_"+details["layers"]["final"]["result"]] = 1
        for offered in menu:
            self.by_action[offered]["available"] += 1
        signals = {}
        for name, success in observations.items():
            for key in (name, "ACTION"+str(action)+"/"+name):
                history = self.histories.setdefault(key, History(self.width))
                state = history.update(self.steps, success)
                if success:
                    self.pending.discard(key)
                else:
                    self.pending.add(key)
                signals[key] = state
                if "/" not in key:
                    current[name+"_"+state["event"]] += 1
                    if state["trend"] in ("worse", "worsening_twice"):
                        current[name+"_"+state["trend"]] += 1
        row = dict(game=self.game, step=self.steps, event=event, action=command, segment=self.segment,
                   boundary=boundary, counts=dict(current), signals=signals, details=details,
                   pending=sorted(self.pending))
        self.totals.update(current)
        self.by_action[action].update(current)
        self.last = event
        if boundary != "continuous":
            row["censored"] = row["pending"]
            self.boundary()
        return row

    def snapshot(self):
        return dict(game=self.game, through=self.last, steps=self.steps, segment=self.segment,
                    segment_start=self.segment_start, totals=dict(self.totals), rates=rates(self.totals),
                    by_action={str(action): dict(counts=dict(counts), rates=rates(counts))
                               for action, counts in self.by_action.items()},
                    pending=sorted(self.pending), signals={key: history.read() for key, history in self.histories.items()})

