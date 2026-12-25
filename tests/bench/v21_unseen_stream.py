"""Commit all native arms before a public SDK action. No look-ahead stream."""

from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
import gzip
import json
import logging
import os
import subprocess
import time

from tests.bench.v21_unseen_protocol import (
    RESET, Issue, Sampler, canonical, check_members, combine, events, parse_prediction,
    require, save, validate_reply,
)


@dataclass(frozen=True)
class Commitment:
    seal: str
    prediction: tuple
    members: dict


class Output:
    """Read the flushed row and its pre-receipt provenance exactly once."""

    def __init__(self, stack, root, arm, development):
        self.stack = stack
        self.root = root
        self.arm = arm
        self.development = development
        self.handles = {}
        self.keys = {}

    def take(self, name, issue, prior, sources):
        if issue.command == RESET:
            return Commitment(combine(b"reset", canonical(issue.step)).hex(), (), {})
        packets = []
        values = {}
        for key in ("frozen.tsv", "programs.tsv", "members.jsonl"):
            if key not in self.handles:
                stream = self.stack.enter_context((self.root / key).open("rb"))
                self.handles[key] = stream
                if key.endswith(".tsv"):
                    self.keys[key] = stream.readline().decode().rstrip("\n").split("\t")
            data = self.handles[key].readline()
            require(data.endswith(b"\n"), "missing precommitted row")
            packets.append(data)
            if key.endswith(".tsv"):
                row = dict(zip(self.keys[key], data.decode().rstrip("\n").split("\t"), strict=True))
                require(row["capture"] == name and int(row["step"]) == issue.step, "mismatched event")
                values[key] = row
        frozen = values["frozen.tsv"]
        require(tuple(int(frozen[k]) for k in ("action", "column", "row")) == issue.command, "command drift")
        prediction = parse_prediction(frozen["generated"], prior)
        entry = json.loads(packets[-1])
        check_members(entry, self.arm, name, issue, prior, sources, self.development)
        labels = sorted(row["kind"] + "." + row["status"] for row in entry["bindings"])
        count = sum(len(r["held"]) for r in entry["bindings"] if r["status"] == "issued")
        programs = values["programs.tsv"]
        require((",".join(labels) or "-") == programs["bindings"] and count == int(programs["held"]),
                "membership sidecar incomplete")
        return Commitment(combine(*packets).hex(), prediction, entry)

    def finish(self):
        require(len(self.handles) == 3 and all(stream.read(1) == b"" for stream in self.handles.values()),
                "absent or trailing commitment")


class Worker:
    def __init__(self, stack, command, root, arm, development):
        self.arm = arm
        root.mkdir()
        self.command = command
        self.stderr = stack.enter_context((root / "stderr.log").open("xb"))
        self.engine = None
        self.pending = []
        stack.callback(self.close)
        self.output = Output(stack, root, arm, development)
        self.root = root

    def close(self):
        proc = self.engine
        if proc is None:
            return
        if not proc.stdin.closed:
            try:
                proc.stdin.close()
            except BrokenPipeError:
                pass
        proc.stdout.close()
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=60)

    def send(self, wire):
        self.pending.append(wire)

    def flush(self):
        if self.engine is None:
            save(self.root / "launch.json", dict(command=self.command, started_ns=time.time_ns()))
            self.engine = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=self.stderr, text=True)
        for line in self.pending:
            print(line, file=self.engine.stdin)
        self.engine.stdin.flush()
        self.pending.clear()

    def offer(self, item):
        # A previous receipt and boundary precede this issue in the FIFO.
        self.send(item.wire())
        self.flush()

    def issue(self, name, item, prior, sources):
        require(self.engine.stdout.readline().strip() == f"ready {item.step}",
                f"missing precommit from {self.arm} at {item.step}")
        return self.output.take(name, item, prior, sources)

    def finish(self):
        self.flush()
        self.engine.stdin.close()
        require(self.engine.stdout.read() == "" and self.engine.wait() == 0, f"native {self.arm} failed")
        self.output.finish()
        save(self.root / "completed.json", dict(finished_ns=time.time_ns(), status=0))


class Prefix:
    """Only an aligned ordinary command can be a member witness."""

    def __init__(self):
        self.prior = None
        self.step = 0
        self.sources = set()
        self.aligned = set()
        self.pending = None

    def issue(self, item):
        require(self.pending is None, "unsettled command")
        require(item.step == self.step + (item.command != RESET), "crossed command")
        previous = self.prior.current[0] if self.prior else "GAME_OVER"
        require(previous != "WIN" and (previous == "GAME_OVER") == (item.command == RESET), "illegal reset")
        self.pending = item
        self.step = item.step

    def settle(self, reply):
        require(self.pending is not None and reply.step == self.pending.step, "crossed reply")
        if self.prior is None or self.prior.current[1] != reply.current[1]:
            self.sources.clear()
            self.aligned.clear()
        self.sources.add(str(reply.step))
        if reply.aligned:
            self.aligned.add(str(reply.step))
        self.prior = reply
        self.pending = None


