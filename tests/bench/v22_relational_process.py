"""Synchronous interpreters for a prospective comparison of frozen programs."""
from contextlib import ExitStack, contextmanager
from pathlib import Path
import json
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
LEARNER = ROOT / "scripts/v22_relational_learner.py"
NATIVE = ROOT / "tests/bench/v22_observed_colift.g"
CONTROL = ROOT / "tests/bench/v22_matched_controls.jl"


def require(ok, message):
    if not ok:
        raise ValueError(message)


class Lines:
    def __init__(self, process):
        self.process = process

    def send(self, line):
        self.process.stdin.write(line+"\n")
        self.process.stdin.flush()

    def read(self):
        row = self.process.stdout.readline()
        if not row.endswith("\n"):
            raise RuntimeError("eof or incomplete record from native interpreter")
        return row[:-1]

    def exchange(self, request):
        self.send(json.dumps(request, separators=(",", ":"), allow_nan=False))
        return json.loads(self.read())


@contextmanager
def lines(argv, cwd, log, learner=False):
    env = {} if learner else dict(os.environ)
    env.update(JULIA_NUM_THREADS="1", JULIA_NUM_GC_THREADS="1", JULIA_NUM_PRECOMPILE_TASKS="1",
               OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    with log.open("xb") as errors, subprocess.Popen(
            argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8", stderr=errors) as process:
        try:
            yield Lines(process)
            process.stdin.close()
            require(process.wait(timeout=30) == 0, f"see {log}")
            require(process.stdout.read() == "", "trailing messages")
        finally:
            if process.poll() is None:
                process.terminate()


class Panel:
    """No shared learned state. Each pass owns its finite-diagram cache."""
    def __init__(self, stack, gap, folder, groups=("learn", "cut"), generator=LEARNER):
        self.processes = {}
        self.native = stack.enter_context(lines(
            [gap, "-A", "-q", "-b", "--quitonbreak", NATIVE], folder, folder/"native.err"))
        self.versions = self.native.read().split()
        require(self.versions[0] == "ready" and len(self.versions) == 4, "native startup")
        for name in groups:
            folder0 = folder / name
            folder0.mkdir()
            proc = stack.enter_context(lines([sys.executable, "-I", "-S", "-B", generator, name],
                                             folder0, folder0/"stderr", learner=True))
            require(json.loads(proc.read()) == {"ready": True}, "unexpected greeting")
            self.processes[name] = proc

    def factor(self, x, y):
        require(0 < len(x) == len(y) <= 8 and
                all(type(k) is int and 1 <= k <= len(x) for k in x+y), "unexpected finite relation")
        self.native.send(" ".join(map(str, [len(x), *x, *y])))
        row = self.native.read().split()
        if row == ["reject"]:
            return None
        require(row == ["factor", *map(str, y)], "wrong factor")
        return y

    def ask(self, arm, **request):
        p = self.processes[arm]
        reply = p.exchange(request)
        while "factor" in reply:
            require(set(reply) == {"factor"}, "mixed factor request")
            reply = p.exchange(dict(result=self.factor(*reply["factor"])))
        return reply

    def close(self, events):
        for name in self.processes:
            require(self.ask(name, op="end") == dict(closed=events), "learner accounting")
        self.native.send("end")


def controls(stack, julia, source, folder):
    argv = [julia, "--startup-file=no", "--compiled-modules=existing",
            "--project="+str(source/"julia/TddESCat"), "-O0", CONTROL, source]
    proc = stack.enter_context(lines(argv, source, folder/"controls.err"))
    info = json.loads(proc.read())
    require(info["ready"], "control initialization")
    return proc, info


def smoke(gap, folder):
    """Exercise actual protocol including a non-functional sample and reversal."""
    folder.mkdir()
    for name in ("learn","cut"):
        smoke_one(gap, folder/name, name)


def smoke_one(gap, folder, arm):
    folder.mkdir()
    with ExitStack() as stack:
        panel = Panel(stack, gap, folder, (arm,))
        require(panel.factor([1, 1], [1, 2]) is None, "negative certificate accepted")
        cmd = (5, -1, -1)
        events = 0
        for j in (1, 2, 3):
            for name in panel.processes:
                panel.ask(name, op="start", shape=[16], data=[int(1 <= x < 3) for x in range(16)], new=True)
            for i in (1, 2, 3):
                events += 1
                for name in panel.processes:
                    msg = panel.ask(name, op="ask", commands=[cmd])
                    state = msg["offers"][0]["fibres"]["1"]["state"]
                    ticket = panel.ask(name, op="select", command=cmd)
                    require(msg["event"] == events == ticket["event"], "stale issue")
                    loc = 1+i*j
                    if i == 2:
                        require(ticket["answers"]["1"] == [[loc], [loc+1]], "synthetic answer")
                        require((state == "generated") == (j == 3 and name == "learn"), "method leakage")
                    frame = [int(loc <= x < loc+2) for x in range(16)]
                    panel.ask(name, op="pay", event=events, frames=[frame], continuous=i < 3)
        panel.close(events)
        print(panel.versions, arm, events)


if __name__ == "__main__":
    smoke(*map(Path, sys.argv[1:]))
