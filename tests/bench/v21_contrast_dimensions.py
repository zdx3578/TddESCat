"""Re-read learned preconditions from public pixels and settled predecessors."""
from math import gcd

from scripts.v14_public_prefix import continuous_history
from scripts.v14_public_validation import semantic_digest


def contrast_program(atom):
    definition = atom["definition"]
    code = definition["program"]
    if set(code) != {"op", "shift", "width", "member", "minimum", "positive"}:
        raise ValueError("Incomplete contrast program")
    op = code["op"]
    temporal = op == "command_count"
    width, member, minimum = code["width"], code["member"], code["minimum"]
    dx, dy = code["shift"]
    if (not isinstance(code["shift"], list)
            or not all(type(x) is int for x in (dx, dy, member, width, minimum))
            or type(code["positive"]) is not bool or min(width, minimum) < 1):
        raise ValueError("Noncanonical contrast parameter")
    placement = op in ("landing_offsets", "corridor_offsets")
    if temporal:
        valid = dx == dy == 0 and 1 <= member <= 6 and minimum <= width
    elif placement:
        valid = abs(dx) + abs(dy) == 1 and 0 <= member <= 15 and (op == "landing_offsets" or width > 1)
    else:
        valid = (0 <= member <= 15 and (dx or dy)
                 and ((op == "entry_count" and width == 1)
                      or (op == "first_contact" and minimum == 1 and gcd(dx, dy) == 1)))
    expected = dict(name="contrast_" + semantic_digest(code), role="history" if temporal else "support",
                    unit="command" if temporal else "placement" if placement else "pixel",
                    version=1, comparison="implies",
                    program=code, clock="command", frame="episode" if temporal else "subject",
                    phase="before", uses=["experiment", "plan", "predict", "verify"])
    if not valid or type(definition["version"]) is not int or definition != expected:
        raise ValueError("Invalid contrast definition, purpose or phase")
    return code


def read_contrast(atom, frame, support, history):
    code = contrast_program(atom)
    member, width = code["member"], code["width"]
    if code["op"] == "command_count":
        suffix = history[-width:]
        if len(suffix) != width or any(type(a) is not int or not 1 <= a <= 6 for a in suffix):
            return None
        reading = suffix.count(member)
    else:
        if not support:
            return None
        cells = {(x, y) for x, y, c in support
                 if 0 <= y < len(frame) and 0 <= x < len(frame[y]) and frame[y][x] == c}
        if len(cells) != len(support):
            raise ValueError("Unbound or repeated public support")
        dx, dy = code["shift"]
        if code["op"] in ("landing_offsets", "corridor_offsets"):
            transverse = [p[1 if dx else 0] for p in cells]
            radius = max(transverse) - min(transverse)
            if not radius or width > max(len(frame), len(frame[0])):
                return None
            offsets = set(range(-radius, radius + 1))
            allowed = offsets.copy()
            steps = [width] if code["op"] == "landing_offsets" else range(1, width + 1)
            for step in steps:
                for t in offsets:
                    target = {(x + dx * step + (0 if dx else t), y + dy * step + (t if dx else 0))
                              for x, y in cells} - cells
                    if any(not (0 <= y < len(frame) and 0 <= x < len(frame[y])
                               and 0 <= frame[y][x] <= 15) for x, y in target):
                        return None
                    if any(frame[y][x] == member for x, y in target):
                        allowed.discard(t)
            return (len(allowed) >= code["minimum"]) == code["positive"]
        for step in range(1, width + 1):
            entered = {(x + dx * step, y + dy * step) for x, y in cells} - cells
            if any(not (0 <= y < len(frame) and 0 <= x < len(frame[y])) for x, y in entered):
                return None
            reading = sum(frame[y][x] == member for x, y in entered)
            if reading:
                break
    return (reading >= code["minimum"]) == code["positive"]


def episode_commands(events, raw, before, width):
    """A short, disconnected or isolated suffix is unreadable, including for a negative guard."""
    cursor = before
    history = []
    seen = set()
    while len(history) < width:
        if cursor not in events or cursor in seen:
            return None
        seen.add(cursor)
        row = events[cursor]
        command = row.get("action", {}).get("id")
        prev = row.get("before_ref")
        if (type(command) is not int or not 1 <= command <= 6 or prev not in events or prev in seen
                or row.get("completion") != "confirmed" or events[prev].get("completion") != "confirmed"
                or row.get("event_id") != cursor or events[prev].get("event_id") != prev):
            return None
        if not continuous_history(row, raw(prev), raw(cursor)):
            return None
        history.append(command)
        cursor = prev
    return history[::-1] if history else None


def ground_contrast(atom, events, raw, before, operand, port, *, current=None):
    code = contrast_program(atom)
    if code["op"] == "command_count":
        if current is not None and (type(current) is not int or not 1 <= current <= 6):
            return None
        history = episode_commands(events, raw, before, code["width"])
        return None if history is None else read_contrast(atom, None, None, history)
    if operand is None:
        return None
    slot = port or operand["default"]
    if not slot or not 1 <= slot <= len(operand["roles"]) or before != operand["before"]:
        return None
    return read_contrast(atom, raw(before)["frame"][-1], operand["roles"][slot - 1]["support"], [])