def member_scope(commitment, prefix):
    for row in commitment.members.get("bindings", ()):
        require(set(row["reads"]) <= prefix.aligned, "non-evidence member source")


def compare(outputs):
    if "route" in outputs and "masked" in outputs:
        require(outputs["route"].prediction == outputs["masked"].prediction,
                "mask changed the parent outside its treatment")


class Panel:
    def __init__(self, workers, width):
        require(0 < width and workers and len({w.arm for w in workers}) == len(workers), "invalid panel")
        self.workers = workers
        self.width = width
        self.counts = Counter()
        self.latency = {}

    def begin(self, name):
        require(name and name.split() == [name], "invalid capture name")
        self.name = name
        self.prefix = Prefix()
        for engine in self.workers:
            engine.send(f"begin {name}")

    def issue(self, item):
        self.prefix.issue(item)
        answers = {}
        for i in range(0, len(self.workers), self.width):
            group = self.workers[i:i + self.width]
            start = {}
            for engine in group:
                start[engine.arm] = time.monotonic_ns()
                engine.offer(item)
            for engine in group:
                signed = engine.issue(self.name, item, self.prefix.prior, self.prefix.sources)
                self.latency[engine.arm] = time.monotonic_ns() - start[engine.arm]
                member_scope(signed, self.prefix)
                answers[engine.arm] = signed
        compare(answers)
        self.counts["reset" if item.command == RESET else "dispatch"] += 1
        return {arm: output.seal for arm, output in answers.items()}

    def settle(self, reply):
        self.prefix.settle(reply)
        self.counts["continuous"] += reply.aligned
        line = reply.wire()
        for engine in self.workers:
            engine.send(line)

    def finish(self):
        require(self.prefix.pending is None, "unfinished SDK call")
        for engine in self.workers:
            engine.finish()


@contextmanager
def workers(launches, root, dev, width):
    with ExitStack() as stack:
        panel = Panel([Worker(stack, cmd, root / arm, arm, dev) for arm, cmd in launches.items()], width)
        yield panel
        panel.finish()


def replay(panel, path):
    panel.begin(path.name.removesuffix(".jsonl.gz"))
    for item in events(path):
        if isinstance(item, Issue):
            panel.issue(item)
        else:
            panel.settle(item)
    return panel.prefix.step


class PublicSDK:
    def __init__(self, bundle, output):
        from arc_agi import Arcade, OperationMode
        from arcengine import GameAction

        self.action = GameAction.from_id
        self.arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(bundle / "environment_files"),
                             recordings_dir=str(output), logger=logging.getLogger("v21_unseen"))
        require(self.arcade.operation_mode == OperationMode.OFFLINE, "unexpected SDK mode")

    def call(self, game, issue):
        action, x, y = issue.command
        if not action and issue.step == 0:
            self.environment = self.arcade.make(game)
            require(self.environment is not None, "SDK failed to open")
            result = self.environment.observation_space
        elif not action:
            result = self.environment.reset()
        else:
            args = {"x": x, "y": y} if action == 6 else {}
            result = self.environment.step(self.action(action), data=args)
        require(result is not None and result.frame, "missing public reply")
        echoed = result.action_input
        return dict(state=result.state.name, levels_completed=result.levels_completed,
                    win_levels=result.win_levels, full_reset=result.full_reset,
                    available_actions=result.available_actions,
                    action_input=dict(id=echoed.id.value, data=echoed.data),
                    frame=[f.tolist() for f in result.frame])


def append(stream, kind, step, value, durable=False):
    stream.write(canonical(dict(kind=kind, number=step, value=value, time_ns=time.time_ns())) + b"\n")
    stream.flush()
    if durable:
        os.fsync(stream.fileno())


def collect(panel, sdk, path, seed, slot, profile):
    """Call a public environment only after all arms have committed this input."""
    name = path.name.removesuffix(".jsonl.gz")
    policy = Sampler(seed, slot, profile["run_lengths"])
    panel.begin(name)
    with gzip.open(path, "xb", compresslevel=3) as stream:
        while panel.prefix.step < profile["commands"]:
            prior = panel.prefix.prior
            if prior and prior.current[0] == "WIN":
                break
            opening = prior is None or prior.current[0] == "GAME_OVER"
            command = RESET if opening else policy.choose(prior)
            number = panel.prefix.step + int(not opening)
            record = dict(initial=prior is None) if opening else dict(action=list(command))
            issue = Issue(number, command, record)
            record["sealed"] = panel.issue(issue)
            record["predict_ns"] = dict(panel.latency)
            append(stream, "reset" if opening else "dispatch", number, record, durable=True)
            value = sdk.call(name, issue)
            append(stream, "receipt", number, value)
            reply = validate_reply(value, issue, prior)
            panel.settle(reply)
            append(stream, "settlement", number, dict(aligned=reply.aligned))
    return panel.prefix.step
