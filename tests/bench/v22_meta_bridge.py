"""Exercise the public play boundary on original recorded commands only.

The archived controller is never scored as a new controller. Its immutable
outputs are consumed sequentially to check the deployable session transport.
"""
from collections import Counter
from hashlib import sha1, sha256
from pathlib import Path
from tempfile import TemporaryFile
import argparse
import gzip
import json

from scripts.v22_meta_session import Session, native
from tests.bench.v21_quotient_live import play, take
from tests.bench.v21_unseen_protocol import Issue, RESET, require, validate_reply


class Recorded:
    def __init__(self, stream, audit):
        self.stream = stream
        self.audit = audit
        self.step = 0
        self.prior = None
        self.raw = None
        self.pending = None

    def __call__(self, line, *, answer=True):
        if line == "reset":
            require(not answer and self.pending is None, "crossed reset")
            self.pending = Issue(self.step, RESET, take(self.stream, "reset", self.step))
            return
        if line.startswith("issue "):
            require(self.pending is None and line == "issue " + " ".join(map(str, self.prior.menu)),
                    "different public command menu")
            self.step += 1
            entry = take(self.stream, "dispatch", self.step)
            self.pending = Issue(self.step, tuple(entry["action"]), entry)
            return entry["decision"]
        require(self.pending is not None, "receipt without issue")
        data = take(self.stream, "receipt", self.step)
        reply = validate_reply(data, self.pending, self.prior)
        require(line == reply.wire(), "different public endpoint")
        self.audit.audit(self.pending.command, self.raw, data, reply.aligned)
        self.prior, self.raw, self.pending = reply, data, None
        return take(self.stream, "settlement", self.step)


def check(index, root, gate):
    manifest = json.loads(index.read_bytes())["final"]
    require(len(manifest["files"]) == 25, "missing public games")
    summary = Counter()
    traces = {}
    for game, identity in sorted(manifest["files"].items()):
        path = root / manifest["directory"] / game
        content = path.read_bytes()
        require(sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest() == identity,
                "wrong public archive")
        with (gzip.open(path, "rb") as recorded, gzip.open(path, "rb") as public,
              TemporaryFile() as log, TemporaryFile() as audit):
            first, second = Session(gate, log, live=False), Session(gate, audit, live=False)
            controller = Recorded(recorded, second)
            play(game, 50, None, controller, public, first)
            require(not recorded.read(1) and first.report() == second.report(), "prefix handoff drift")
            log.seek(0)
            audit.seek(0)
            original = log.read()
            require(original == audit.read(), "different issue or payment records")
            require(sum(json.loads(row)["kind"] == "review" for row in original.splitlines()) == 10,
                    "missing five-action review")
            summary.update(first.report()["counts"])
            traces[game] = sha256(original).hexdigest()
    return dict(counts=summary, traces=traces, native=gate.report(), prospective=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    args = parser.parse_args()
    with native(args.gap.resolve()) as gate:
        print(json.dumps(check(args.index, args.root, gate), sort_keys=True))
