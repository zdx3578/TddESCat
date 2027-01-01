"""Prequential public-only replay. Run from a checkout using python -B -m tests.bench.v22_relation_replay."""
import argparse
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
import gzip
import hashlib
import json
from pathlib import Path
from time import perf_counter_ns

import numpy as np
from tests.bench import v22_relation_induction as induction

ROOT = Path(__file__).resolve().parents[2]
BOOK = json.loads(Path(__file__).with_name("v22_relation_inputs.json").read_text())
BATCHES = tuple(name for name in BOOK if name != "interventions")


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pack(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True)


def archive(batch, file, inputs):
    folder = inputs / batch if inputs else ROOT / BOOK[batch]["directory"]
    path = folder / file
    data = path.read_bytes()
    check = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    require(check == BOOK[batch]["files"][file], "changed archive " + str(path))
    return path, digest(data)


@lru_cache(maxsize=256)
def supports(raw):
    grid = np.frombuffer(raw, dtype=np.uint8).reshape(64, 64)
    layers = {}
    for color in np.unique(grid):
        rows, columns = np.where(grid == color)
        source = int(columns[0]), int(rows[0])
        offsets = np.stack([columns - source[0], rows - source[1]], axis=1).astype("i1")
        layers[int(color)] = (offsets.tobytes(), source)
    return layers


def validate_command(prior, command):
    code, col, row = command
    require(1 <= code <= 7 and code in prior["available_actions"], "unavailable action")
    require((0 <= col < 64 and 0 <= row < 64) if code == 6 else (col, row) == (-1, -1), "illegal parameters")
    return dict(id=code, data=dict(x=col, y=row) if code == 6 else {})


def raw_frame(frame):
    array = np.asarray(frame)
    require(array.shape == (64, 64) and array.dtype.kind in "ui" and
            array.min() >= 0 and array.max() < 256, "bad public frame")
    return array.astype("u1").tobytes()


def verify_diff(before, frames, counters):
    # Restore all observed intermediate frames, even when the net edit is empty.
    previous = np.frombuffer(before, dtype="u1")
    source = previous
    touched = np.zeros(len(source), dtype=bool)
    for frame in frames:
        now = np.frombuffer(raw_frame(frame), dtype="u1")
        change = previous != now
        restored = previous.copy()
        restored[change] = now[change]
        require(np.array_equal(restored, now), "lost window edit")
        counters["edits"] += int(change.sum())
        counters["windows"] += 1
        touched |= change
        previous = restored
    require(len(frames) > 0, "empty frame sequence")
    counters["net"] += int((source != previous).sum())
    counters["restored"] += int((touched & (source == previous)).sum())
    return previous.tobytes()


def representable(form):
    offsets = np.frombuffer(form, dtype="i1").reshape(-1, 2)
    low = tuple(map(int, offsets.min(axis=0)))
    high = tuple(map(int, offsets.max(axis=0)))
    def check(point):
        return all(0 <= source + left and source + right < 64
                   for source, left, right in zip(point, low, high, strict=True))
    return check


@dataclass
class Record:
    examples: dict = field(default_factory=dict)
    incompatible: int = 0
    latest: dict = field(default_factory=dict)
    last: tuple | None = None
    locked: tuple | None = None

    def observe(self, source, result, event):
        if result is None:
            self.incompatible = self.incompatible or event
            return
        self.examples.setdefault((source, result), event)
        self.latest[source, result] = event
        self.last = induction.subtract(result, source)


def decide(edges, query, form):
    check = representable(form)
    trial = induction.extend(edges, query, check)
    simple = induction.compatible(edges, query)
    one = induction.agree(simple, query)
    mixed = induction.agree(induction.joint(edges), query)
    graphs = tuple(sorted(set(trial.graphs)))
    return dict(local=trial.local.prediction, local_status=trial.local.status,
                mixed=mixed[1], once=one[1], once_status=one[0],
                answer=trial.answer, status=trial.status,
                programs=tuple(induction.encode(prog) for prog in trial.admitted),
                graph=graphs, rejected=trial.rejected)


