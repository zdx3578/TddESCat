"""Recompute the support and native questions for a prospective hold."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import json

from scripts.v21_action_category import minimal, require


def reading(image, width, command, past):
    centre = around = links = -1
    if command[0] == 6:
        _, x, y = command
        height = len(image) // width
        require(0 <= x < width and 0 <= y < height, "hold target outside view")
        centre = image[y*width + x]
        around = links = 0
        for i, (u, v) in enumerate(((x, y+1), (x, y-1), (x+1, y), (x-1, y))):
            value = image[v*width + u] if 0 <= u < width and 0 <= v < height else 256
            around = around*257 + value
            links |= int(value == centre) << i
    return (centre, around, links, *past)


@dataclass(frozen=True)
class Witness:
    event: str
    image: bytes
    command: tuple
    fields: tuple
    outcome: int


def verify_native(category, count, comparisons, negatives, cut):
    if category is None:
        return
    pairs = Counter((count, case.outcome) for case in comparisons)
    keys = sorted(pairs)
    require(any(p["basis"] == list(map(list, keys))
                and len(p["weights"]) == len(keys)
                and all(w >= pairs[k] for k, w in zip(keys, p["weights"], strict=True))
                for p in category["equalizers"]), "missing hold equalizer")
    if negatives:
        require(any(p["rows"] == negatives and p["mask"] == cut for p in category["covers"]),
                "missing hold quotient")


def condition(cases, previous, image, width, command, count, category):
    fields = reading(image, width, command, previous)
    rejects = set()
    comparisons = []
    for row in cases:
        if row.image == image and row.command == command:
            return None
        if row.fields[0] != fields[0]:
            continue
        comparisons.append(row)
        if row.outcome != count:
            rejects.add(tuple(int(x != y) for x, y in zip(fields, row.fields, strict=True)))
    if (0,)*7 in rejects:
        return None
    rows = [[0]*7 + [1]] + [list(r)+[2] for r in sorted(rejects)] if rejects else []
    cut = minimal(rows)[0] if rows else 0
    # Recover the fibre in evidence order, counting a repeated input once.
    basis = {}
    for row in comparisons:
        if all(not (cut & (1 << i)) or row.fields[i] == x for i, x in enumerate(fields)):
            require(row.outcome == count, "motion in a projected hold")
            basis.setdefault((row.image, row.command), row.event)
            if len(basis) == 3:
                break
    if len(basis) < 3:
        return None
    verify_native(category, count, comparisons, rows, cut)
    return dict(version=1, count=count, current=list(fields), mask=cut,
                support=list(basis.values()), sources=[r.event for r in comparisons])


class HoldAudit:
    def __init__(self):
        self.cells = defaultdict(list)
        self.restart()

    def restart(self, *, clear=False):
        if clear:
            self.cells.clear()
        self.previous = (-1,)*4

    @staticmethod
    def key(image, width, menu, command):
        return len(image), width, tuple(sorted(set(menu))), command[0]

    def observe(self, event, image, width, menu, command, frames):
        if not frames or command[0] not in range(1, 7):
            self.restart()
            return
        fields = reading(image, width, command, self.previous)
        label = len(frames) if all(f == image for f in frames) else -len(frames)
        self.cells[self.key(image, width, menu, command)].append(
            Witness(event, image, tuple(command), fields, label))
        import numpy as np
        k = int(np.count_nonzero(np.frombuffer(image, np.uint8) != np.frombuffer(frames[-1], np.uint8)))
        self.previous = (command[0], len(frames), k, int(k > 0))

    def prepare(self, ticket, image, width, menu, command):
        if not ticket or ticket.get("version", 0) < 50:
            return
        require("holding" in ticket, "missing hold protocol")
        proof = ticket["holding"]
        order = ticket["generation"]["ordered"]
        forecast = ticket["forecast"]
        claimed = order["status"] == "induced_hold"
        require(claimed == (proof is not None), "unattributed hold")
        if not claimed and (order["status"] != "uncertain" or forecast["edits"]):
            return
        count = order["count"]
        require(type(count) is int and count > 0 and command[0] in range(1, 7) and not forecast["edits"]
                and forecast["expects_empty"] is claimed, "incompatible hold trigger")
        key = self.key(image, width, menu, command)
        answer = condition(self.cells.get(key, ()), self.previous, image, width,
                           tuple(command), count, ticket.get("category"))
        require(claimed == (answer is not None), "hold application disagrees with public history")
        if not claimed:
            return
        seed = proof.get("seed")
        require(isinstance(seed, list) and len(seed) == 1 and
                any(k[:2] == key[:2] and k[-1] == key[-1] and
                    any(r.event == seed[0] and abs(r.outcome) == count for r in group)
                    for k, group in self.cells.items()), "unseen hold duration")
        answer["seed"] = seed
        require(json.dumps(proof, sort_keys=True) == json.dumps(answer, sort_keys=True)
                and order["sources"] == answer["support"] and order["windows"] == [[]]*count
                and set(seed + answer["sources"]) <= set(forecast["reads"]) <= set(ticket["reads"]),
                "unverified hold evidence")
