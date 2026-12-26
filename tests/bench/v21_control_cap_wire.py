"""Keep the ordinary first-step and multi-step encodings beside the new control ledger."""

from contextlib import ExitStack
import gzip
import json
import subprocess
import time
import tomllib

from tests.bench.v21_control_cap_native import HERE
from tests.bench.v21_unseen_protocol import require


FIELDS = {
    "frozen": ("capture step action column row adjacent formal transfer context combined standalone enriched "
               "tested opposed mixed separated recovered ambiguous conflicts disputed recurrent spatial local "
               "generated").split(),
    "paths": ("capture step depth action column row next before after net dependencies equalizers comparisons "
              "matches version status unknown count sources counterexamples windows axes clocks advances state").split(),
}


class Actor:
    def __init__(self, args):
        self.command = [str(args.julia), "--startup-file=no", "--history-file=no", "--threads=1",
                        "--compiled-modules=existing", "--project="+str(args.source/"julia/TddESCat"), "-O1",
                        str(HERE/"v21_control_cap_export.jl")]
        self.wanted = tomllib.loads((args.project/"config/v21_local_run.toml").read_text())["versions"]
        self.cost = dict(launch_ns=0, receipt_ns=0, predict_ns=0, input_bytes=0, output_bytes=0)
        self.proc = None

    def __enter__(self):
        start = time.perf_counter_ns()
        self.proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.banner = json.loads(self.proc.stdout.readline())
        self.cost["launch_ns"] = time.perf_counter_ns()-start
        if self.banner.get("julia") != self.wanted["julia"]:
            self.__exit__(ValueError)
            raise ValueError("wrong Julia version")
        return self

    def __exit__(self, exc_type, *_):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write(b"quit\n")
                self.proc.stdin.flush()
            except BrokenPipeError:
                pass
        self.proc.stdin.close()
        tail = self.proc.stdout.read()
        self.proc.stdout.close()
        code = self.proc.wait()
        if exc_type is None:
            require(code == 0 and not tail, "unclean Julia exit")

    def send(self, index, kind, *words):
        start = time.perf_counter_ns()
        payload = (" ".join(map(str, (kind, *words)))+"\n").encode()
        self.proc.stdin.write(payload)
        self.proc.stdin.flush()
        raw = self.proc.stdout.readline()
        self.cost[kind+"_ns"] += time.perf_counter_ns()-start
        self.cost["input_bytes"] += len(payload)
        self.cost["output_bytes"] += len(raw)
        require(raw, "truncated Julia record")
        value = json.loads(raw)
        require(value["index"] == index, "wrong prefix in Julia response")
        return value

    def observe(self, meta, event):
        return self.send(meta["index"], "receipt", meta["index"], *meta["command"], int(event.aligned),
                         event.height, event.width, event.pixels.hex(), *event.menu)

    def predict(self, index, arm, keys):
        value = self.send(index, "predict", arm, *keys)
        require(len(value["forecasts"]) == len(keys), "truncated predicted path")
        return value["forecasts"]


def agreement(model, query, moves, forecasts):
    occupied = list(query["start"])
    chain = [occupied]
    for key, frame in zip(moves, forecasts, strict=True):
        op = model["operations"][key-1]
        require(op["command"] == frame["command"], "wrong concrete action")
        occupied = sorted(op["move"][slot-1] for slot in occupied)
        require(occupied == [i for i, v in enumerate(frame["values"], 1) if v == query["color"]],
                "abstraction did not commute")
        chain.append(occupied)
    return chain


def net(writes):
    return " ".join(",".join(map(str, change)) for change in writes) or "hold"


class Tables(ExitStack):
    def __init__(self, output):
        super().__init__()
        self.flows = {}
        for name, fields in FIELDS.items():
            raw = self.enter_context((output/(name+".tsv.gz")).open("xb"))
            stream = self.enter_context(gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                                                       compresslevel=6, mtime=0))
            self.flows[name] = stream
            self.write(name, fields)

    def write(self, name, values):
        require(len(values) == len(FIELDS[name]), "bad table shape")
        self.flows[name].write(("\t".join(map(str, values))+"\n").encode())

    def publish(self, ident, model, branch, meta, archive, epoch):
        step = meta["step"]+1
        current = meta["image"]
        def source(i):
            return archive[i][0]["step"]
        for depth, (key, frame) in enumerate(zip(branch["keys"], branch["forecasts"], strict=True), 1):
            op = model["operations"][key-1]
            cmd = frame["command"]
            unknown = frame["side"] == "unknown"
            single = set(op["windows"]) == {1}
            status = "unknown_net" if unknown else "direct" if single else "uncertain"
            scope = "duration_and_content" if not single else "content" if unknown else "none"
            endpoint = "unknown" if unknown else net(frame["writes"])
            expected = "-" if unknown else frame["image"]
            if depth == 1:
                # No other predictor or comparison was invoked in this trial.
                self.write("frozen", (ident, step, *cmd, *(["unknown"]*5), "unasked", "unasked",
                                     *([0]*11), endpoint))
            edges = ",".join(str(source(i)) for i in op["sources"])
            reads = [source(i) for i in range(epoch, meta["index"]+1)]
            if depth > 1:
                reads.insert(0, 1-depth)
            final = depth == len(branch["keys"])
            reason = "no_prestate" if unknown else ("complete" if depth == 5 else "tail") if final else "continue"
            windows = "-" if unknown or not single else "." if endpoint == "hold" else endpoint
            self.write("paths", (ident, step, depth, *cmd, reason, current, expected, endpoint,
                                 ",".join(map(str, reads)), 0, 0, 0, 1, status, scope, int(single),
                                 edges, "", windows, "", "", "", ""))
            if unknown:
                break
            current = expected
        for stream in self.flows.values():
            stream.flush()


def initial(model, event):
    return [event.image[g[0][1]*event.width+g[0][0]] for g in model["members"]]
