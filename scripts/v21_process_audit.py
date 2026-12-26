"""Independent bounded prior readings, signatures and process test settlement."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json

from scripts.v14_public_prefix import continuous_history
from scripts.v21_action_category import minimal, require
from scripts.v21_hold_audit import HoldAudit
from scripts.v21_projection import ProjectionAudit
from scripts.v21_transport_audit import TransportAudit, check_settlement


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def pixels(frame):
    return b"".join(map(bytes, frame))


def changes(prior, after, width):
    return sorted([i % width, i // width, a, b] for i, (a, b) in
                  enumerate(zip(prior, after, strict=True)) if a != b)


def path(before, frames, width):
    return [changes(x, y, width) for x, y in zip((before, *frames[:-1]), frames, strict=True)]


def read_counts(prior, frames):
    import numpy as np

    # Count consecutive edits independently of the window list in the commitment.
    a = np.frombuffer(prior, dtype=np.uint8)
    f = np.frombuffer(b"".join(frames), dtype=np.uint8).reshape(len(frames), len(a))
    return int(np.count_nonzero(a != f[-1])), int(np.count_nonzero(a != f[0]) + np.count_nonzero(f[:-1] != f[1:]))


@dataclass(frozen=True)
class Case:
    event: str
    segment: object
    register: tuple
    frames: tuple


def separator(rows, labels, proof):
    cuts = []
    available = Counter()
    if proof:
        for cover in proof["covers"]:
            available[encode(cover["rows"]), cover["mask"]] += cover["uses"]
    for bit in range((max(labels) - 1).bit_length()):
        polarities = defaultdict(int)
        for row, label in zip(rows, labels, strict=True):
            polarities[row.register] |= 1 if ((label - 1) >> bit) & 1 else 2
        problem = sorted((*x, y) for x, y in polarities.items())
        cut = minimal(problem)[0]
        if proof is not None:
            key = encode(problem), cut
            require(available[key] > 0, "Missing native process quotient")
            available[key] -= 1
        cuts.append(cut)
    return cuts


def query(history, register, segment, before, width, net, proof=None):
    if not history:
        return None, None
    labels = {}
    classes = [labels.setdefault(r.frames, len(labels)+1) for r in history]
    cuts = separator(history, classes, proof)
    mask = 0
    for cut in cuts:
        mask |= cut

    def project(data):
        return [x if mask & (1 << i) else 0 for i, x in enumerate(data)] if mask else None

    current = project(register)
    rows = [r for r in history if project(r.register) == current]
    if proof is not None and len(rows) > 1:
        first = labels[rows[0].frames]
        pairs = Counter((first, labels[r.frames]) for r in rows[1:])
        basis = sorted(pairs)
        selected = [i for i, (a, b) in enumerate(basis, 1) if a == b]
        require(any(encode(e["basis"]) == encode(basis) and e["selected"] == selected
                    and all(w >= pairs[p] for w, p in zip(e["weights"], basis, strict=True))
                    for e in proof["equalizers"]), "Missing native process equalizer")
    segments = {r.segment for r in rows}
    distinct = {r.frames for r in rows}
    mode = ("unseen" if not distinct else "ambiguous" if len(distinct) > 1
            else "repeated" if len(segments) > 1 else "candidate")
    expected, order = None, None
    if len(distinct) == 1:
        windows = path(before, rows[0].frames, width)
        expected = sha256(encode(windows)).hexdigest()
        if mode == "repeated" and changes(before, rows[0].frames[-1], width) == net:
            order = dict(version=1, status="process", count=len(windows), windows=windows,
                         sources=[r.event for r in rows], unknown="none", counterexamples=[])
    return dict(version=1, sources=[r.event for r in history], labels=classes, cuts=cuts,
                mask=mask, current=current, support=[r.event for r in rows], mode=mode,
                separate=bool(rows and segment not in segments), expected=expected, applied=order is not None), order


def check_coverage(ticket, table, slot, register, segment):
    if ticket.get("version", 0) < 51:
        return
    require("coverage" in ticket, "missing coverage tie")
    proof = ticket["coverage"]
    if proof is None:
        return
    route = ticket["route"]
    commands = list(map(tuple, route["commands"]))
    require(len(commands) > 1 and len(commands) == len(set(commands)) == len(route["scores"])
            and all(c[0] in range(1, 7) and c[0] in slot[4] for c in commands)
            and all(s[0] == 0 for s in route["scores"])
            and route["baseline"] == route["proposal"] == list(commands[0])
            and not route["changed"] and not route["target"] and not ticket["adopted"],
            "coverage displaced a control priority")
    rows = [table.get((*slot[:-1], c), ()) for c in commands]
    issued, _ = query(rows[0], register, segment, slot[3], slot[2], [], ticket.get("category"))
    require(issued and issued["mode"] == "repeated" and not issued["mask"] and issued["separate"]
            and register[3] == -1, "unconfirmed prior question")
    del issued["expected"], issued["applied"]
    sources = sorted(r.event for group in rows for r in group)
    first = next((i for i, group in enumerate(rows) if not group), None)
    require(first is not None and set(sources) <= set(ticket["reads"])
            and type(proof.get("base")) is bool, "no untried tied alternative")
    expected = dict(version=1, index=first+1, query=issued, sources=sources,
                    alternative=list(commands[first]), issued=slot[-1] == commands[first], base=proof["base"])
    require(encode(proof) == encode(expected), "coverage changed before arbitration")


class ProcessAudit:
    def __init__(self):
        self.table = defaultdict(list)
        self.transport = TransportAudit()
        self.projections = ProjectionAudit()
        self.holds = HoldAudit()
        self.views = {}
        self.reset()

    def reset(self):
        self.holds.restart()
        self.segment = self.last = None
        self.transport.previous = None
        self.register = (-1, -1, -1, -1, -1, -1, 0)

    def prepare(self, event, prior, ticket):
        frame = prior["frame"][-1]
        width, before = len(frame[0]), pixels(frame)
        action = event["action"]
        command = (action["id"], action.get("x", -1), action.get("y", -1))
        slot = (prior["game_id"], prior["levels_completed"], width, before,
                tuple(sorted(set(prior["available_actions"]))), command)
        if self.last != event["before_ref"]:
            self.reset()
        segment = self.segment or object()
        rows = self.table.get(slot, ())
        issued = None
        if ticket is not None:
            require(tuple(ticket["forecast"]["command"]) == command, "Wrong process command")
            check_coverage(ticket, self.table, slot, self.register, segment)
            net = sorted(list(edit[1:]) for edit in ticket["forecast"]["edits"] if edit[0] == 0)
            issued, order = query(rows, self.register, segment, before, width, net, ticket.get("category"))
            require("information" in ticket and encode(ticket["information"]) == encode(issued),
                    "Incorrect history cut, support or public process")
            require(not issued or set(issued["sources"]) <= set(ticket["reads"]), "Unsigned process source")
            produced = ticket["generation"]["ordered"]
            if order is not None:
                require(encode(order) == encode(produced), "Wrong application of repeated process")
            else:
                require(produced["status"] != "process", "Unverified process used in forecast")

        return slot, before, width, command, segment, issued

    def observe(self, plan, ident, aligned, frames):
        slot, before, width, command, segment, issued = plan
        if not aligned:
            self.reset()
            return None, None
        self.table[slot].append(Case(ident, segment, self.register, frames))
        changed, edits = read_counts(before, frames)
        self.register = (changed, *self.register[:2], command[0], len(frames), edits, self.register[-1] ^ 1)
        self.segment, self.last = segment, ident
        result = gain = None
        if issued and issued["expected"] is not None:
            actual = sha256(encode(path(before, frames, width))).hexdigest()
            matched = issued["expected"] == actual
            outcome = ("refuted" if not matched else "repeated" if issued["mode"] == "candidate"
                       and issued["separate"] else "unchanged")
            result = dict(matched=matched, actual=actual, outcome=outcome)
            if outcome != "unchanged":
                gain = ("ordered_process_test", (command, issued["expected"]),
                        (issued["mask"], issued["current"], issued["support"]), issued["mode"], outcome,
                        (issued["sources"], issued["labels"], issued["cuts"], issued["separate"], actual))
        return result, gain

    def verify(self, event, prior, response, ticket, settled, *, arbitration=None):
        plan = self.prepare(event, prior, ticket)
        if ticket is not None and ticket.get("version", 0) >= 54:
            self.projections.verify(arbitration, ticket, event, prior, plan[0], plan[4])
        slot, before, width, command, _, _ = plan
        start = event["before_ref"]
        self.transport.prepare(ticket, slot[0], start, before, width, slot[4], command)
        self.holds.prepare(ticket, before, width, slot[4], command)
        registered = ticket is not None and ticket.get("version", 0) >= 49
        if registered:
            from scripts.v21_viewport_audit import audit_prefix
            audit_prefix(ticket, self.views, slot, before, width, command)
        aligned = continuous_history(event, prior, response)
        frames = tuple(map(pixels, response["frame"])) if aligned else ()
        check_settlement(ticket, settled, aligned, width, frames[-1] if aligned else None)
        if registered:
            from scripts.v21_viewport_audit import verify_settlement
            verify_settlement(ticket, settled, aligned, width, frames[-1] if aligned else None,
                              prior=before, frames=frames)
            if aligned:
                self.views[event["event_id"]] = (slot, frames)
        self.holds.observe(event["event_id"], before, width, slot[4], command, frames)
        final = response["frame"][-1]
        if (prior["levels_completed"] != response["levels_completed"] or
                width != len(final[0]) or len(before) != len(final)*width):
            self.views.clear()
            self.holds.restart(clear=True)
        self.transport.observe(command, start, event["event_id"], before, aligned)
        if aligned:
            self.projections.observe(slot, prior, response, plan[4], frames, event["event_id"])
        result, gain = self.observe(plan, event["event_id"], aligned, frames)
        if not aligned:
            require(not settled or "information" not in settled, "Process learned across boundary")
        elif ticket is not None:
            require(settled and "information" in settled and encode(settled["information"]) == encode(result),
                    "Incorrect public process settlement")
        return gain
