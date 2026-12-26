"""公开归档上的有限划分验算。独立验证数学结果和数据量，不测原生运行时间。"""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import struct


def require(condition, message):
    if not condition:
        raise ValueError(message)


def edits(before, after):
    return tuple((position, old, new) for position, (old, new) in
                 enumerate(zip(before, after, strict=True)) if old != new)


def compare_projections(keys, answers, additions, names):
    """一条路径按原组与用途分桶，一条独立路径按排序相邻边切段。"""
    fibres = defaultdict(list)
    for index, key in enumerate(keys):
        fibres[key].append(index)
    tables = {}
    failures = {}
    representatives = {}
    for key, rows in fibres.items():
        for row in rows:
            representatives.setdefault((key, answers[row]), row)
            if answers[row] != answers[rows[0]]:
                failures.setdefault(key, (rows[0], row))
        if key not in failures:
            tables[key] = answers[rows[0]]
    labels = [None] * len(keys)
    order = sorted(range(len(keys)), key=lambda row: (keys[row], answers[row], row))
    cuts = set()
    previous = None
    for row in order:
        if previous is None or (keys[row], answers[row]) != (keys[previous], answers[previous]):
            if previous is not None and keys[row] == keys[previous]:
                cuts.add(keys[row])
            owner = row
        labels[row] = owner
        previous = row
    require(cuts == set(failures), "conflicting fibres")
    for row, key in enumerate(keys):
        require(labels[row] == representatives[key, answers[row]], "representative")
        if key in tables:
            require(tables[key] == answers[row], "factorization")
        else:
            left, right = failures[key]
            require(keys[left] == keys[right] and answers[left] != answers[right], "witness")
    # 这里对每个原组内的事件等权计数。线上实验若按假说计数，应先合并相同的完整预测向量。
    def pairs(count):
        return count * (count - 1) // 2
    def same(values):
        return sum(pairs(count) for count in Counter(values).values())
    def separated(readings):
        total = 0
        for rows in fibres.values():
            total += (pairs(len(rows)) - same(readings[row] for row in rows)
                      - same(answers[row] for row in rows)
                      + same((readings[row], answers[row]) for row in rows))
        explicit = sum(readings[left] != readings[right] and answers[left] != answers[right]
                       for rows in fibres.values() for left, right in combinations(rows, 2))
        require(explicit == total, "separation mismatch")
        return total
    witness = next(iter(failures.values()), None)
    multiple = [key for key, rows in fibres.items() if len(rows) > 1]
    return dict(groups=len(fibres), repeated_groups=len(multiple), conflict_groups=len(failures),
                consistent_repeats=sum(len(fibres[key])-1 for key in multiple if key not in failures),
                refined_groups=len(representatives),
                conflicts=separated(answers), distinguished_by={key: separated(values)
                     for key, values in additions.items()},
                example=[names[row] for row in witness] if witness else [],
                rows_checked=len(labels))


