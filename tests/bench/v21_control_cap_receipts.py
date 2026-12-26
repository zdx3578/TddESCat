"""Read physical SDK records without importing the SDK or its execution loop."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import gzip
import json

from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_verify as verifier
from tests.bench.v21_unseen_protocol import canonical, combine, digest, require


PUBLIC = ("action_input", "available_actions", "full_reset", "levels_completed", "state", "win_levels")


@dataclass(frozen=True)
class Sample:
    header: dict
    shape: tuple
    pixels: bytes

    @property
    def frames(self):
        _, h, w = self.shape
        return [self.pixels[k:k+h*w] for k in range(0, len(self.pixels), h*w)]

    @property
    def command(self):
        key = self.header["action_input"]
        fields = key["data"]
        return [key["id"], fields.get("x", -1), fields.get("y", -1)]

    def signature(self):
        return combine(canonical(self.header), canonical(self.shape), self.pixels).hex()


def historical(path):
    """Decode all windows independently of the executor's SDK conversion."""
    result = []
    with gzip.open(path, "rt") as stream:
        for row in map(json.loads, stream):
            if row["kind"] == "receipt":
                body = row["value"]
                header = {k: body[k] for k in PUBLIC}
                images = body["frame"]
                shape = len(images), len(images[0]), len(images[0][0])
                data = b"".join(bytes(line) for image in images for line in image)
                result.append(Sample(header, shape, data))
    return result


def manifest(args):
    source, _ = verifier.signed(args.signed)
    certificate = inputs.read(args.verified/"verified.json")
    start = inputs.read(args.sdk/"start.json")
    end = inputs.read(args.sdk/"finish.json")
    require(start["mode"] == "offline" and all(start[k] == source["origin"][k] for k in ("game", "sdk", "catalog")),
            "unrelated SDK replay")
    require(start["program"] == digest(Path(__file__).with_name("v21_control_cap_sdk.py")) and
            start["helper"] == digest(args.project/"scripts/v21_adjacent_interventions.py"),
            "different SDK program")
    require(end["start"] == digest(args.sdk/"start.json") and end["ledger"] == digest(args.sdk/"actual.jsonl.gz"),
            "different SDK stream")
    require(start["verified"] == digest(args.verified/"verified.json") and
            start["agenda"] == certificate["agenda"] == digest(args.verified/"agenda.jsonl.gz") and
            start["seal"] == certificate["seal"] == digest(args.signed/"sealed.json") and
            certificate["code"] == verifier.files(), "missing independent gate")
    require(all(certificate[k] == v for k, v in start["counts"].items()), "different schedule size")
    return source, certificate, start, end


class PublicLedger:
    def __init__(self, archive, sdk):
        self.histories = {tag: historical(path) for tag, path in archive.items()}
        self.prefix = {tag: [meta["prefix"] for meta, _ in inputs.tape(path)] for tag, path in archive.items()}
        self.clock = inputs.read(sdk/"start.json")["created_ns"]
        self.stream = inputs.records(sdk/"actual.jsonl.gz")
        self.lookahead = None
        self.samples = []
        self.seen = set()
        self.comparisons = Counter()
        self.shared = {}
        self.counts = Counter()
        self.next("seal", dict(start=digest(sdk/"start.json")))

    def next(self, kind, body=None):
        item, self.lookahead = self.pending, None
        moment = item.pop("time_ns")
        require(moment >= self.clock and item.pop("kind") == kind, "out-of-order public record")
        self.clock = moment
        if body is not None:
            require(item == body, "wrong "+kind+" binding")
        return item

    def read(self, job, role, index, cmd):
        fields = dict(job=job, side=role, number=index)
        self.next("dispatch", dict(command=cmd, **fields))
        if self.pending["kind"] == "sample":
            row = self.next("sample")
            sample = Sample(row["header"], tuple(row["shape"]), bytes.fromhex(row["pixels"]))
            key = sample.signature()
            n, h, w = sample.shape
            require(key not in self.seen and key == row["digest"] and row["sample"] == len(self.samples)
                    and min(n, h, w) > 0 and len(sample.pixels) == n*h*w
                    and tuple(sorted(sample.header)) == PUBLIC, "corrupt or unbound sample")
            self.seen.add(key)
            self.samples.append(sample)
        item = self.next("receipt")
        pos = item.pop("sample")
        require(0 <= pos < len(self.samples) and item == fields, "wrong receipt address")
        result = self.samples[pos]
        require(result.command == cmd, "SDK command echo differs")
        return result, pos

    @property
    def pending(self):
        if self.lookahead is None:
            self.lookahead = next(self.stream)
        return self.lookahead

    def session(self, job):
        series, n, branch = job["series"], job["index"], job["id"]
        history = self.histories[series]
        require(job["prefix"] == self.prefix[series][n], "different historical prefix")
        self.next("open", dict(job=branch, prefix=job["prefix"], planned=len(job["commands"])))
        self.counts.update(sessions=1, initial=1)
        for i in range(n+1):
            expected = history[i]
            current, _ = self.read(branch, "prefix", i, expected.command)
            require(current == expected, "nonidentical SDK prefix")
            self.counts["confirmed_prefix"] += 1
            if i:
                self.counts["prefix_resets" if current.command[0] == 0 else "prefix_actions"] += 1
            self.comparisons["prefix_windows"] += current.shape[0]
            self.comparisons["prefix_bytes"] += len(current.pixels)
        start = history[n]
        original = any(label.startswith("historical.") for label in job["labels"])
        answers, addresses = [], []
        reason = "horizon"
        for t, cmd in enumerate(job["commands"], 1):
            require(cmd[0] in current.header["available_actions"] and 1 <= cmd[0] <= 6, "unauthorized menu")
            current, pos = self.read(branch, "path", t, cmd)
            answers.append(current)
            addresses.append(pos)
            self.counts["path_actions"] += 1
            self.comparisons["path_windows"] += current.shape[0]
            self.comparisons["path_bytes"] += len(current.pixels)
            previous = self.shared.setdefault((job["prefix"], canonical(job["commands"][:t])), pos)
            self.comparisons["divergent_returns"] += previous != pos
            if original:
                require(n+t < len(history) and history[n+t] == current, "different historical control")
                self.comparisons["historical_path_receipts"] += 1
            a, b = current.header, start.header
            if a["levels_completed"] != b["levels_completed"]:
                reason = "level"
            elif a["state"] != "NOT_FINISHED":
                reason = "terminal"
            elif a["full_reset"]:
                reason = "reset"
            elif a["available_actions"] != b["available_actions"]:
                reason = "menu"
            if reason != "horizon":
                break
        self.counts["stop_"+reason] += 1
        self.next("close", dict(job=branch, stop=reason, issued=len(answers),
                                before=start.header["levels_completed"], after=current.header["levels_completed"]))
        return dict(start=start, replies=answers, samples=addresses, stop=reason)

    def finish(self, claim):
        self.next("end", dict(counts=dict(self.counts), unique_samples=len(self.samples)))
        require(self.clock <= claim["completed_ns"] and next(self.stream, None) is None and
                self.counts == Counter(claim["counts"]) and len(self.samples) == claim["unique_samples"],
                "incorrect physical costs or trailing receipts")
        return dict(self.comparisons, unique_branch_prefixes=len(self.shared))
