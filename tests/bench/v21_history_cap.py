"""Finite projection sufficiency by native self pullback, equalizer and quotient.

The generic interface accepts hashable readings. None denotes an unknown value.
JSONL inputs use explicit summary, command and answer fields. Locations only
identify witnesses and are never added to the tested projection.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import json
import subprocess
import time


COUNTS = ("actions", "keys", "repeated", "repeated_actions", "conflicts", "minimum_errors",
          "ordered_pairs", "equal_pairs", "refined_classes")
WORK = ("blocks", "included", "widest", "block_squares", "pullback", "equalizer", "native_calls",
        "native_squares", "native_pullback", "native_equalizer", "bridges", "gap_ms")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(path):
    value = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            value.update(block)
    return value.hexdigest()


def write_json(path, value):
    with path.open("xb") as stream:
        stream.write(canonical(value) + b"\n")


def options(parser):
    parser.add_argument("--gap", type=Path, required=True)
    parser.add_argument("--gap-root", required=True)
    parser.add_argument("--width", type=int, default=16)
    parser.add_argument("--cache", type=int, default=512)


class Native:
    def __init__(self, executable, roots, width, cache, log):
        require(2 <= width <= 64 and 0 <= cache <= 65536, "invalid tile or cache size")
        script = Path(__file__).resolve().with_suffix(".g")
        self.command = [str(executable), "-l", roots, "-b", "-q", "-r", "-A", "-m", "128m", "-o", "768m",
                        "-K", "1536m", "--quitonbreak", "--alwaystrace", str(script)]
        self.log = log
        self.width, self.cache = width, cache
        self.measure = Counter()
        self.metadata = dict(launch=self.command, width=width, cache=cache, script=digest(script),
                             executable=digest(executable), bridge=digest(Path(__file__)))

    def send(self, data):
        self.child.stdin.write(data)
        self.child.stdin.flush()
        self.measure["input_bytes"] += len(data)

    def read(self, name):
        raw = self.child.stdout.readline()
        self.measure["output_bytes"] += len(raw)
        fields = raw.split()
        require(raw.endswith(b"\n") and fields and fields[0] == name.encode(),
                f"native CAP expected {name}, received {raw[:100]!r}")
        return fields[1:]

    def __enter__(self):
        started = time.perf_counter_ns()
        self.stderr = self.log.open("xb")
        try:
            self.child = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          stderr=self.stderr)
            versions = self.read("ready")
            self.metadata["versions"] = dict(zip(("gap", "cap", "finsets"),
                                                  (x.decode() for x in versions), strict=True))
            self.send(f"{self.cache}\n".encode())
            self.measure["startup_ns"] = time.perf_counter_ns() - started
        except BaseException:
            self.close()
            raise
        return self

    def close(self):
        try:
            if hasattr(self, "child"):
                self.child.stdin.close()
                self.child.stdout.close()
                self.child.wait()
        finally:
            self.stderr.close()

    def __exit__(self, kind, _, trace):
        try:
            if kind is None:
                self.send(b"0\n")
                [templates] = self.read("finished")
                self.metadata["templates"] = int(templates)
                require(self.child.stdout.read() == b"" and self.child.wait() == 0, "invalid GAP termination")
        finally:
            self.close()

    def query(self, atoms):
        """Only send integer labels, never user expressions, records, or outcome code."""
        require(atoms and all(len(row) == 3 and all(type(x) is int and x > 0 for x in row)
                              for row in atoms), "invalid positive atom indices")
        started = time.perf_counter_ns()
        data = f"{len(atoms)} {self.width}\n" + "".join(f"{a} {c} {y}\n" for a, c, y in atoms)
        self.send(data.encode())
        stats = Counter(dict(zip(COUNTS, map(int, self.read("classes")), strict=True)))
        groups = [int(x) - 1 for x in self.read("input")]
        refined = [int(x) - 1 for x in self.read("refined")]
        work = Counter(dict(zip(WORK, map(int, self.read("work")), strict=True)))
        self.measure.update(questions=1, native_wall_ns=time.perf_counter_ns() - started)
        require(work["included"] - work["bridges"] == stats["repeated_actions"] and
                0 <= work["widest"] <= self.width and work["native_calls"] <= work["blocks"] and
                work["native_equalizer"] <= work["native_pullback"] <= work["native_squares"] and
                work["equalizer"] <= work["pullback"] <= work["block_squares"], "CAP workload disagreement")
        return stats, groups, refined, work


@dataclass
class Result:
    counts: Counter
    work: Counter
    input_classes: list
    refined_classes: list
    groups: list


def direct(keys, answers):
    groups = defaultdict(lambda: defaultdict(list))
    for index, (key, answer) in enumerate(zip(keys, answers, strict=True)):
        groups[key][answer].append(index)
    totals = Counter({name: 0 for name in COUNTS})
    for alternatives in groups.values():
        sizes = [len(members) for members in alternatives.values()]
        n = sum(sizes)
        totals.update(actions=n, keys=1, repeated=int(n > 1), repeated_actions=n if n > 1 else 0,
                      conflicts=int(len(sizes) > 1), minimum_errors=n - max(sizes), ordered_pairs=n * n,
                      equal_pairs=sum(x * x for x in sizes), refined_classes=len(sizes))
    return totals, groups


def relabel(labels, identities, positions):
    """Bijection, not just a count check. Reject any split, merge or non-idempotent quotient."""
    require(len(labels) == len(positions), "lost quotient member")
    forward, backward = {}, {}
    for i, index in enumerate(labels):
        require(0 <= index < len(labels) and labels[index] == index, "invalid quotient representative")
        key = identities[i]
        require(forward.setdefault(key, index) == index and backward.setdefault(index, key) == key,
                "native class disagrees with direct grouping")
    return [positions[x] for x in labels]


def assess(engine, records):
    """Test (summary, command) -> answer on the known domain, returning exact witness indices."""
    started = time.perf_counter_ns()
    keys, answers, known = [], [], []
    rows = [None] * len(records)
    split = rows.copy()
    for i, (state, command, answer) in enumerate(records):
        if state is not None and command is not None and answer is not None:
            keys.append((state, command))
            answers.append(answer)
            known.append(i)
    totals, groups = direct(keys, answers)
    direct_ns = time.perf_counter_ns() - started
    task = time.perf_counter_ns()
    work = Counter()
    if known:
        # Independent atoms for each field, not pre-grouped rows or conflict hints.
        contexts, commands, outputs = {}, {}, {}
        atoms = [(contexts.setdefault(s, len(contexts) + 1), commands.setdefault(c, len(commands) + 1),
                  outputs.setdefault(a, len(outputs) + 1)) for (s, c), a in zip(keys, answers, strict=True)]
        observed, base_ids, refined_ids, work = engine.query(atoms)
        require(observed == totals, f"native aggregate disagreement {observed} {totals}")
        inputs = relabel(base_ids, keys, known)
        refined = relabel(refined_ids, list(zip(keys, answers, strict=True)), known)
        for where, initial, final in zip(known, inputs, refined, strict=True):
            rows[where], split[where] = initial, final
    work["cap_and_validation_ns"] = time.perf_counter_ns() - task
    work["direct_ns"] = direct_ns
    work["unrestricted_square"] = len(known) ** 2
    totals["unknown"] = len(records) - len(known)
    # Each known key is represented by all of its distinct answers and original occurrence indices.
    classes = [[[known[i] for i in members] for members in group.values()] for group in groups.values()]
    return Result(totals, work, rows, split, classes)


def generic(source, dest, engine):
    readings, origins = [], []
    opener = gzip.open if source.suffix == ".gz" else open
    with opener(source, "rb") as stream:
        for i, line in enumerate(stream, 1):
            item = json.loads(line)
            values = [item[name] for name in ("summary", "command", "answer")]
            readings.append(tuple(None if x is None else canonical(x) for x in values))
            origins.append(item.get("location", i))
    result = assess(engine, readings)
    witnesses = []
    for group in result.groups:
        if len(group) > 1:
            witnesses.append(dict(first=origins[group[0][0]], other=origins[group[1][0]],
                                  multiplicities=list(map(len, group))))
    write_json(dest / "partition.json", dict(counts=result.counts, work=result.work, witnesses=witnesses,
                                             locations=origins, input=result.input_classes,
                                             refined=result.refined_classes, index_base=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    options(parser)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    frozen = digest(args.source)
    with Native(args.gap, args.gap_root, args.width, args.cache, args.output / "gap.log") as engine:
        generic(args.source, args.output, engine)
    require(frozen == digest(args.source), "input changed")
    write_json(args.output / "manifest.json", dict(input=frozen, partition=digest(args.output / "partition.json"),
                                                   native=engine.metadata, measured=engine.measure))


if __name__ == "__main__":
    main()