def review(folder, export=None):
    metadata = json.loads((folder / "summary.json").read_bytes())
    paths = sorted((folder / "public").glob("*.jsonl.gz"))
    require(len(paths) == len(metadata["captures"]) == 25, "archive coverage")
    counts = Counter()
    per_step = []
    actions = defaultdict(Counter)
    games = set()
    columns = defaultdict(list)
    for path in paths:
        game = path.name.removesuffix(".jsonl.gz")
        require(sha256(path.read_bytes()).hexdigest() == metadata["captures"][game], "capture")
        prior = None
        previous_command, previous_size = (), -1
        visits = Counter()
        step = 0
        with gzip.open(path, "rt", encoding="utf8") as stream:
            events = (json.loads(line) for line in stream)
            for issue in events:
                reply, close = next(events), next(events)
                require((reply["kind"], close["kind"]) == ("receipt", "settlement"), "event order")
                receipt = reply["value"]
                frames = [bytes(pixel for line in image for pixel in line) for image in receipt["frame"]]
                require(frames and all(len(frame) == 4096 for frame in frames), "frame")
                after = (receipt["state"], receipt["levels_completed"],
                         tuple(sorted(receipt["available_actions"])), frames[-1])
                before, prior = prior, after
                if issue["kind"] == "reset":
                    previous_command, previous_size = (), -1
                    visits.clear()
                    counts["resets"] += 1
                    continue
                step += 1
                stamp = issue["value"]
                command = tuple(stamp["action"])
                kind, column, row = command
                require(issue["kind"] == "dispatch" and step == issue["number"] and kind in before[2]
                        and tuple(stamp["decision"]["command"]) == command
                        and stamp["input"] == sha256(before[-1]).hexdigest(), "prefix")
                payload = {"x": column, "y": row} if kind == 6 else {}
                require(receipt["action_input"] == {"id": kind, "data": payload}, "echo")
                aligned = (1 <= kind <= 6 and not receipt["full_reset"] and
                           after[0] == "NOT_FINISHED" and after[:2] == before[:2])
                require(aligned == close["value"]["aligned"], "alignment")
                counts["commands"] += 1
                actions[kind]["commands"] += 1
                calls = close["value"]["counters"].get("native_calls", 0)
                per_step.append(calls)
                if not aligned:
                    previous_command, previous_size = (), -1
                    visits.clear()
                    require(calls == 0, "cross-boundary learning")
                    continue
                counts["continuous"] += 1
                actions[kind]["continuous"] += 1
                current = before[-1]
                windows = []
                touched = set()
                for image in frames:
                    delta = edits(current, image)
                    windows.append(delta)
                    touched.update(change[0] for change in delta)
                    # 两种带标签的实验编码，修改位置用两字节，原色、新色各一字节。
                    raw = b'F' + image
                    patch = b'D' + struct.pack(">H", len(delta)) + b''.join(
                        struct.pack(">HBB", *change) for change in delta)
                    packed = min((raw, patch), key=len)
                    if packed[:1] == b'F':
                        current = packed[1:]
                    else:
                        rebuilt = bytearray(current)
                        changes = list(struct.iter_unpack(">HBB", packed[3:]))
                        require(len(changes) == int.from_bytes(packed[1:3], "big"), "size")
                        for position, old, new in changes:
                            require(rebuilt[position] == old, "before")
                            rebuilt[position] = new
                        current = bytes(rebuilt)
                    require(image == current, "lossy encoding")
                    counts.update(frames=1, full_bytes=len(raw), adaptive_bytes=len(packed),
                                  patch_frames=int(packed[:1] == b'D'), phase_edits=len(delta))
                endpoint = edits(before[-1], after[-1])
                truth = {(offset%64, offset//64, old, new) for offset, old, new in endpoint}
                forecast = set(map(tuple, stamp["decision"]["edits"]))
                goals = set(map(tuple, stamp["decision"]["lift_targets"]))
                if goals:
                    games.add(game)
                details = dict(actual=len(endpoint), nonempty=int(bool(endpoint)),
                               exact_nonempty=int(bool(endpoint) and truth==forecast),
                               lift_control_steps=int(bool(goals)), lift_control_hits=len(goals & truth),
                               lift_control_targets=len(goals))
                counts.update(**details, recovered=len(touched)-len(endpoint),
                              recovery_steps=int(len(touched)>len(endpoint)))
                actions[kind].update(details)
                seen_key = (before, command)
                for name, value in dict(previous=previous_command, recent_size=previous_size,
                     visit=visits[seen_key], scope=(game, before[1], before[2], kind), command=command,
                     frame=before[-1], net=endpoint, ordered=tuple(windows),
                     successor=(after[2], after[-1]), name=(game, step)).items():
                    columns[name].append(value)
                previous_command, previous_size = command, len(endpoint)
                visits[seen_key] += 1
        require(step == 50, "commands")
    for name in ("commands", "continuous", "actual", "nonempty", "exact_nonempty", "lift_control_steps",
                 "lift_control_targets", "lift_control_hits"):
        require(metadata["counts"].get(name, 0) == counts[name], name)
    require(sum(per_step) == metadata["counters"]["native_calls"], "native calls")
    if export is not None:
        export.update(columns)
    def joint(*fields):
        return list(zip(*(columns[field] for field in fields), strict=True))
    results = {}
    for label, inputs in {"action": ("scope",), "command": ("scope", "command"),
                          "visible": ("scope", "command", "frame")}.items():
        results[label] = {}
        for purpose, outputs in {"net": ("net",), "ordered": ("ordered",),
                                 "ordered_successor": ("ordered", "successor")}.items():
            results[label][purpose] = compare_projections(joint(*inputs), joint(*outputs),
                dict(command=columns["command"], frame=columns["frame"], both=joint("command", "frame")),
                columns["name"])
    base = ("scope", "command", "frame")
    history = {}
    outcomes = joint("ordered", "successor")
    for extra in (("previous",), ("recent_size",), ("previous", "recent_size"), ("visit",)):
        history["+".join(extra)] = compare_projections(joint(*base, *extra), outcomes, {}, columns["name"])
    history["visible"] = compare_projections(joint(*base), outcomes, {
        name: columns[name] for name in ("previous", "recent_size", "visit")}, columns["name"])
    online = {}
    for name, extra in (("visible", ()), ("previous", ("previous",)), ("recent_size", ("recent_size",)),
                        ("previous+recent_size", ("previous","recent_size")), ("visit", ("visit",))):
        memory = defaultdict(set)
        stats = Counter()
        for key, outcome in zip(joint(*base,*extra),outcomes,strict=True):
            earlier = memory[key]
            if len(earlier)==1:
                stats["correct" if outcome in earlier else "wrong"] += 1
            else:
                stats["conflict" if earlier else "unseen"] += 1
            earlier.add(outcome)
        require(sum(stats.values())==counts["continuous"],"prefix count")
        online[name] = dict(stats)
    positioned = defaultdict(list)
    for index, signature in enumerate(joint(*base)):
        positioned[signature].append(index)
    examples = []
    for rows in positioned.values():
        for left, right in combinations(rows, 2):
            if outcomes[left] == outcomes[right]:
                continue
            examples.append([dict(event=columns["name"][row], command=columns["command"][row],
                 previous=columns["previous"][row], recent_size=columns["recent_size"][row],
                 actual=len(columns["net"][row])) for row in (left,right)])
    return dict(prefix=online, history=history, examples=examples, counts=counts, actions=actions, routed_games=sorted(games), projection_checks=results,
                native_calls=dict(total=sum(per_step), steps_with_calls=sum(bool(count) for count in per_step),
                                  maximum=max(per_step), percentile_95=sorted(per_step)[(len(per_step)*95+99)//100-1]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(review(parser.parse_args().archive), indent=2, sort_keys=True, ensure_ascii=False))
