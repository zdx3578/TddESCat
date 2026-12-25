"""Public input protocol shared by unopened SDK trials and historical rehearsal."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import gzip
import json
import random

from tests.bench.v21_cap_stream import command_from_dispatch, observation, require

ARMS = ("route", "marker", "masked", "injected", "main")
BATCHES = ("first", "second", "third", "joint")
RESET = (0, -1, -1)
HISTORY = Path("docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence")
JOINT = Path("docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/joint/live")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(path):
    check = sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            check.update(block)
    return check.hexdigest()


def combine(*blocks):
    result = sha256()
    for block in blocks:
        result.update(len(block).to_bytes(8, "big"))
        result.update(block)
    return result.digest()


def save(path, data):
    with path.open("xb") as stream:
        stream.write(canonical(data) + b"\n")


def development(root, batch):
    require(batch in BATCHES, "unregistered development batch")
    return root / (JOINT if batch == "joint" else HISTORY / batch)


@dataclass(frozen=True)
class Issue:
    step: int
    command: tuple
    record: dict

    def wire(self):
        return " ".join(map(str, ("issue", self.step, *self.command)))


@dataclass(frozen=True)
class Reply:
    step: int
    current: tuple
    menu: tuple
    aligned: bool
    pixels: bytes

    @property
    def image(self):
        return self.pixels[-self.height * self.width:]

    @property
    def height(self):
        return self.current[2]

    @property
    def width(self):
        return self.current[3]

    def wire(self):
        return " ".join(map(str, ("receipt", self.step, int(self.aligned), self.height, self.width,
                                  self.current[1], self.pixels.hex(), *self.menu)))


def validate_command(command, prior):
    actual = tuple(command_from_dispatch({"action": list(command)}, prior.menu))
    if actual[0] == 6:
        require(actual[1] < prior.width and actual[2] < prior.height, "click beyond current frame")
    return actual


def validate_reply(value, issue, prior):
    previous = prior.current if prior else None
    status, menu, aligned, raw = observation(value, issue.command, previous)
    return Reply(issue.step, status, tuple(menu), bool(aligned), bytes.fromhex(raw))


def events(path):
    """Yield the command before reading its reply. Auxiliary predictions are ignored."""
    step = 0
    expected = "reset"
    previous = None
    allow_window = False
    with gzip.open(path, "rb") as stream:
        for line in stream:
            item = json.loads(line)
            kind, number, value = item["kind"], item["number"], item["value"]
            require(type(number) is int and type(value) is dict, "invalid event")
            if kind == "window":
                require(allow_window and number == step, "misplaced window")
                allow_window = False
                continue
            allow_window = False
            require(kind == expected and number == step + int(kind == "dispatch"), "crossed event")
            if kind in ("reset", "dispatch"):
                if kind == "reset":
                    require(value["initial"] is (previous is None), "reset origin changed")
                    command = RESET
                else:
                    command = validate_command(value["action"], previous)
                step = number
                issue = Issue(step, command, value)
                expected = "receipt"
                yield issue
            elif kind == "receipt":
                previous = validate_reply(value, issue, previous)
                expected = "settlement"
                yield previous
            else:
                require(kind == "settlement", "unexpected record")
                expected = {"NOT_FINISHED": "dispatch", "GAME_OVER": "reset", "WIN": "end"}[previous.current[0]]
                allow_window = issue.command != RESET
    require(previous is not None and expected not in ("receipt", "settlement"), "incomplete capture")


def component_point(prior, rng):
    """Choose a visible equal-colour component uniformly, then one of its members."""
    w = prior.width
    data = prior.image
    seen = bytearray(len(data))
    count = 0
    for start, colour in enumerate(data):
        if seen[start]:
            continue
        seen[start] = 1
        region = [start]
        for k in region:
            for i in (k - 1, k + 1, k - w, k + w):
                if not 0 <= i < len(data) or seen[i] or data[i] != colour:
                    continue
                if abs(i % w - k % w) + abs(i // w - k // w) == 1:
                    seen[i] = 1
                    region.append(i)
        count += 1
        if rng.randrange(count) == 0:
            point = rng.choice(region)
    return point % w, point // w


class Sampler:
    """The fresh policy reads no arm output, archive, game identifier or future frame."""

    def __init__(self, seed, slot, lengths):
        self.rng = random.Random(combine(bytes.fromhex(seed), canonical(slot)))
        self.lengths = lengths
        self.menu = ()
        self.remaining = 0
        self.order = []

    def choose(self, prior):
        menu = tuple(sorted(a for a in prior.menu if a != 7)) or tuple(prior.menu)
        require(prior.current[0] == "NOT_FINISHED" and menu, "no legal public action")
        if self.menu != menu:
            self.menu = menu
            self.remaining = 0
            self.order = []
        if not self.remaining:
            if not self.order:
                self.order = list(menu)
                self.rng.shuffle(self.order)
            self.action = self.order.pop()
            self.remaining = self.rng.choice(self.lengths) if self.action < 6 else 1
        self.remaining -= 1
        x = y = -1
        if self.action == 6:
            if self.rng.randrange(2):
                x, y = component_point(prior, self.rng)
            else:
                x, y = self.rng.randrange(prior.width), self.rng.randrange(prior.height)
        return validate_command((self.action, x, y), prior)


def parse_prediction(entry, prior):
    if entry in ("hold", "unknown"):
        return entry, frozenset()
    edits = [tuple(map(int, field.split(","))) for field in entry.split()]
    require(edits and len({e[:2] for e in edits}) == len(edits), "empty or duplicate write")
    image = prior.image
    for x, y, a, b in edits:
        require(0 <= x < prior.width and 0 <= y < prior.height and image[y * prior.width + x] == a and
                0 <= b <= 255 and a != b, "invalid endpoint")
    return "write", frozenset(edits)


def check_group(row, prior):
    points = set()
    image = prior.image
    for key in ("edits", "held"):
        for edit in row[key]:
            require(all(type(v) is int for v in edit), "invalid member types")
            phase, x, y, a, b = edit
            require(phase == 0 and 0 <= x < prior.width and 0 <= y < prior.height and
                    image[y * prior.width + x] == a and 0 <= b <= 255, "invalid member input")
            require((a == b) == (key == "held") and (x, y) not in points, "invalid hold or duplicate")
            points.add((x, y))


def check_members(entry, arm, name, issue, prior, sources, dev):
    require(entry["name"] == name and entry["step"] == issue.step and
            entry["command"] == list(issue.command), "wrong member identity")
    require(entry["input"] == sha256(prior.image).hexdigest(), "stale input")
    require(set(entry["reads"]) <= sources, "future or expired prediction evidence")
    chosen = {}
    for row in entry["bindings"]:
        check_group(row, prior)
        reads = set(row["reads"])
        require(reads <= sources and "0" not in reads, "future or expired member evidence")
        marker = row["kind"] == "marker"
        require(not marker or arm not in ("route", "masked"), "masked rule executed")
        allow = dev if arm == "injected" and marker else set()
        require(set(row["support"]) | set(row["counterexamples"]) <= reads | allow, "unsigned source")
        if row["status"] == "issued":
            if marker and arm == "injected":
                require(set(row["support"]) & allow, "unjustified injection")
            if row["kind"] in ("marker", "foreground"):
                require(row["support"], "member proposal without evidence")
            for _, x, y, _, b in row["edits"] + row["held"]:
                require(chosen.setdefault((x, y), b) == b, "incompatible issued groups")
    for key in ("removed", "proposed"):
        check_group(dict(edits=entry[key], held=[]), prior)


def visible_truth(prior, reply):
    require(reply.aligned and prior.current == reply.current, "unaligned truth")
    return frozenset((i % prior.width, i // prior.width, a, b)
                     for i, (a, b) in enumerate(zip(prior.image, reply.image, strict=True)) if a != b)


class Lineage:
    """Hash only prior public inputs. Do not leak the reply to the pre-step key."""

    def __init__(self):
        self.chain = b""
        self.root = None

    def identify(self, prior, issue):
        if issue.command == RESET:
            self.chain = b""
            self.root = None
            return None
        # Include neither game name, progress nor timestamp in a new-input claim.
        shape = canonical((prior.height, prior.width, issue.command))
        pair = combine(shape, prior.image)
        self.root = self.root or pair
        self.chain = combine(self.chain, pair, canonical(sorted(prior.menu)), prior.pixels)
        return self.root, self.chain, pair

    def boundary(self, prior, reply):
        if prior is None or prior.current[1] != reply.current[1]:
            self.chain = b""
            self.root = None
