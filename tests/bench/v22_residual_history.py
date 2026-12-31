"""Two archived comparisons, using the unmodified native member results of study 31.

Run the study once and point 'prepare' at its root. No study code is imported.
The event join, finite systems, solutions and all public windows are pinned.
Only hypotheses present before the dispatch enter the comparisons.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from struct import unpack_from
import sys

import numpy as np

from scripts import v22_residual_processes as residual
from scripts.v22_generated_reads import original
from scripts.v22_operational import digest, require
from tests.bench.v22_whole_history import SUMMARY, rows

BATCHES = {
    300: (SUMMARY,
          "0b5111857a55de6e91c565d3b71657057c7e6e2850ff680dbef129cbc0fed615",
          "ca6c3dcd8b3d3534abf447db306b958942a8deb343c51dd012881385e4e0d741",
          "9f5d820886ad81f59427a0e41f44d7c8799c0ed75de5b0b96e9f8e7b62491852"),
    50: ("00683c094a403185d7379a40b0cc9f95cb03e1fd17d05d668e729ee8c7df653f",
         "d9aaf0d6eb65b54b31757291f27c74987571a61d0408463ca0b6467f66db7d4d",
         "8b4e9c07ff94aa56eba4c6b0dfb49c10c6f443884569596ea4acaaa632c68c3c",
         "c9cc313694f4c4d4a7307e81fc6ddfca16d9d0b96982c8390ba4666e5c62abc7"),
}


def native(path, length):
    for name, expected in zip(("events.json", "systems.g", "solved.jsonl"), BATCHES[length][1:], strict=True):
        require(sha256((path/name).read_bytes()).hexdigest() == expected, f"native input mismatch {name}")
    solved = [json.loads(line)[0] for line in (path/"solved.jsonl").read_text().splitlines()]
    for game, serial, segment, action, shifts in json.loads((path/"events.json").read_text()):
        yield (game, serial, segment, tuple(action)), [
            (tuple(group), tuple(delta)) for delta, code in shifts for group in solved[code] if len(group) > 1]


def footprint(frame, group):
    ys, xs = np.nonzero(np.isin(frame, group))
    if xs.size:
        origin = int(xs.min()), int(ys.min())
        offsets = tuple(zip((xs-origin[0]).tolist(), (ys-origin[1]).tolist()))
        return origin, offsets, frame[ys, xs].tobytes()


def transition(before, after):
    if after is None or before[1] != after[1]:
        return None
    origin, offsets, _ = before
    dest, _, paint = after
    return (dest[0]-origin[0], dest[1]-origin[1]), paint


def observe(history, frame, after, command, group):
    old = footprint(frame, group)
    if old is None:
        return
    step = transition(old, footprint(after, group))
    if step is not None:
        (x, y), offsets, _ = old
        dx, dy = step[0]
        covered = {(i+dx, j+dy) for i, j in offsets}
        left = [(i, j, int(after[y+j, x+i])) for i, j in offsets if (i, j) not in covered]
        step = (*step, left)
    history[old[1]].append((command, old[0], old[2], step))


def lookup(records, query):
    """All inclusion-minimal sufficient keys must be seen and agree."""
    minimal = {}
    for width in range(len(query)+1):
        for indices in combinations(range(len(query)), width):
            if any(set(key) <= set(indices) for key in minimal):
                continue
            table = defaultdict(set)
            for values, label in records:
                table[tuple(values[i] for i in indices)].add(label)
            if all(len(out) == 1 for out in table.values()):
                selected = table.get(tuple(query[i] for i in indices))
                if not selected:
                    return None
                minimal[indices] = next(iter(selected))
    outputs = set(minimal.values())
    if len(outputs) == 1:
        return outputs.pop()


def project(frame, body, program):
    if program is None:
        return None
    (x, y), shape, _ = body
    (dx, dy), paint, rest = program
    h, w = frame.shape
    cells = {(x+i, y+j): c for i, j, c in rest}
    cells.update({(x+i+dx, y+j+dy): c for (i, j), c in zip(shape, paint, strict=True)})
    if all(0 <= i < w and 0 <= j < h for i, j in cells):
        # These include unchanged old ports and every target, so none may
        # be overwritten even when its local output equals the prior value.
        return sorted([[j*w+i+1, c] for (i, j), c in cells.items()])


def request(frame, command, group, start, history):
    body = footprint(frame, group)
    if body is None:
        return None
    origin, shape, paint = body
    relevant = history.get(shape, [])
    same = [row for row in relevant if row[0] == command]
    if not same or same[-1][-1] is None:
        return None
    base = same[-1][-1]
    revised = None
    if all(step is not None for _, _, _, step in relevant):
        step = lookup([((x, colors), moved[0]) for _, x, colors, moved in same], (origin, paint))
        if step is not None:
            palette = lookup([((moved[0], colors), moved[1]) for _, _, colors, moved in relevant], (step, paint))
            if palette is not None:
                fill = next(moved[2] for _, _, _, moved in reversed(same) if moved[0] == step)
                revised = step, palette, fill
    return dict(group=list(group), start=start, base=project(frame, body, base), revised=project(frame, body, revised))


def records(path, length, long_inputs):
    files = sorted((path/"hist").glob("*.jsonl.gz"))
    require(len(files) == 25, "missing game archive")
    native_rows = native(path, length)
    checksum = sha256()
    previous = None
    seen = set()
    for index, source in enumerate(files, 1):
        prefix = bytearray()
        game = source.name[:4]
        for record in rows(source, index, prefix, length=length, inputs=long_inputs if length == 300 else None):
            checksum.update(record)
            _, tick, button, x, y, _, n = unpack_from("<7i", record)
            _, _, segment, _ = unpack_from("<4i", prefix, len(prefix)-16)
            command = button, x, y
            key = game, tick, segment, command
            expected, roots = next(native_rows)
            require(expected == key, "member table crossed a public boundary")
            frames = np.frombuffer(record, np.uint8, offset=28).reshape(n, 64, 64)
            frame = frames[0]
            if previous != (game, segment):
                previous = game, segment
                groups = {}
                samples = []
                origins = {}
            event, before = f"{index}/{tick}", f"{index}/{tick-1}"
            identity = game, command, sha256(frame.tobytes()).hexdigest()
            offers = []
            for group, (start, history) in groups.items():
                offer = request(frame, command, group, start, history)
                if offer is not None:
                    offers.append(offer)
            first = identity not in seen
            if offers:
                seen.add(identity)
            # Historical V21 receipts do not identify V22 confirmation
            # groups. This conservative replay merges repeats on identical
            # inputs, and leaves unchanged observations without an origin.
            changed = bool(np.any(frame != frames[1:]))
            origin = digest(identity) if changed else None
            yield record, frames, samples, origins, dict(
                game=game, tick=tick, segment=segment, event=event, command=list(command),
                origin=origin, first=first, unseen=length == 300 or identity not in long_inputs, offers=offers)
            sample = original(dict(event_id=event, before_ref=before), list(command), frame.ravel(),
                              [image.ravel() for image in frames[1:]])
            samples.append(sample)
            origins[event] = origin
            # The roots from this response become available only after
            # both the existing local and outside requests were frozen.
            for group, delta in roots:
                old, new = footprint(frame, group), footprint(frames[-1], group)
                require(old is not None and transition(old, new)[0] == delta, "unbound membership solution")
                groups.setdefault(group, (len(samples), defaultdict(list)))
            for group, (_, history) in groups.items():
                observe(history, frame, frames[-1], command, group)
    require(next(native_rows, None) is None and checksum.hexdigest() == BATCHES[length][0], "changed public archive")


def prepare(study, output):
    long_inputs = set()
    output.mkdir(exist_ok=True)
    for length in BATCHES:
        count = opportunities = 0
        path = study if length == 300 else study/"repeat"
        binary = output/f"{length}.bin"
        with (output/f"{length}.jsonl").open("x") as ledger:
            with binary.open("xb") as frames:
                for record, _, _, _, entry in records(path, length, long_inputs):
                    frames.write(record)
                    ledger.write(json.dumps(entry, separators=(",", ":"))+"\n")
                    count += 1
                    opportunities += len(entry["offers"])
        print(length, count, opportunities, BATCHES[length][0], flush=True)


def compose(before, ports, plan):
    if ports is None:
        return None, None
    predicted = before.flatten()
    support = set()
    for p, value in ports:
        predicted[p-1] = value
        support.add(p)
    if not residual.protect(plan, support, frame=before):
        return predicted, None
    result = predicted.copy()
    for p, value in plan["writes"]:
        result[p-1] = value
    return predicted, result


def verify_result(actual, size, offer, samples, origins, frames, entry, mode, rebuild):
    group, start = offer["group"], offer["start"]
    plan = residual.propose(samples, frames[0], group, start, (), mode, rebuild=rebuild)
    require(plan["sources"] and entry["event"] not in plan["sources"] and
            plan["sources"][-1] == samples[-1].event, "future or missing source")
    prior = {origins[source] for source in plan["sources"]}
    origin = entry["origin"]
    independence = "overlap" if origin is not None and origin in prior else (
        "unknown" if origin is None or None in prior else "separate")
    base, previous = compose(frames[0], offer["base"], plan)
    revised, joined = compose(frames[0], offer["revised"], plan)
    # The current endpoint enters the comparisons only after these calls.
    after = frames[-1]

    def hit(prediction):
        return None if prediction is None else bool(np.array_equal(prediction, after.ravel()))

    outside = residual.measure(plan, group, frames[0], after)
    expected = dict(event=entry["event"], group=group, start=start, mode=mode, ref=plan["ref"],
                    status=plan["status"], writes=plan["writes"], independence=independence, outside=outside,
                    base=hit(base), previous=hit(previous), revised=hit(revised), joined=hit(joined))
    require(actual["size"] == size and digest(actual["row"]) == digest(expected),
            f"divergent {mode} replay {size} {entry['event']}: {actual['row']} vs {expected}")
    return expected, plan


def score(bucket, row, split):
    bucket["opportunities"] += 1
    bucket[row["status"]] += 1
    bucket["disagreement_seen"] += split
    bucket["revised_offered"] += row["revised"] is not None
    bucket["revised_hits"] += row["revised"] is True
    bucket["outside_hits"] += row["outside"]["correct"] is True
    # Use the local forecast unchanged when this extra program abstains.
    retained = row["revised"] if row["joined"] is None else row["joined"]
    bucket["fallback_hits"] += retained is True
    if row["joined"] is None:
        bucket["unanswered"] += 1
        return
    require(all(row[name] is not None for name in ("revised", "previous", "base")), "unpaired comparison")
    bucket["common"] += 1
    for field in ("base", "revised", "previous", "joined"):
        bucket[field] += row[field]
    bucket["won"] += row["joined"] and not row["revised"]
    bucket["lost"] += row["revised"] and not row["joined"]
    bucket["wrong"] += not row["joined"]
    bucket["known_zero"] += not row["writes"]
    bucket["empty_correct"] += not row["writes"] and row["outside"]["correct"]


def audit(study, ledger, output, modes):
    generator = None
    if "rebuilt" in modes:
        from scripts.v22_finite_discovery import rebuild
        generator = rebuild
    require(modes and len(modes) == len(set(modes)) and all(m in residual.MODES for m in modes),
            "invalid or duplicate mode")
    long_inputs = set()
    report = {}
    with ledger.open() as stream:
        for size in BATCHES:
            path = study if size == 300 else study/"repeat"
            results = defaultdict(lambda: defaultdict(Counter))
            costs = defaultdict(Counter)
            first_divergence = {}
            failures = []
            for _, frames, samples, origins, entry in records(path, size, long_inputs):
                for offer in entry["offers"]:
                    predictions = {}
                    for mode in modes:
                        raw = json.loads(next(stream))
                        row, plan = verify_result(raw, size, offer, samples, origins, frames, entry, mode, generator)
                        predictions[mode] = row
                        clock = (plan["proof"] or {}).get("clock", {})
                        split = clock.get("disagreement", False)
                        buckets = ["total", "game_"+entry["game"], "action"+str(entry["command"][0]),
                                   "origin_"+row["independence"]]
                        if entry["first"]:
                            buckets.append("first")
                            if entry["unseen"]:
                                buckets.append("unique_new")
                                if row["independence"] == "separate":
                                    buckets.append("unique_new_separate")
                        for bucket in buckets:
                            score(results[mode][bucket], row, split)
                        cost = costs[mode]
                        values = raw["cost"]
                        if not cost:
                            cost.update({"first_"+key: value for key, value in values.items()})
                        else:
                            cost.update(values)
                        cost["calls"] += 1
                        cost["sources"] += len(plan["sources"])
                        cost["pairs"] += clock.get("checked", 0)
                        if mode == "rebuilt" and plan["proof"]:
                            proof = plan["proof"]["certificate"]
                            cost["primitives"] += proof["charged"]
                            cost["checks"] += proof["checks"]
                            results[mode]["reasons"][proof["reason"]] += 1
                        if split or (row["revised"] and row["joined"] is False):
                            detail = dict(game=entry["game"], tick=entry["tick"], group=offer["group"], mode=mode,
                                          command=entry["command"], trigger=plan["trigger"], event=entry["event"],
                                          alternatives=plan["alternatives"], writes=plan["writes"],
                                          outside=row["outside"], origin=row["independence"])
                            if split:
                                first_divergence.setdefault(plan["binding"], detail)
                            if row["revised"] and row["joined"] is False:
                                failures.append(detail)
                    if "rate" in predictions:
                        base = predictions["rate"]
                        for mode, row in predictions.items():
                            other = results[mode]["paired_rate"]
                            if base["joined"] is not None and row["joined"] is not None:
                                other["common"] += 1
                                other["rate"] += base["joined"]
                                other[mode+"_hits"] += row["joined"]
                            elif base["joined"] is not None:
                                other["rate_only"] += 1
                                other["correct_missed"] += base["joined"]
                                other["wrong_avoided"] += not base["joined"]
                            elif row["joined"] is not None:
                                other["additional"] += 1
                                other["additional_hits"] += row["joined"]
            report[size] = dict(results=results, costs=costs, failures=failures,
                                first_divergence=list(first_divergence.values()), authority=False,
                                origin_rule="changed public windows grouped by game, full command and prior pixels")
            for mode, buckets in results.items():
                summary = buckets["total"]
                require(summary["fallback_hits"] == summary["revised_hits"]+summary["won"]-summary["lost"] and
                        summary["common"]+summary["unanswered"] == summary["opportunities"], "lost coverage")
                print(size, mode, dict(summary), flush=True)
        require(not stream.read(1), "extra trials")
    with output.open("x") as out:
        json.dump(report, out, sort_keys=True, indent=2)
        out.write("\n")


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare(Path(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] == "audit":
        audit(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]),
              sys.argv[5:] or ["rate", "period", "consensus", "removed"])
    else:
        raise SystemExit("prepare STUDY OUTPUT_DIR | audit STUDY LEDGER REPORT [MODES...]")
