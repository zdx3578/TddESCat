"""Pre-action fixed and separate inverse queries. Dispatch eligibility is resolved later by CAP."""

from collections import Counter, defaultdict
from itertools import chain

from tests.bench.v21_control_protocol import require
from tests.bench.v21_target_control_terms import (
    Ledger, difference_bits, inverse_members, minimal, objectives, project, relative_pair, requested, transform_command,
)


def commitments(row):
    w = row["extent"][1]
    return {tuple(f["command"]): dict(written={x+y*w: b for _, x, y, _, b in f["edits"]},
                                      held={x+y*w for _, x, y, _, _ in f["held"]},
                                      hold=f["status"] == "hold", status=f["status"], reads=f["reads"])
            for f in row["local"]["forecasts"]}


def answer(before, forecast, i):
    if forecast is None:
        return None
    if forecast["hold"] or i in forecast["held"]:
        return before[i]
    return forecast["written"].get(i)


def covered(issued, goal):
    return issued is not None and all(issued["written"].get(i) == b for i, (_, b) in goal.required.items())


def writes(values, screen, width):
    return [[i % width, i//width, screen[i], b] for i, b in sorted(values.items())]


class Query:
    def __init__(self, row, ledger):
        self.h, self.w = row["extent"]
        self.before = bytes.fromhex(row["before"])
        self.packed = int.from_bytes(self.before, "little")
        self.mask = int.from_bytes(b"\x01"*len(self.before), "little")
        self.domain = {}
        self.differences = {}
        self.row = row
        self.ledger = ledger
        self.rival = tuple(row["baseline"])
        self.allowed = tuple(tuple(c) for c in row["commands"] if c[0] in range(1, 7))
        self.issued = commitments(row)
        self.selected = tuple(row["local"]["selected"] or row["action"])
        self.menu = tuple(sorted(row["menu"]))

    def distance(self, e):
        if e.step not in self.differences:
            self.differences[e.step] = difference_bits(self.packed, e.packed, self.mask)
        return self.differences[e.step]

    def near(self, cmd, required):
        rows = (e for e in self.ledger.by_command.get(cmd, ()) if e.menu == self.menu
                and (e.origin is None or self.before[e.origin] == e.before[e.origin])
                and all(e.before[i] == a for i, (a, _) in required.items()))
        return minimal((self.distance(e), e) for e in rows)

    def findings(self, goal, cost):
        """Generate all literal and translated readings first. Age and position never licence an action."""
        found = defaultdict(list)
        fixed = goal.kind == "fixed"
        pair = min(goal.groups, key=lambda k: (len(self.ledger.index.get(k, ())), k))
        for e in self.ledger.index.get(pair, ()):
            if e.menu != self.menu or (fixed and e.command[0] != 6):
                continue
            cost["input_relations"] += 1
            for offset in inverse_members(e, goal, cost):
                command = transform_command(e, offset, self.before, self.menu, self.domain, cost)
                if command is None or command == self.rival:
                    continue
                if fixed and command in self.allowed:
                    cost["already_offered"] += 1
                    continue
                original = self.issued.get(command)
                if original and original["hold"]:
                    cost["local_hold"] += 1
                    continue
                projected = project(e, offset, self.before, goal)
                if projected is None:
                    cost["region_veto"] += 1
                    continue
                effect, withdrawn = projected
                if original:
                    absolute = {i: answer(self.before, original, i) for i in effect}
                    if any(v is not None and v != effect[i] for i, v in absolute.items()):
                        cost["opposed"] += 1
                        continue
                cost["linked"] += 1
                found[command].append((e, offset, effect, withdrawn, ()))
        if fixed and 6 in self.menu:
            for e in self.ledger.examples:
                if e.menu != self.menu or e.command[0] != 6:
                    continue
                for shift, mapping, effect in relative_pair(e, goal, self.before, cost):
                    cmd = transform_command(e, shift, self.before, self.menu, self.domain, cost, mapping)
                    if cmd is None or cmd in self.allowed or cmd == self.rival:
                        continue
                    cost["rebound_pairs"] += 1
                    found[cmd].append((e, shift, effect, [], sorted(mapping.items())))
        return found

    def forecast(self, command, candidates, goal, cost):
        nearest = self.near(command, goal.required)
        against = [e.step for e in nearest if not all(e.after[i] == b for i, (_, b) in goal.required.items())]
        if against:
            cost["opposed_history"] += 1
            return dict(command=command, rejected="history", conflicts=against, sources=[e.step for e, *_ in candidates])
        options = []
        for e, offset, effect, withdrawn, palette in candidates:
            dx, dy = offset
            quality = [int(bool(palette)), int(bool(dx or dy)), len(withdrawn), self.distance(e).bit_count(),
                       abs(dx)+abs(dy), -e.step]
            options.append((quality, e, offset, effect, withdrawn, palette))
        rank, best, shift, effect, withdrawn, palette = min(options, key=lambda it: it[0])
        prior = self.issued.get(command)
        all_writes = dict(prior["written"]) if prior else {}
        all_writes.update(effect)
        support = sorted({e.step for e, *_ in candidates})
        rank = [-int(bool(nearest)), -len(nearest), -len(support), *rank, *command]
        method = "palette" if palette else "translated" if shift != (0, 0) else "literal"
        result = dict(command=command, method=method, source=best.step, palette=palette, trigger=best.command,
                      prior=[e.step for e in self.ledger.by_command.get(command, ())],
                      offset=shift, writes=writes(all_writes, self.before, self.w), withdrawn=withdrawn,
                      sources=support, matches=[e.step for e in nearest], rank=rank)
        return result

    def solve(self, goal):
        """A covered original always stays in place. Unresolved questions retain their full denominator."""
        target = self.row["target"] if goal.kind == "fixed" else goal.cells(self.w)
        base = self.selected
        reference = self.issued.get(self.rival)
        dual = [answer(self.before, reference, y*self.w+x) for x, y, _, _ in target]
        direct = [c for c in self.allowed if c != self.rival and covered(self.issued.get(c), goal)]
        fixed = goal.kind == "fixed"
        priority = base if base in direct else (direct[0] if direct else None)
        if fixed:
            require(not direct or priority == base, "local policy did not cover a registered alternative")
        stats = Counter()
        additional = []
        if not direct:
            found = self.findings(goal, stats)
            for command, candidates in sorted(found.items()):
                additional.append(self.forecast(command, candidates, goal, stats))
        return dict(kind=goal.kind, source=goal.source, target=target, local=direct, preferred=priority,
                    rival=dual, extra=additional, stats=stats)


def questions(row, ledger: Ledger):
    ledger.advance(row)
    original = requested(row)
    answer = dict(stream=row["stream"], game=row["game"], step=row["step"], prefix=row["prefix"],
                  isolated=row["action"][0] == 7, queries=[], inside=False)
    if answer["isolated"]:
        return answer
    extra = objectives(ledger.ending())
    if any(g.required == original.required for g in extra):
        answer["inside"] = True
    fresh = (g for g in extra if g.required != original.required)
    tasks = chain([original] if original.required else [], fresh)
    context = Query(row, ledger)
    for goal in tasks:
        answer["queries"].append(context.solve(goal))
    return answer