def propose(record, query, form):
    if not record:
        return dict(status="first")
    if record.incompatible:
        return dict(status="shape_changed", failed_at=record.incompatible)
    edges = tuple(sorted(record.examples))
    if len(dict(edges)) != len(edges):
        return dict(status="conflicting_inputs")
    teachings = tuple(record.examples[edge] for edge in edges)
    current = dict(edges).get(query)
    moves = {induction.subtract(end, start) for start, end in edges}
    data = dict(lookup=current, previous=induction.add(query, record.last), multiple=len(moves) > 1,
                seen=current is not None, sources=teachings, edges=edges)
    if record.locked:
        locked_at, fixed, roots = record.locked
        data.update(locked_at=locked_at, locked=dict(fixed).get(query), locked_roots=roots,
                    locked_novel=query not in {point for point, _ in roots})
    if len(edges) < 2:
        return dict(data, status="insufficient")
    # Nearest observed source is a separate comparison. Ties must agree.
    by_distance = {}
    for start, end in edges:
        distance = sum(value**2 for value in induction.subtract(start, query))
        by_distance.setdefault(distance, set()).add(induction.add(query, induction.subtract(end, start)))
    near = by_distance[min(by_distance)]
    data["nearest"] = next(iter(near)) if len(near) == 1 else None
    data.update(decide(edges, query, form))
    if current is not None and len(moves) > 1:
        kept = tuple(row for row in edges if row[0] != query)
        if len({induction.subtract(end, start) for start, end in kept}) > 1:
            # Rebuild from scratch. No old score, program, or retained graph.
            masked = decide(kept, query, form)
            last = max(kept, key=record.latest.get)
            data["masked"] = dict(masked, edges=kept, sources=[record.examples[row] for row in kept],
                                  previous=induction.add(query, induction.subtract(last[1], last[0])))
    return data


def constrain(memory, command, color, form, query, data):
    def peers():
        for (other, shade, pattern), record in memory.items():
            if command == other or color != shade or form != pattern or record.incompatible:
                continue
            history = tuple(sorted(record.examples))
            if len(history) < 2 or len(dict(history)) != len(history) or all(a == b for a, b in history):
                continue
            if not induction.equations(data["edges"], history):
                continue
            observed = tuple(record.examples[edge] for edge in history)
            partner = induction.extend(history, query, representable(form))
            yield other, history, observed, tuple(sorted(set(partner.graphs)))
    return induction.constrain(data["edges"], data["graph"], query, peers())


def plan(memory, before, command):
    rows = {}
    if command[0] == 7:
        return rows
    for color, (form, point) in supports(before).items():
        record = memory.get((command, color, form))
        entry = propose(record, point, form)
        if entry.get("multiple") and "graph" in entry:
            for data in ([entry, entry["masked"]] if "masked" in entry else [entry]):
                data["comparison"] = constrain(memory, command, color, form, point, data)
        rows[color] = entry
    return rows


def continuous(prior, current, command):
    return (command[0] != 7 and not current["full_reset"] and
            prior["levels_completed"] == current["levels_completed"] and
            prior["state"] == current["state"] == "NOT_FINISHED")


def settle(output, stats, game, event, segment, before, command, planned, after, memory, fork):
    right = supports(after)
    for color, (form, point) in supports(before).items():
        decision = planned[color]
        actual = right[color][1] if color in right and right[color][0] == form else None
        require(all(parent < event for parent in decision.get("sources", ())), "future origin")
        # Non-matching supports are real outcomes and must not become abstentions.
        row = dict(game=game, event=event, segment=segment, frame=digest(before), command=command,
                   color=color, form=digest(form), mass=len(form)//2, point=point, fork=fork,
                   actual=actual if actual is not None else "different_support", **decision)
        output.write(pack(row) + "\n")
        stats["roles"] += 1
        if fork:
            continue
        record = memory.setdefault((command, color, form), Record())
        if decision.get("multiple") and len(decision.get("graph", ())) == 1 and record.locked is None:
            # Lock from pre-receipt data only. Later failures never reset this comparator.
            record.locked = (event, decision["graph"][0], decision["edges"])
        record.observe(point, actual, event)


def alternatives(path, source):
    with gzip.open(path, "rt") as stream:
        rows = map(json.loads, stream)
        root, selected = next(rows), next(rows)
        require(root["kind"] == "start" and root["source_sha256"] == source, "fork from another batch")
        matched = selected.get("matched", 0)
        count = 0
        for item in rows:
            if item["kind"] != "commit":
                continue
            count += 1
            yield item, matched
            yield next(rows)
        require(count == root["count"], "missing intervention")


