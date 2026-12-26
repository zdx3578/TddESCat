"""Dense geometric oracle for the sparse rebinding and inverse-image service."""
import argparse
from itertools import chain, product
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v22_partition_audit import kernel, require
from v22_response_audit import nearest


def group(values):
    return [[len(values)], list(chain.from_iterable(values))]


def trial_order(talk):
    rng = random.Random(4629)
    count = 0
    for _ in range(256):
        inputs = []
        for _ in range(rng.randint(1, 65)):
            n, a = rng.randint(2, 16), rng.randint(1, 6)
            inputs.append([rng.randint(0, 4), rng.randint(1, 7), rng.randint(1, 7), rng.randint(0, n), n, a,
                           rng.randint(0, 63) if a == 6 else -1, rng.randint(0, 63) if a == 6 else -1,
                           rng.randint(0, 63), rng.randint(0, 63)])
        inputs.extend(inputs[:3])
        rng.shuffle(inputs)
        count += len(inputs)
        weights = [(int(t == 0), int(c > 1), int(b > 1), int(v == n), c, n, -t)
                   for t, c, b, v, n, *_ in inputs]
        ordered = sorted(range(len(inputs)), key=lambda i: (tuple(-v for v in weights[i]), inputs[i][5:]))
        result = talk(17, len(inputs), "trial_order", inputs)
        require(result == [v for i in ordered for v in (i+1, *weights[i])], "order or multiplicity changed")
    return count


def obligations(talk):
    rng = random.Random(212642)
    counts = [0]*4
    domain = list(product([0, 1, 2, 5, 63], repeat=2))
    for _ in range(160):
        writes = {p: (*p, *rng.sample([0, 1, 143, 255], 2)) for p in rng.sample(domain, rng.randrange(26))}
        inputs = group(writes.values()) if writes else [[0]]
        expected = []
        n = rng.randint(1, 12)
        for _ in range(n):
            task = []
            for p in rng.sample(domain, rng.randint(1, len(domain))):
                effect = (*p, *rng.sample([0, 1, 143, 255], 2))
                if p in writes and rng.getrandbits(1):
                    effect = writes[p]
                valid = rng.randint(0, 1)
                task.append((*effect, valid))
                result = 1 if not valid else 2 if p not in writes else 3 if writes[p] != effect else 0
                expected.append(result)
                counts[result] += 1
            inputs += group(task)
        require(talk(18, n, "obligations", inputs) == expected, "incorrect postprocessor mask")
    require(min(counts) > 0, "missing obligation outcomes")
    return dict(zip(("satisfied", "protected", "omitted", "overwritten"), counts))


def verify(talk):
    rng = random.Random(220104)
    readings = candidates = bindings = absent = tied = overlaps = 0
    for h, w in [(2, 5), (4, 3), (6, 6), (8, 7)]:
        grid = list(product(range(w), range(h)))
        for rep in range(20):
            colours = [0, 1, 2, 255][:1+rep % 4]
            frame = [rng.choice(colours) for _ in grid]
            sites = sorted(rng.sample(grid, rng.randint(2, len(grid))))
            if rep == 0:
                sites = [(0, 0), (0, 2)] if h >= 3 else [(0, 0), (2, 0)]
            points = list(product(range(-2, w+2), range(-2, h+2)))
            events = [(1, 6, x, y) for x, y in points]+[(1, a, -1, -1) for a in range(1, 6)]
            result = talk(13, len(events), "offsets",
                          [[1], *group(sites), list(chain.from_iterable(events))])
            original = {}
            ptr = 0
            for _, action, x, y in events:
                count = result[ptr]
                delta = tuple(zip(result[ptr+1:ptr+1+2*count:2], result[ptr+2:ptr+1+2*count:2], strict=True))
                ptr += 1+count*2
                if action != 6:
                    require(not delta, "spurious position on non-click")
                    continue
                require(delta == nearest(sites, (x, y)), "not all equally near member offsets preserved")
                original.setdefault(delta, []).append((x, y))
                tied += len(delta) > 1
                readings += 1
            require(ptr == len(result), "trailing offsets")
            body = group(sites)
            for word in original:
                body += group(word)
            out = talk(14, len(original), "inverse", body)
            ptr = 0
            for word, wanted in original.items():
                count, probes = out[ptr:ptr+2]
                ptr += 2
                bound = list(zip(out[ptr:ptr+2*count:2], out[ptr+1:ptr+2*count:2], strict=True))
                ptr += 2*count
                # The service returns the full preimage, including off-screen
                # alternatives. Compare it to an independently bounded search.
                dx, dy = word[0]
                full = [(x, y) for x in range(dx, w+dx) for y in range(dy, h+dy)
                        if nearest(sites, (x, y)) == word]
                require(full == bound and set(wanted) <= set(bound) and probes <= len(sites),
                        "incorrect role inverse")
                candidates += count
            require(ptr == len(out), "trailing inverse answer")
            ox, oy = sites[0]
            pattern = [(x-ox, y-oy, frame[y*w+x]) for x, y in sites]
            # Include a different or occluded original member with the same shape.
            other = [*pattern[:-1], (*pattern[-1][:2], (pattern[-1][2]+1) % 256)]
            out = talk(15, 2, "rebind", [[h, w], frame, *group(pattern), *group(other)])
            ptr = 0
            for template in (pattern, other):
                anchor, seeds, checked, count = out[ptr:ptr+4]
                ptr += 4
                answer = list(zip(out[ptr:ptr+2*count:2], out[ptr+1:ptr+2*count:2], strict=True))
                ptr += count*2
                expected = [(x, y) for x, y in grid if all(
                    0 <= x+dx < w and 0 <= y+dy < h and frame[(y+dy)*w+x+dx] == v
                    for dx, dy, v in template)]
                require(answer == expected and seeds == min(frame.count(v) for _, _, v in template)
                        and frame.count(template[anchor-1][2]) == seeds and checked <= seeds*(len(sites)-1),
                        "lost or inconsistent role bijection")
                bindings += count
                overlaps += count > 1
                absent += count == 0
            require(ptr == len(out), "trailing bijection")
            for hints in [[(ox, oy)], grid[::3], [(-1, -1)]]:
                body = [[h, w], frame, *group(pattern), *group(hints)]
                b, visited, _, seeds, _, count, *raw = talk(16, 1, "restrict", body)
                full = [(x, y) for x, y in grid if all(
                    0 <= x+dx < w and 0 <= y+dy < h and frame[(y+dy)*w+x+dx] == v
                    for dx, dy, v in pattern)]
                anchored = sorted(set(hints) & set(full))
                selected = list(zip(raw[::2], raw[1::2], strict=True))
                require(b == int(bool(anchored)) and selected == (anchored or full[:2])
                        and len(selected) == count and visited <= seeds, "restriction changed eligible bindings")
    require(min(absent, tied, overlaps) > 0, "insufficient negative coverage")
    return dict(readings=readings, tied=tied, inverse_sites=candidates, rebound=bindings, absent=absent,
                multiple=overlaps, trials=trial_order(talk), obligations=obligations(talk))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    with kernel(parser.parse_args().settings) as (ask, metrics):
        report = verify(ask)
    print(json.dumps(dict(results=report, transport=metrics), indent=2))
