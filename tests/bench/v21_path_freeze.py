"""Freeze 2/3/5-step conditional forecasts without opening a later receipt in the issuing stream."""

from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import json
import resource
import subprocess
import time

from tests.bench import v21_unseen_protocol
from tests.bench.v21_generated_cycle import julia_sources
from tests.bench.v21_unseen_protocol import (
    RESET, Issue, canonical, combine, development, digest, events, require, save,
)


# Ordered evidence, b0841624838fad7320680b64eb0ca3215a8ad00d. These hashes
# bind benchmark inputs, never the predictor's control or value choices.
REFERENCES = {
    "first": "db9b3021c64da0766e75dd12a438e44b8977310d246a3aeecd7d50921f69faae",
    "second": "f9a884512a6e67c63b6210e29d6c810e765455f1108a105769f05223afbe5162",
    "third": "f976bd46eece62966480165ca2e2d2b0fceb0754766cd11b0c93ed45ad08826f",
    "joint": "d48a6024447aba770a69bdee63c6f76566b4195ac2d972ff8f6c21dc93a23fdc",
}
ORDER_COLUMNS = ("capture", "step", "version", "status", "unknown", "count", "sources", "counterexamples", "windows")
FILES = ("frozen.tsv", "programs.tsv", "paths.tsv")


def split(line):
    require(line.endswith(b"\n"), "missing or truncated commitment")
    return line[:-1].decode().split("\t")


def commands(path):
    """First scan extracts *only* dispatch actions. It skips even reset/boundary annotations."""
    values = []
    with gzip.open(path, "rb") as stream:
        for line in stream:
            if line.startswith(b'{"kind":"dispatch",'):
                item = json.loads(line)
                raw = item["value"]["action"]
                require(item["number"] == len(values)+1 and len(raw) == 3 and
                        all(type(v) is int for v in raw) and 1 <= raw[0] <= 7, "bad command tape")
                values.append(tuple(raw))
    require(len(values) == 300, "incomplete dispatch tape")
    return values


def anchor(folder, batch):
    path = folder / batch / "manifest.json"
    require(digest(path) == REFERENCES[batch], "different ordered reference")
    return json.loads(path.read_bytes())


def driver_identity(file, expected):
    # The later compare callback receives a suffix after the ordinary
    # prediction. Pin all other driver bytes to the historical experiment.
    raw = file.read_bytes()
    block = (b"                    if !isnothing(compare)\n"
             b"                        compare(name,step,command,frame,menu,memory,state,overlap,payload,only(fields[6:end]))\n"
             b"                    end\n")
    require(raw.count(block) == 1 and raw.count(b",compare=nothing)") == 1, "missing path callback")
    original = raw.replace(block, b"").replace(b",compare=nothing)", b")")
    require(sha256(original).hexdigest() == expected, "changed root solver")


def inputs(args, files, root):
    native = [*julia_sources(args.source), args.experiment / "scripts/v21_native_solver.jl",
              args.experiment / "tests/bench/v21_cap_fibers.g", args.experiment / "tests/bench/v21_cap_stream.py"]
    spec = root["code"]
    require(len(native) == 50 and all(digest(p) == spec[p.name] for p in native), "unmatched ordered model")
    driver = args.experiment / "tests/bench/v21_generated_freeze.jl"
    driver_identity(driver, spec[driver.name])
    code = [*native, driver, Path(v21_unseen_protocol.__file__),
            Path(__file__), Path(__file__).with_suffix(".jl")]
    labels = {p.name: digest(p) for p in code}
    require(len(labels) == len(code), "source name collision")
    captured = {p.name: digest(p) for p in files}
    require(captured and all(x == root["captures"][k] for k, x in captured.items()), "bad capture identity")
    return dict(batch=args.batch, model=labels, archives=captured, reference=REFERENCES[args.batch],
                policy="known_commands_projected_previous_prefix_rules_v1")


class Journal:
    """Read only bytes already flushed to disk by the predictor before its ready message."""

    def __init__(self, stack, folder):
        self.folder = folder
        self.stack = stack
        self.handles = {}
        self.columns = {}

    def line(self, file):
        if file not in self.handles:
            stream = self.stack.enter_context((self.folder / file).open("rb"))
            self.handles[file] = stream
            self.columns[file] = split(stream.readline())
        data = self.handles[file].readline()
        return data, dict(zip(self.columns[file], split(data), strict=True))

    def packets(self, name, step, sequence):
        if not sequence:
            return []
        packets = []
        for file in FILES[:2]:
            data, values = self.line(file)
            require((values["capture"], values["step"]) == (name, str(step)), "wrong root row")
            packets.append(data)
        for i, action in enumerate(sequence, 1):
            data, values = self.line(FILES[2])
            require((values["capture"], values["step"], values["depth"]) == (name, str(step), str(i))
                    and tuple(int(values[k]) for k in ("action", "column", "row")) == action,
                    "wrong precommitted path")
            packets.append(data)
            if values["next"] != "continue":
                return packets
        raise ValueError("missing terminal marker")

    def finish(self):
        require(len(self.handles) == len(FILES) and all(f.read(1) == b"" for f in self.handles.values()),
                "missing or extra predictions")


