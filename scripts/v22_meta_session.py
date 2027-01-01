"""One causal interface for prospective dispatch and a separate recorded-prefix audit."""
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import tomllib

from scripts.v22_failure_algebra import require
from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_native import native


def freeze(ticket):
    record = dict(event=ticket.event, command=ticket.command, before=sha256(ticket.before).hexdigest(),
                answer=None if ticket.command[0] == 7 else sha256(ticket.answer).hexdigest(),
                selected=ticket.selected, probe=ticket.probe,
                offers=[(item.method, item.program.origins, sha256(item.endpoint).hexdigest())
                        for item in ticket.offers])
    if ticket.pairs:
        record["comparisons"] = [pair.seal(ticket.before) for pair in ticket.pairs]
    return record


def unpack(raw):
    require(raw and raw[0] and all(len(row) == len(raw[0]) for row in raw), "invalid public frame")
    return (len(raw), len(raw[0])), bytes(value for row in raw for value in row)


class Session:
    def __init__(self, gate, stream, *, live, paired=True, profile=None):
        self.paired, self.profile = paired, profile
        self.gate, self.stream, self.live = gate, stream, live
        self.kernel = None
        self.digest = sha256()
        self.steps = 0
        self.segments = 0
        self.stats = Counter()
        self.window = Counter()
        self.ticket = None

    def write(self, kind, record):
        row = dict(kind=kind, segment=self.segments, step=self.steps, record=record)
        line = json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"
        self.digest.update(line)
        self.stream.write(line)
        if self.live and kind == "issue":
            self.stream.flush()
            os.fsync(self.stream.fileno())

    def start(self, shape, image):
        require(self.ticket is None, "unsettled predecessor")
        self.segments += 1
        self.kernel = Kernel(shape, image, self.gate.factor, paired=self.paired, profile=self.profile)

    def issue(self, command, shape, image):
        require(self.ticket is None and self.kernel is not None and not self.kernel.closed and
                self.kernel.grid.shape == shape and self.kernel.before == image, "crossed prefix")
        self.ticket = self.kernel.ask(tuple(command))
        self.steps += 1
        record = freeze(self.ticket)
        record["rules"] = [[(law.fields, law.mapping) for law in offer.program.rules]
                           for offer in self.ticket.offers]
        self.write("issue", record)

    def settle(self, command, aligned, shape, frames):
        require(self.ticket is not None and tuple(command) == self.ticket.command and
                type(aligned) is bool and frames and
                (not aligned or shape == self.kernel.grid.shape), "wrong public receipt")
        result = self.kernel.pay(self.ticket, frames[-1] if aligned else None,
                                 windows=frames if aligned else ())
        count = Counter(commands=1, aligned=int(aligned))
        if aligned:
            correct = result["status"] == "right"
            changed = bool(result["changed"])
            count.update(used=int(self.ticket.selected is not None), correct=int(correct),
                         added=int(correct and changed), lost=int(not correct and not changed),
                         changed=int(changed))
            for row in result.get("contributions", ()):
                count["observed/" + row["state"]] += 1
                if row["charged"]:
                    count.update(credited=1, gained=int(row["net"] > 0), sacrificed=int(row["net"] < 0),
                                 equivalent=int(row["same"]), replaced=int(not row["same"]))
            result["proofs"] = self.kernel.native.new
        self.stats.update(count)
        self.window.update(count)
        self.write("receipt", result)
        self.ticket = None
        if self.steps % 5 == 0:
            self.write("review", dict(self.window))
            self.window.clear()
        if not aligned:
            self.start(shape, frames[-1])

    def audit(self, command, prior, data, aligned):
        require(not self.live, "a receipt cannot open a prospective experiment")
        if command[0] == 0:
            self.start(*unpack(data["frame"][-1]))
            return
        self.issue(command, *unpack(prior["frame"][-1]))
        shape, image = unpack(data["frame"][-1])
        frames = tuple(unpack(frame)[1] for frame in data["frame"]) if aligned else (image,)
        self.settle(command, aligned, shape, frames)

    def report(self):
        require(self.ticket is None and self.steps == self.stats["commands"], "missing payment")
        return dict(prospective=self.live, authority=False, counts=dict(self.stats),
                    segments=self.segments, transcript=self.digest.hexdigest(), tail=dict(self.window))


@contextmanager
def configured(settings):
    config = tomllib.loads(Path(settings).read_text(encoding="utf-8"))
    versions = [config["versions"][key] for key in ("gap", "cap", "finsets_for_cap")]
    with native(config["executable"], config["package_roots"]) as gate:
        require(gate.versions == versions, "wrong native factor runtime")
        yield gate
