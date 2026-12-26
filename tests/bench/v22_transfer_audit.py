"""Read-only transfer reconstruction on public images. Does not import GAP or the learner."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json

import numpy as np


def require(condition, message):
    if not condition:
        raise ValueError("transfer: " + message)


def digest(sequence):
    data = json.dumps(sequence, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return sha256(data.encode()).hexdigest()


def family(game):
    return sha256(game.split("-")[0].encode()).hexdigest()


def continuous(before, after, command):
    return bool(before and command[0] in range(1, 7) and before.get("game_id") == after.get("game_id")
                and before.get("guid") == after.get("guid") and after.get("full_reset") is not True
                and before["state"] == after["state"] == "NOT_FINISHED"
                and before["levels_completed"] == after["levels_completed"]
                and all(np.shape(f) == np.shape(before["frame"][-1]) for f in after["frame"]))


@dataclass(frozen=True)
class Role:
    before: str
    event: str
    command: tuple
    u: int
    v: int
    delta: tuple
    members: tuple

    @property
    def signature(self):
        i, j = self.members[0]
        return self.u, self.v, tuple((x-i, y-j) for x, y in self.members)

    @property
    def turns(self):
        dx, dy = self.delta
        return ((dx, dy), (-dy, dx), (-dx, -dy), (dy, -dx))


def roles(original, final, before, event, command):
    # Project actual pixel arrows in column order. No component, object id,
    # action ordering or supplier prediction is available to the auditor.
    counts = np.bincount(final.ravel(), minlength=256)
    groups = defaultdict(list)
    for x, y in zip(*np.nonzero((original != final).T), strict=True):
        groups[int(original[y, x]), int(final[y, x])].append((int(x), int(y)))
    for (u, v), prior in groups.items():
        current = groups.get((v, u))
        if not current or counts[u] >= counts[v] or len(prior) != len(current):
            continue
        shifts = {(a-x, b-y) for (x, y), (a, b) in zip(prior, current, strict=True)}
        if len(shifts) == 1:
            yield Role(before, event, command, u, v, shifts.pop(), tuple(current))


@dataclass(frozen=True)
class Query:
    role: Role
    peer: Role
    key: tuple
    code: int

    def writes(self, power):
        require(power in range(1, 5) and self.key[-1] & (1 << (power-1)), "impossible transferred landing")
        dx, dy = self.role.turns[power-1]
        u, v = self.role.u, self.role.v
        return sorted([(x, y, u, v) for x, y in self.role.members]
                      + [(x+dx, y+dy, v, u) for x, y in self.role.members])

    def actual(self, frame):
        hits = [p for p in range(1, 5) if self.key[-1] & (1 << (p-1))
                and all(frame[y, x] == v for x, y, _, v in self.writes(p))]
        return hits[0] if len(hits) == 1 else 6 if hits else 5


class Evidence:
    def __init__(self):
        self.atoms = []
        self.reset()

    def reset(self):
        self.recent = []
        self.known = {}
        self.previous = None

    def questions(self, frame, command):
        """The current target action needs a locally observed movement witness."""
        height, width = frame.shape
        for r in self.recent:
            peer = self.known.get((command, r.signature))
            if peer is None:
                continue
            t = r.turns.index(peer.delta) if peer.delta in r.turns else -1
            require(all(frame[y, x] == r.u for x, y in r.members), "stale member")
            mask = sum(1 << i for i, (dx, dy) in enumerate(r.turns)
                       if all(0 <= x+dx < width and 0 <= y+dy < height and frame[y+dy, x+dx] == r.v
                              for x, y in r.members))
            yield Query(r, peer, (int(command[0] == 6), int(command == r.command), t, mask),
                        7 if t < 0 else 8 if not mask else 2)

    def observe(self, prior, current, before, event, command):
        if self.previous != before:
            self.reset()
        for q in self.questions(prior, command):
            if q.code != 2:
                continue
            r, peer = q.role, q.peer
            self.atoms.append(dict(start=r.before, before=before, event=event, command=command, origin=peer.before,
                                   witness=peer.event, u=r.u, v=r.v, members=r.members, row=(*q.key, q.actual(current))))
        self.recent = list(roles(prior, current, before, event, command))
        self.previous = event
        for r in self.recent:
            self.known[command, r.signature] = r


def evidence(game, stream):
    h = Evidence()
    prior = before = None
    events = set()
    counts = Counter()
    for r in stream:
        event, data, cmd = r["event"], r["response"], tuple(r["action"])
        require(event and event not in events and data.get("game_id", game) == game, "foreign source event")
        events.add(event)
        echo = data["action_input"]
        require(cmd == (echo["id"], echo["data"].get("x", -1), echo["data"].get("y", -1))
                and (cmd == (0, -1, -1) or prior and cmd[0] in prior["available_actions"]), "unissued action")
        if cmd[0] == 6:
            require(np.shape(prior["frame"][-1]) == (64, 64)
                    and all(0 <= z < 64 for z in cmd[1:]), "invalid screen basis")
        counts["actions" if cmd[0] else "resets"] += 1
        if continuous(prior, data, cmd):
            counts["continuous"] += 1
            h.observe(np.asarray(prior["frame"][-1]), np.asarray(data["frame"][-1]), before, event, cmd)
        else:
            h.reset()
        before, prior = event, data
    require(events and counts["resets"] >= 1, "empty source")
    return h.atoms, counts


def factor(rows):
    by_key = defaultdict(set)
    for row in rows:
        by_key[tuple(row[:4])].add(row[4])
    return [list(k) + [next(iter(answers)) if len(answers) == 1 else 0] for k, answers in sorted(by_key.items())]


def packet(target, games, records, arm):
    """No target family, including a different revision, enters the fit."""
    require(arm in ("cold", "sealed"), "unknown experiment arm")
    sources, rows = [], []
    if arm == "sealed":
        for game in games:
            if family(game) == family(target):
                continue
            atoms = records[game]
            values = [[a[k] for k in ("start", "before", "event", "command", "origin", "witness", "u", "v",
                                      "members", "row")] for a in atoms]
            sources.append(dict(family=family(game), size=len(values), evidence=digest(values)))
            rows.extend(a["row"] for a in atoms)
        require(sources and len({x["family"] for x in sources}) == len(sources), "missing or shared family")
    return dict(version=1, target=family(target), arm=arm, table=factor(rows), sources=sources), rows


def check_plan(plan, target, games, records):
    prior, rows = packet(target, games, records, "sealed")
    require(set(plan) == {"packet", "conflicts"} and digest(plan["packet"]) == digest(prior), "altered source plan")
    index = {tuple(r[:4]): r[4] for r in prior["table"]}
    conflicts = plan["conflicts"]
    require(len(conflicts) == len(rows), "lost obstruction")
    for i, (peer, r) in enumerate(zip(conflicts, rows, strict=True)):
        require(type(peer) is int and 0 <= peer <= len(rows), "out-of-domain witness")
        if index[tuple(r[:4])]:
            require(peer == 0, "invented conflict")
        else:
            require(peer and peer != i+1 and rows[peer-1][:4] == r[:4] and rows[peer-1][4] != r[4],
                    "unrelated counterexample")
    return dict(sources=len(prior["sources"]), observations=len(rows), classes=len(index),
                predictions=sum(1 <= x <= 4 for x in index.values()), disputed_rows=sum(bool(x) for x in conflicts))


def verify_study(study, games, targets, read):
    require(set(study) == {"games", "records", "plans"} and study["games"] == games
            and set(study["records"]) == set(games) and set(study["plans"]) == set(targets),
            "changed source census")
    totals = Counter()
    for game in games:
        atoms, counts = evidence(game, read(game))
        require(digest(atoms) == digest(study["records"][game]), "source rows differ from " + game)
        totals.update(counts)
        totals["observations"] += len(atoms)
    return dict(source=totals, by_target={game: check_plan(study["plans"][game], game, games, study["records"])
                                          for game in targets})


def verify_frozen(directory, seal, games, targets, read=None):
    """Recover both target packets, before opening a game and again at close."""
    def raw(path):
        require(path.is_file() and not path.is_symlink(), "unbound evidence path")
        return path.read_bytes()

    def checked(path, checksum):
        data = raw(path)
        require(sha256(data).hexdigest() == checksum, "changed sealed file " + path.name)
        return json.loads(data)

    require(digest(json.loads(raw(directory/"seal.json"))) == digest(seal)
            and set(seal) == {"registration", "packets", "sealed_ns", "study", "review"}, "changed source seal")
    registration = checked(directory/"registration.json", seal["registration"])
    require(registration["games"] == games and registration["targets"] == targets
            and registration["started_ns"] < seal["sealed_ns"] and set(seal["packets"]) == set(targets),
            "changed source order or freeze time")
    study = checked(directory/"study.json", seal["study"])
    review = checked(directory/"review.json", seal["review"])
    if read is not None:
        rebuilt = verify_study(study, games, targets, read)
        require(digest(review) == digest(rebuilt), "retrospectively changed source counts")
    for game in targets:
        keys = seal["packets"][game]
        require(set(keys) == {"cold", "sealed"}, "missing target arm")
        for arm in ("cold", "sealed"):
            actual = checked(directory/(game+"-"+arm+".json"), keys[arm])
            expected = (study["plans"][game]["packet"] if arm == "sealed"
                        else packet(game, games, study["records"], arm)[0])
            require(digest(actual) == digest(expected), "target packet differs from verified source")
    return review
