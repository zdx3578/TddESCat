"""Apply the complete ordinary FinSet incidence table to issued terminal histories.

Every retained offset carries the full incidence support. A rejected offset
needs only a failed equation and the positive which bounded the initial search.
These smaller certificates are not used to claim factorability on all rows.
"""
import argparse
from collections import Counter, defaultdict
import gzip
from itertools import product
import json
from pathlib import Path

import numpy as np

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require
from tests.bench.v22_inverse_check import check


def enumerate_factors(mask):
    rows = [(i//3, i % 3) for i in range(6) if mask & (1 << i)]

    def admits(size, projection, outputs, codomain):
        return any(all(values[projection(s)] == outputs(o) for s, o in rows)
                   for values in product(range(codomain), repeat=size))

    return (admits(1, lambda s: 0, lambda o: int(o == 0), 2),
            admits(2, int, lambda o: int(o == 0), 2), admits(2, int, int, 3),
            all(s == int(o == 0) for s, o in rows), all(o == 1-s for s, o in rows))


def finite_basis(log):
    lines = log.read_text().splitlines()
    require(lines and lines[0].startswith("gap ") and len(lines) == 64, "missing native output")
    table = {}
    for mask, line in enumerate(lines[1:], start=1):
        tag, index, *result = line.split()
        values = tuple(map(int, result))
        require(tag == "incidence" and index == str(mask) and values == enumerate_factors(mask),
                "wrong native factor")
        table[mask] = values
    return table


class Evidence:
    def __init__(self, before, after):
        self.before = before
        self.after = after
        self.pad = None

    def visible(self):
        if self.pad is None:
            h, w = self.before.shape
            self.pad = np.pad(self.before, ((h-1, h-1), (w-1, w-1)), constant_values=-1)
        return self.pad


class Support:
    def __init__(self, old, new):
        self.old, self.new = old, new
        self.bound = self.visited = 0
        self.live = None
        self.complete = 0
        self.failures = Counter()

    def extend(self, rows, cost):
        # Initialize only from a measured positive. Any earlier absences
        # must be applied when this first finite bound becomes available.
        if self.live is None:
            for t in range(self.bound, len(rows)):
                r = rows[t]
                self.bound += 1
                hits = np.argwhere((r.before == self.old) & (r.after == self.new))
                if len(hits):
                    self.live = np.argwhere(r.before == self.new)-hits[0]
                    cost["seed_offsets"] += len(self.live)
                    break
        if self.live is None:
            return
        for t in range(self.visited, len(rows)):
            if not len(self.live):
                break
            self.refine(rows[t], cost)
        self.visited = len(rows)

    def refine(self, r, cost):
        ys, xs = np.nonzero(r.before == self.old)
        out = r.after[ys, xs]
        h, w = r.before.shape
        for outcome, group in enumerate((out == self.new, out == self.old,
                                         (out != self.old) & (out != self.new))):
            idx = np.flatnonzero(group)
            if not len(idx):
                continue
            # Fast failure on a few witnesses, with a bounded incidence block
            # for the remaining offsets. No skipped offset can be accepted.
            i = 0
            while i < len(idx):
                active = self.live
                if not len(active):
                    return
                batch = 4 if i == 0 and len(active) > 64 else max(1, 65536//len(active))
                p = idx[i:i+batch]
                seen = r.visible()[active[:, 0, None]+(ys[p]+h-1), active[:, 1, None]+(xs[p]+w-1)] == self.new
                cost["cell_checks"] += seen.size
                keep = np.all(seen, axis=1) if outcome == 0 else ~np.any(seen, axis=1)
                if not keep.all():
                    # All seeds see the original positive. Record the actual
                    # violating row type as a sufficient rejection witness.
                    bad = (1 << 3) | (1 << (3*int(outcome != 0)+outcome))
                    self.failures[bad] += int((~keep).sum())
                    self.live = active[keep]
                i += len(p)
            self.complete |= 1 << (3*int(outcome == 0)+outcome)

    def certify(self, proof, table, cost, rejected, accepted):
        count = proof["count"]
        if self.live is None:
            require(count is None and proof["positive"] is None, "unbounded signature")
            cost["unbounded"] += 1
            return
        require(self.live[:, ::-1].tolist() == proof["offsets"] and len(self.live) == count,
                "native scalar and incidence supports differ")
        for code, total in self.failures.items():
            require(not table[code][3], "omitted admissible offset")
            rejected[code] += total
        if not count:
            cost["impossible"] += 1
            return
        collapsed, binary, classified, exact, restores = table[self.complete]
        require(exact and binary and (not collapsed) == bool(proof["split"])
                and restores == (proof["third"] is None), "wrong inverse certificate")
        accepted[self.complete] += count
        cost["nonempty"] += 1
        cost["split"] += 1-collapsed
        cost["two_value_factor"] += int(not collapsed and restores)
        cost["binary_without_restore"] += int(not collapsed and not restores)
        cost["third_role_conflict"] += 1-classified


def audit(directory, answers, native):
    index = check(directory, answers)
    table = finite_basis(native)
    cost, rejected, accepted = Counter(), Counter(), Counter()
    buckets, cache = defaultdict(list), {}
    with gzip.open(directory/"native.jsonl.gz") as f, answers.open("rb") as stream:
        rows = map(json.loads, f)
        for record in rows:
            if record["op"] == "start":
                frame = np.array(record["frame"], dtype=np.int16)
                buckets.clear()
                cache.clear()
                continue
            cmd = tuple(record["command"])
            packet = json.loads(next(stream))["verdict"] or {}
            for proof in packet.get("proofs", []):
                key = cmd, proof["prior"], proof["target"]
                if key not in cache:
                    cache[key] = Support(*key[1:])
                    cost["fits"] += 1
                problem = cache[key]
                problem.extend(buckets[cmd], cost)
                problem.certify(proof, table, cost, rejected, accepted)
            paid = next(rows)
            after = np.array(paid["frame"], dtype=np.int16)
            if paid["continuous"]:
                buckets[cmd].append(Evidence(frame, after))
            else:
                buckets.clear()
                cache.clear()
            frame = after
    require(cost["unbounded"]+cost["impossible"]+cost["nonempty"] == index["totals"]["proofs"],
            "incomplete factor coverage")
    return dict(native=file_digest(native), answers=index["native"], registration=index["registration"],
                work=cost, negative_witnesses=rejected, full_supports=accepted, authority=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "answers", "native"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    print(json.dumps(audit(a.directory, a.answers, a.native), sort_keys=True))
