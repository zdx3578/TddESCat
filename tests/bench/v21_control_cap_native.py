"""Native CAP workers. Keep every pullback, condition and layer for rechecking."""

from collections import Counter
from hashlib import sha256
from math import factorial, prod
from pathlib import Path
import subprocess
import time
import tomllib

from tests.bench import v21_inverse_review as inverse
from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_unseen_protocol import require


HERE = Path(__file__).parent


def row(*items):
    return (" ".join(map(str, items))+"\n").encode()


def normalized(first, second, move):
    labels = {}

    def ids(sequence):
        return [labels.setdefault(item, len(labels)+1) for item in sequence]

    return dict(move=move, left=ids(first), right=ids(second))


def binding_response(request, line):
    name, pairs, accepted, *fields = line.decode().split()
    p, good, n = int(pairs), int(accepted), len(request["move"])
    require(name == "binding" and len(fields) == 2*p+good+n, "incomplete binding")
    data = list(map(int, fields))
    ok = data[2*p:2*p+good]
    require(sorted(ok) == list(range(1, n+1)), "assignment contradicts measured signatures")
    classes = data[2*p+good:]
    left, right = data[:p], data[p:2*p]
    require(all(1 <= i <= n for i in left+right), "foreign projection")
    sizes = Counter(classes)
    require(sum(k*k for k in sizes.values()) == p, "incomplete quotient")
    count = prod(factorial(v) for v in sizes.values())
    return dict(left=left, right=right, agreement=ok, classes=classes, count=str(count))


class Native:
    """Cache a literal finite diagram only. No member, command or colour inference is shared."""

    def __init__(self, args, temporary, emit):
        self.arguments = args
        self.config = args.project/"config/v21_local_run.toml"
        self.wanted = tomllib.loads(self.config.read_text())["versions"]
        self.folder, self.emit = temporary, emit
        self.bindings, self.graphs = {}, {}
        self.cost = Counter()
        self.timings = {}
        self.proc = None

    def __enter__(self):
        launch = [str(self.arguments.gap), "-l", self.arguments.gap_root, "-b", "-q", "-r", "-A",
                  "--quitonbreak", "--alwaystrace", str(HERE/"v21_control_cap_binding.g")]
        begin = time.perf_counter_ns()
        self.proc = subprocess.Popen(launch, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        version = self.proc.stdout.readline().decode().split()
        self.timings["binding_launch_ns"] = time.perf_counter_ns()-begin
        self.versions = {k: self.wanted[k] for k in inverse.PACKAGES[:3]}
        if version != ["versions", *self.versions.values()]:
            self.proc.stdin.close()
            self.proc.wait()
            raise ValueError("wrong native package versions")
        return self

    def __exit__(self, exc_type, *_):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write(b"0\n")
                self.proc.stdin.flush()
            except BrokenPipeError:
                pass
        self.proc.stdin.close()
        tail = self.proc.stdout.read()
        self.proc.stdout.close()
        rc = self.proc.wait()
        if exc_type is None:
            require(rc == 0 and tail == b"done\n", "incomplete CAP session")

    def binding(self, question, usage):
        key = stamp(question)
        request = b"".join(row(*question[part]) for part in ("move", "left", "right"))
        self.cost[usage+"_queries"] += 1
        self.cost["binding_logical_bytes"] += len(request)
        if key not in self.bindings:
            begin = time.perf_counter_ns()
            self.proc.stdin.write(request)
            self.proc.stdin.flush()
            reply = self.proc.stdout.readline()
            self.cost["binding_wait_ns"] += time.perf_counter_ns()-begin
            result = binding_response(question, reply)
            self.emit(dict(kind="binding", key=key, request=question, reply=reply.decode(), result=result))
            self.bindings[key] = result
            self.cost.update(binding_physical=1, binding_input=len(request), binding_output=len(reply),
                             binding_pairs=len(result["left"]), agreeing=len(result["agreement"]))
        return key, int(self.bindings[key]["count"])

    def layers(self, graph):
        content = inverse.wire(graph)
        key = sha256(content).hexdigest()
        self.cost["layer_queries"] += 1
        self.cost["layer_logical_bytes"] += len(content)
        if key not in self.graphs:
            directory = self.folder/key
            cap = inverse.native(graph, self.arguments.gap, self.arguments.gap_root, self.config, directory)
            self.timings[key] = cap.pop("elapsed_ns")
            require(not cap["stderr_bytes"], "GAP warning")
            require(all(cap["versions"][k] == v for k, v in self.versions.items()), "inconsistent native path")
            self.emit(dict(kind="layers", key=key, request=content.decode(),
                           reply=(directory/"output.txt").read_text(), result=cap))
            self.graphs[key] = cap
            self.cost.update(layer_physical=1, layer_input=cap["input_bytes"], layer_output=cap["output_bytes"],
                             pullbacks=cap["pullbacks"], equalizers=cap["projection"]["equalizers"],
                             inverse_members=cap["projection"]["inverse_members"])
        cap = self.graphs[key]
        self.cost.update(logical_pullbacks=cap["pullbacks"],
                         logical_equalizers=cap["projection"]["equalizers"])
        return key, cap


def signatures(model, archive, op):
    """Return columns for the empirical support, in local binding order."""
    ids = op["bindings"]
    leaders = [model["members"][site-1][0] for site in ids]
    at = {site: index for index, site in enumerate(ids, 1)}
    move = [at[op["move"][site-1]] for site in ids]

    def read(index):
        event = archive[index][1]
        return [event.image[y*event.width+x] for x, y in leaders]

    before = list(zip(*(read(index-1) for index in op["sources"]), strict=True))
    after = list(zip(*(read(index) for index in op["sources"]), strict=True))
    return normalized(before, after, move)


def narrow(original, ids, wanted, keys, column):
    """Condition a fixed repeated map on the proposed path, without adding evidence."""
    times = [i for i, key in enumerate(keys) if key == wanted]

    def refine(side, delta):
        return [(label, tuple(column[t+delta][site-1] for t in times))
                for label, site in zip(original[side], ids, strict=True)]

    return normalized(refine("left", 0), refine("right", 1), original["move"])


def explain(native, model, archive):
    labels, witnesses = [], []
    total = 1
    for op in model["operations"]:
        request = signatures(model, archive, op)
        key, count = native.binding(request, "support")
        require(str(count) == op["alternatives"], "CAP and Julia support disagree")
        labels.append(request)
        witnesses.append(key)
        total *= count
    return labels, dict(bindings=witnesses, alternatives=str(total))


def forecast_witnesses(native, model, query, labels, keys, initial, frames):
    """How many existing assignments also predict the exact hypothetical trajectory?"""
    colours = [initial, *(frame["values"] for frame in frames)]
    occupied = [[v == query["color"] for v in vals] for vals in colours]
    totals = Counter(dict(occupancy=1, contents=1))
    proof = []
    for k, (op, base) in enumerate(zip(model["operations"], labels, strict=True), 1):
        record = {}
        for label, readings in (("occupancy", occupied), ("contents", colours)):
            key, count = native.binding(narrow(base, op["bindings"], k, keys, readings), label)
            record[label] = key
            totals[label] *= count
        proof.append(record)
    return dict(components=proof, occupancy=str(totals["occupancy"]), contents=str(totals["contents"]))
