"""Audit finite public-history projections and the three ways to encode time.

Read-only. Run with a directory containing the pinned experiment and one
containing the pinned implementation. Only the standard library is needed.
"""
import argparse
import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

BATCHES = ("first", "second", "third", "joint")
HISTORY = Path("docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence")
CURRENT = Path("docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence")
IMPL = "829beaf3c11594236a269b00b79ff30067bdb05e"
EXPERIMENT = "6453b9c34acc2913729725022607b1acbb672bda"

def verify(test, reason):
    if not test:
        raise ValueError(reason)

def edits(before, after):
    if before == after:
        return ()
    return tuple((index, old, value) for index, (old, value) in
                 enumerate(zip(before, after, strict=True)) if old != value)

def public_events(path, protocol):
    previous = None
    menu = ()
    number = 0
    expected = "reset"
    allow_window = False
    with gzip.open(path, "rb") as stream:
        for line in stream:
            event = json.loads(line)
            kind, step, value = event["kind"], event["number"], event["value"]
            if kind == "window":
                verify(allow_window and step == number, "window")
                allow_window = False
                continue
            allow_window = False
            verify(kind == expected and step == number + int(kind == "dispatch"), (path, step))
            if kind in ("dispatch", "reset"):
                number = step
                if kind == "reset":
                    verify(value["initial"] == (previous is None), "reset")
                    command = (0, -1, -1)
                else:
                    command = tuple(protocol.command_from_dispatch(value, menu))
                expected = "receipt"
            elif kind == "receipt":
                current, new_menu, aligned, payload = protocol.observation(value, command, previous)
                yield number, previous, menu, command, current, aligned, bytes.fromhex(payload)
                previous, menu = current, tuple(new_menu)
                expected = "settlement"
            else:
                verify(kind == "settlement", "envelope")
                expected = {"NOT_FINISHED":"dispatch", "WIN":"end", "GAME_OVER":"reset"}[previous[0]]
                allow_window = command[0] != 0
    verify(number == 300 and expected not in ("receipt", "settlement"), "incomplete capture")

def probe(keys, bank, scores, before, actual):
    """Only use earlier, identical public keys within this one capture."""
    choices = {}
    for label, key in keys.items():
        earlier = bank[label].get(key, ())
        choices[label] = earlier if earlier and earlier != "conflict" else None
    # Only refine after a real conflict. Never turn a novel key into a prediction.
    for label in ("bound", "previous_command", "previous_1", "previous_2", "previous_4", "previous_8"):
        if bank[label].get(keys[label]) != "conflict":
            choices["refine_after_conflict"] = choices[label]
            break
    else:
        choices["refine_after_conflict"] = None
    for label, guess in choices.items():
        answered = guess is not None
        same_end = answered and guess[-1] == actual[-1]
        scores[label].update(cases=1,answered=int(answered),exact_path=int(guess==actual),
            exact_end=int(same_end),nonempty_correct=int(same_end and before!=actual[-1]),
            false_hold=int(answered and before==guess[-1] and before!=actual[-1]),
            false_change=int(answered and before!=guess[-1] and before==actual[-1]))
    for label, key in keys.items():
        earlier = bank[label].get(key, actual)
        bank[label][key] = actual if earlier == actual else "conflict"

def trajectory(path, batch, protocol, classes, counts, examples, scores):
    bank = defaultdict(dict)
    last = None
    history = []
    for step, previous, menu, command, current, aligned, payload in public_events(path, protocol):
        size = current[2] * current[3]
        before, last = last, payload[-size:]
        if not aligned:
            history.clear()
            continue
        verify(previous == current and len(before) == size, "alignment")
        location = (batch, path.name, step)
        frames = tuple(payload[start:start+size] for start in range(0, len(payload), size))
        initial = before
        net = edits(initial, last)
        changed = False
        differing = 0
        window_edits = 0
        for index, frame in enumerate(frames, 1):
            adjacent = edits(before, frame)
            window_edits += len(adjacent)
            changed |= bool(adjacent)
            working = bytearray(before)
            for address, old, value in adjacent:
                verify(working[address] == old, "noncontiguous edit")
                working[address] = value
            cumulative = edits(initial, bytes(working))
            verify(working == frame and cumulative == edits(initial, frame), "phase expansion")
            if cumulative != adjacent:
                differing += 1
                if "adjacent_vs_cumulative" not in examples:
                    address = next(pos for pos in range(size) if initial[pos] != before[pos])
                    examples["adjacent_vs_cumulative"] = dict(location=location, return_number=index,
                        column=address % current[3],row=address // current[3],
                        initial=initial[address], previous=before[address], actual=frame[address])
            before = bytes(working)
        verify(cumulative == net, "net")
        counts.update(continuous=1, windows=len(frames), nonempty=int(bool(net)),
                      multi_frame=int(len(frames)>1), unequal_windows=differing,
                      adjacent_edits=window_edits, unequal_actions=int(differing>0), changed_cells=len(net),
                      fully_restored=int(changed and not net), unchanged=int(not changed))
        if changed and not net:
            examples.setdefault("fully_restored",dict(location=location, returns=len(frames)))
        observed = (previous, menu, initial)
        full = (observed, command)
        keys = {"family":(observed,command[0]), "bound":full, "previous_command":(full,history[-1][0][1] if history else None)}
        for length in (1, 2, 4, 8):
            keys["previous_"+str(length)] = (full, tuple(history[-length:]))
        probe(keys,bank,scores,initial,frames)
        for label, key in keys.items():
            classes[label][key].append((last, frames, location))
        history.append((full, frames))

