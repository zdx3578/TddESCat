"""Public-only observations and signed control proposals for the historical joint panel."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import base64
import gzip
import json

from tests.bench.v21_cap_stream import command_from_dispatch, observation, require

# live/identity.json, live/summary.json, paired/summary.json and both sets of 25 captures.
JOINT_SHA256 = "fb3220bb7337beda8e4fb78add678c3bff9663d5b66abb5e603a8e273ade2377"
RESET = (0, -1, -1)
HEADER = ("state", "levels_completed", "win_levels", "full_reset", "available_actions", "action_input")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for data in iter(lambda: stream.read(1 << 20), b""):
            h.update(data)
    return h.hexdigest()


def save(path, value):
    with path.open("xb") as out:
        out.write(canonical(value) + b"\n")


def documents(path):
    with gzip.open(path, "rb") as stream:
        for line in stream:
            require(line.endswith(b"\n"), "truncated record")
            yield json.loads(line)


def identity(root):
    raw = json.loads((root / "live/identity.json").read_bytes())
    games = raw["games"]
    require(len(games) == len(set(games)) == 25 and raw["ordinary_actions"] == 300, "incomplete suite")
    require(all(Path(game).name == game for game in games), "invalid game name")
    paths = ["live/identity.json", "live/summary.json", "paired/summary.json"]
    for directory in ("live", "paired"):
        names = sorted(game + ".jsonl.gz" for game in games)
        require(sorted(p.name for p in (root / directory).glob("*.jsonl.gz")) == names, "missing game")
        paths.extend(directory + "/" + name for name in names)
    hashes = {p: digest(root / p) for p in paths}
    require(sha256(canonical(hashes)).hexdigest() == JOINT_SHA256, "not the archived joint opportunities")
    return raw


@dataclass(frozen=True)
class Receipt:
    header: dict
    height: int
    width: int
    pixels: bytes

    @property
    def state(self):
        return (self.header["state"], self.header["levels_completed"], self.height, self.width)

    @property
    def image(self):
        return self.pixels[-self.height * self.width:]

    @property
    def menu(self):
        return self.header["available_actions"]

    def fingerprint(self):
        meta = (self.header, self.height, self.width, len(self.pixels))
        return sha256(canonical(meta) + b"\n" + self.pixels).digest()

    def pack(self):
        return dict(header=self.header, height=self.height, width=self.width,
                    pixels=base64.b64encode(self.pixels).decode())

    @classmethod
    def unpack(cls, packet):
        w, h = packet["width"], packet["height"]
        pixels = base64.b64decode(packet["pixels"], validate=True)
        require(type(w) is int and type(h) is int and min(h, w) > 0 and pixels and not len(pixels) % (w * h),
                "corrupt public windows")
        return cls(packet["header"], h, w, pixels)

    @classmethod
    def archived(cls, record, command, prior):
        current, _, _, raw = observation(record, command, prior.state if prior else None)
        return cls({k: record[k] for k in HEADER}, *current[2:], bytes.fromhex(raw))


def validate_reply(reply, command):
    h = reply.header
    require(set(h) == set(HEADER) and h["state"] in ("NOT_FINISHED", "GAME_OVER", "WIN"), "invalid reply")
    require(type(h["full_reset"]) is bool and all(type(h[k]) is int and h[k] >= 0
                                                for k in ("levels_completed", "win_levels")), "invalid progress")
    require(isinstance(reply.menu, list) and all(type(a) is int and 1 <= a <= 7 for a in reply.menu)
            and len(reply.menu) == len(set(reply.menu)) and (reply.menu or h["state"] != "NOT_FINISHED"),
            "invalid menu")
    a, x, y = command
    echo = dict(id=a, data=dict(x=x, y=y) if a == 6 else {})
    require(canonical(h["action_input"]) == canonical(echo), "wrong command echo")


def eligible(before, command, after):
    return (1 <= command[0] <= 6 and not after.header["full_reset"]
            and after.header["state"] == "NOT_FINISHED" and before.state == after.state)


def endpoint(before, after):
    return frozenset((i % before.width, i // before.width, a, b)
                     for i, (a, b) in enumerate(zip(before.image, after.image, strict=True)) if a != b)


def legal(command, prior):
    value = tuple(command_from_dispatch(dict(action=command), prior.menu))
    require(value[0] != 6 or (value[1] < prior.width and value[2] < prior.height), "click off frame")
    return value


def target_hits(target, reply):
    image = reply.image
    return frozenset(i for i, (x, y, _, b) in enumerate(target) if image[y * reply.width + x] == b)


def checked_edits(raw, prior, *, holds=False):
    seen = set()
    result = []
    image = prior.image
    for item in raw:
        require(all(type(v) is int for v in item), "non-integer edit")
        phase, x, y, a, b = item
        require(phase == 0 and 0 <= x < prior.width and 0 <= y < prior.height and 0 <= b <= 255 and
                image[y * prior.width + x] == a and (a == b) == holds and (x, y) not in seen,
                "conflicting or unbound edit")
        seen.add((x, y))
        result.append((x, y, a, b))
    return tuple(result)


@dataclass(frozen=True)
class Forecast:
    status: str
    edits: frozenset
    held: frozenset

    def resolved(self, target):
        """Explicit predicted values only, including witnessed holds. Silence stays unknown."""
        values = {(x, y): b for x, y, _, b in self.edits | self.held}
        return tuple(values.get((x, y), a if self.status == "hold" else None) for x, y, a, _ in target)

    def answer(self, target):
        return tuple(None if v is None else v == e[3] for v, e in zip(self.resolved(target), target, strict=True))

    @classmethod
    def parse(cls, row, prior, sources):
        require(isinstance(row["reads"], list) and all(type(s) in (int, str) and str(s) in sources
                                                       for s in row["reads"]), "future or crossed read")
        text = row["generated"]
        if text in ("hold", "unknown"):
            status, edits = text, ()
        else:
            fields = [[0, *map(int, word.split(","))] for word in text.split()]
            require(fields, "blank forecast")
            status, edits = "write", checked_edits(fields, prior)
        held = checked_edits(row["held"], prior, holds=True)
        require(not {e[:2] for e in held}.intersection(e[:2] for e in edits), "signed write and hold")
        return cls(status, frozenset(edits), frozenset(held))