def run_file(batch, name, output, stats, seal, inputs, calls):
    path, identifier = archive(batch, name, inputs)
    forks = iter(())
    if batch == "third":
        side, _ = archive("interventions", name, inputs)
        forks = alternatives(side, identifier)
    pending = next(forks, None)
    memory, segment, step, receipts = {}, 0, 0, 0
    with gzip.open(path, "rt") as stream:
        items = map(json.loads, stream)
        for item in items:
            kind = item["kind"]
            if kind == "window":
                continue
            if kind == "reset":
                record = next(items)
                require(record["kind"] == "receipt" and next(items)["kind"] == "settlement", "reset order")
                prior = record["value"]
                before = raw_frame(prior["frame"][-1])
                memory.clear()
                segment += 1
                receipts += 1
                continue
            step += 1
            require(kind == "dispatch" and item["number"] == step, "dispatch order")
            command = tuple(item["value"]["action"])
            echo = validate_command(prior, command)
            calls.append([name[:4], step, digest(before), command, False])
            stats["dispatch"] += 1
            stats["action" + str(command[0])] += 1
            started = perf_counter_ns()
            planned = plan(memory, before, command)
            stats["plan_ns"] += perf_counter_ns() - started
            seal.update(pack([name, segment, step, digest(before), command, planned]).encode())
            if pending and pending[0]["step"] == step:
                agenda, matched = pending
                other = tuple(agenda["baseline"])
                require(command == tuple(agenda["action"]) and other != command, "wrong intervention")
                alternative = validate_command(prior, other)
                calls.append([name[:4], step, digest(before), other, True])
                proposed = plan(memory, before, other)
                seal.update(pack([name, segment, step, digest(before), other, proposed]).encode())
                response = next(forks)
                stats["fork_attempts"] += 1
                if response["kind"] == "intervention":
                    require(response["prefix_receipts"] == receipts < matched and
                            response["step"] == step and tuple(response["baseline"]) == other and
                            response["header"]["action_input"] == alternative, "unverified public prefix")
                    if continuous(prior, response["header"], other):
                        stats["fork_scored"] += 1
                        settle(output, stats, name[:4], step, segment, before, other, proposed,
                               raw_frame(response["frame"][-1]), memory, True)
                pending = next(forks, None)
            receipt = next(items)
            settlement = next(items)
            require(receipt["kind"] == "receipt" and settlement["kind"] == "settlement"
                    and receipt["number"] == settlement["number"] == step, "missing reply")
            current = receipt["value"]
            require(current["action_input"] == echo, "mismatched command")
            after = verify_diff(before, current["frame"], stats)
            if continuous(prior, current, command):
                stats["continuous"] += 1
                settle(output, stats, name[:4], step, segment, before, command, planned, after, memory, False)
            else:
                memory.clear()
                segment += 1
            receipts += 1
            before, prior = after, current
    require(pending is None, "unresolved intervention")
    induction.derive.cache_clear()
    induction.joint.cache_clear()
    induction.equations.cache_clear()
    supports.cache_clear()


def run(batch, out, inputs=None):
    stats, seal = Counter(), hashlib.sha256()
    started = perf_counter_ns()
    out.mkdir(parents=True, exist_ok=True)
    names = sorted(BOOK[batch]["files"])
    require(len(names) == len({name[:4] for name in names}) == 25, "game identity")
    calls = []
    events = out / (batch + ".jsonl")
    with events.open("x") as output:
        for name in names:
            run_file(batch, name, output, stats, seal, inputs, calls)
    stats["elapsed_ns"] = perf_counter_ns() - started
    with (out / (batch + ".calls")).open("x") as stream:
        stream.write(pack(calls))
    summary = dict(batch=batch, calls=digest(pack(calls).encode()), plans=seal.hexdigest(), events=digest(events.read_bytes()), stats=stats,
                   implementation={Path(p).name: digest(Path(p).read_bytes())
                                   for p in [__file__, induction.__file__, Path(__file__).with_name("v22_relation_inputs.json")]})
    with (out / (batch + ".json")).open("x") as stream:
        print(pack(summary), file=stream)
    print(pack(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=BATCHES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--inputs", type=Path, help="Optional verified archive mirror with folders named by batch")
    args = parser.parse_args()
    run(args.batch, args.output, args.inputs)