def chain(tip, item, sequence, packets):
    return combine(tip, item.wire().encode(), canonical(sequence), *packets)


def stream(worker, journal, ledger, files):
    counts = Counter()
    for path in files:
        name = path.name.removesuffix(".jsonl.gz")
        tape = commands(path)
        tip = combine(name.encode(), canonical(tape))
        print("begin", name, file=worker.stdin)
        seen = 0
        for item in events(path):
            if isinstance(item, Issue):
                sequence = [] if item.command == RESET else tape[item.step-1:item.step+4]
                require(not sequence or sequence[0] == item.command, "dispatch tape drift")
                future = "|".join(",".join(map(str, c)) for c in sequence[1:]) or "-"
                print(item.wire(), future, file=worker.stdin, flush=True)
                require(worker.stdout.readline().strip() == f"ready {item.step}", "unsealed path forecast")
                packets = journal.packets(name, item.step, sequence)
                tip = chain(tip, item, sequence, packets)
                ledger.write(canonical([name, item.step, sequence, tip.hex()]) + b"\n")
                ledger.flush()
                counts["dispatch" if sequence else "reset"] += 1
                counts["queries"] += max(0, len(packets)-2)
                seen += int(bool(sequence))
            else:
                wire = item.wire()
                tip = combine(tip, wire.encode())
                print(wire, file=worker.stdin)
                counts["continuous"] += int(item.aligned)
        require(seen == len(tape), "not all commands received")
        print(name, dict(counts), flush=True)
    return counts


def run(args):
    started = time.perf_counter_ns()
    root = anchor(args.ordered, args.batch)
    folder = development(args.experiment, args.batch)
    files = sorted(folder.glob("*.jsonl.gz"))
    require([p.name for p in files] == sorted(root["captures"]), "missing original archive")
    if args.capture:
        files = [p for p in files if p.name.removesuffix(".jsonl.gz") in args.capture]
        require(len(files) == len(args.capture), "unknown or repeated pilot file")
    source = inputs(args, files, root)
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    launch = [args.julia, "--startup-file=no", "--history-file=no", "--threads=1", "-O1",
              Path(__file__).with_suffix(".jl"), args.source, args.experiment, args.gap, args.gap_root, out]
    save(out / "identity.json", dict(source, launch=list(map(str, launch))))
    with ExitStack() as stack:
        journal = Journal(stack, out)
        log = stack.enter_context((out / "stderr.log").open("xb"))
        raw = stack.enter_context((out / "issued.jsonl.gz").open("xb"))
        ledger = stack.enter_context(gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=2))
        worker = stack.enter_context(subprocess.Popen(launch, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                      stderr=log, text=True))
        counts = stream(worker, journal, ledger, files)
        worker.stdin.close()
        require(worker.wait() == 0 and worker.stdout.read() == "", "Julia path run failed")
        journal.finish()
    require(source == inputs(args, files, anchor(args.ordered, args.batch)), "changed evidence")
    if not args.capture:
        require(digest(out / "frozen.tsv") == root["frozen"], "changed one-step baseline")
        require(all(counts[k] == v for k, v in root["counts"].items()), "incomplete run")
    result = {p.name: dict(bytes=p.stat().st_size, sha256=digest(p)) for p in sorted(out.iterdir())}
    save(out / "sealed.json", dict(source=source, files=result, counts=counts, pilot=bool(args.capture),
                                    elapsed_ns=time.perf_counter_ns() - started,
                                    child_maxrss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                                    python_maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("experiment", "source", "ordered", "output"):
        parser.add_argument(label, type=Path)
    parser.add_argument("batch", choices=REFERENCES)
    parser.add_argument("--julia", type=Path, required=True)
    parser.add_argument("--gap", type=Path, required=True)
    parser.add_argument("--gap-root", required=True)
    parser.add_argument("--capture", action="append", help="optional pilot game build without .jsonl.gz")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