def summarize(classes, summary, examples):
    for label, groups in classes.items():
        for records in groups.values():
            ends = Counter(item[0] for item in records)
            tracks = Counter(item[1] for item in records)
            sizes = Counter(len(item[1]) for item in records)
            alias = len(tracks)>len(ends)
            summary[label].update(keys=1, actions=len(records), repeated=int(len(records)>1),
                repeated_actions=len(records) if len(records)>1 else 0,
                incompatible_endpoints=int(len(ends)>1), incompatible_paths=int(len(tracks)>1),
                incompatible_lengths=int(len(sizes)>1), same_end_different_path=int(alias),
                endpoint_errors_at_least=len(records)-max(ends.values()),
                path_errors_at_least=len(records)-max(tracks.values()))
            if len(ends)>1:
                first = records[0]
                other = next(record for record in records if record[0]!=first[0])
                examples.setdefault(label+"_endpoint_conflict",[first[2],other[2]])
            if alias:
                by_end = {}
                for end, frames, location in records:
                    if end in by_end and by_end[end][0] != frames:
                        examples.setdefault(label+"_path_conflict",[by_end[end][1],location])
                        break
                    by_end[end] = (frames, location)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("experiment", type=Path)
    parser.add_argument("implementation", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str((args.implementation/"tests/bench").resolve()))
    import v21_cap_stream as protocol
    digest = hashlib.sha256(Path(protocol.__file__).read_bytes()).hexdigest()
    captures = defaultdict(list)
    expected = {}
    for batch in BATCHES:
        evidence = args.implementation/CURRENT/"gated-generated"/batch
        manifest = json.loads((evidence/"manifest.json").read_bytes())
        verify(digest == manifest["code"]["v21_cap_stream.py"], "validator version")
        root = args.experiment/(CURRENT/"joint/live" if batch=="joint" else HISTORY/batch)
        verify(len(manifest["captures"])==25, "capture count")
        for name, fingerprint in sorted(manifest["captures"].items()):
            path = root/name
            verify(hashlib.sha256(path.read_bytes()).hexdigest()==fingerprint, path)
            captures[name].append((batch,path))
        expected[batch] = json.loads((evidence/"review.json").read_bytes())["methods"]["generated"]
    verify(len(captures)==25 and all(len(paths)==4 for paths in captures.values()), "game grouping")
    batches = {batch:Counter() for batch in BATCHES}
    summary = defaultdict(Counter)
    scores = defaultdict(Counter)
    examples = {}
    for name, files in sorted(captures.items()):
        classes = defaultdict(lambda:defaultdict(list))
        for batch,path in files:
            trajectory(path,batch,protocol,classes,batches[batch],examples,scores)
        summarize(classes,summary,examples)
    for batch, row in batches.items():
        prior = expected[batch]
        verify((row["continuous"],row["nonempty"],row["changed_cells"]) ==
               (prior["continuous"],prior["nonempty"],prior["changed"]), batch)
        verify(row["fully_restored"]+row["unchanged"]+row["nonempty"]==row["continuous"], "partition")
    totals = sum(batches.values(),Counter())
    verify(all(row["actions"]==totals["continuous"] for row in summary.values()), "projection count")
    verify(all(row["cases"]==totals["continuous"] for row in scores.values()), "probe coverage")
    print(json.dumps(dict(implementation=IMPL, experiment=EXPERIMENT, protocol_sha256=digest,
        counts=batches, totals=totals, projections=summary, within_capture=scores, samples=examples),indent=2))
if __name__ == "__main__":
    main()
