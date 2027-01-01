"""Run the existing finite-map verifier. All submitted relations are local ordinal tables."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import subprocess

from scripts.v22_failure_algebra import require

CHECK = Path(__file__).resolve().parents[1] / "tests/bench/v22_observed_colift.g"


class Native:
    def __init__(self, worker):
        self.worker = worker
        self.trace = sha256()
        self.calls = 0
        self.cache = {}
        greeting = self.receive()
        require(len(greeting) == 4 and greeting[0] == "ready", "finite set startup")
        self.versions = greeting[1:]

    def receive(self):
        line = self.worker.stdout.readline()
        require(line.endswith("\n"), "native verifier interrupted")
        self.trace.update(line.encode())
        return line.split()

    def factor(self, inputs, outputs):
        count = len(inputs)
        require(0 < count == len(outputs) and
                all(type(code) is int and 1 <= code <= count for code in (*inputs, *outputs)),
                "noncanonical input")
        key = tuple(inputs), tuple(outputs)
        if key not in self.cache:
            message = " ".join(map(str, (count, *inputs, *outputs))) + "\n"
            self.trace.update(message.encode())
            self.worker.stdin.write(message)
            self.worker.stdin.flush()
            reply = self.receive()
            require(reply == ["reject"] or reply == ["factor", *map(str, outputs)], "invalid certificate")
            self.cache[key] = None if reply == ["reject"] else tuple(outputs)
        self.calls += 1
        return self.cache[key]

    def report(self):
        return dict(versions=self.versions, calls=self.calls, canonical_tables=len(self.cache),
                    negative=sum(value is None for value in self.cache.values()),
                    verifier=sha256(CHECK.read_bytes()).hexdigest(), trace=self.trace.hexdigest())


@contextmanager
def native(executable, roots=()):
    paths = ["-l", ";".join(map(str, roots))] if roots else []
    with subprocess.Popen([executable, *paths, "-A", "-q", "-r", "-b", "--quitonbreak", CHECK],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as worker:
        try:
            gate = Native(worker)
            yield gate
            worker.stdin.write("end\n")
            worker.stdin.close()
            require(worker.stdout.read() == "" and worker.wait() == 0, "native verifier failed")
        finally:
            if worker.poll() is None:
                worker.kill()
