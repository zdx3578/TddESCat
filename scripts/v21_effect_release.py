"""Independent forward change index for temporal rivals of learned departures."""

from bisect import bisect_left
from collections import defaultdict

from scripts.v21_effect_tasks import points, require


def applies(program):
    v = program.get("transport_version", 0)
    return v == 3 or (v in (4, 5) and not program["readers"][0]["arrival"])


def unresolved(part):
    return "release" in part and part["release"]["fit"]["status"] in ("competing", "blocked")


class History:
    def __init__(self, rows, previous, *, interrupted=False):
        self.interrupted = interrupted
        # Reference deliberately builds the full forward index. No reverse
        # traversal, Julia signatures or future frames provide the answers.
        self.rows = rows
        self.top = len(rows)
        self.events = {}
        self.changes = defaultdict(list)
        self.links = []
        prior = None
        for i, (key, pair, before, frames) in enumerate(rows):
            require(1 <= key[0] <= 6 and pair["event"] not in self.events and frames
                    and (not prior or (prior[0] == pair["before"] and prior[1] == before))
                    and all(list(map(len, f)) == list(map(len, before)) for f in frames),
                    "Broken release trajectory")
            self.links.append(pair["before"])
            self.events[pair["event"]] = i
            for x, y in points(before):
                if before[y][x] != frames[-1][y][x]:
                    self.changes[x, y].append((i, before[y][x]))
            prior = pair["event"], frames[-1]
        current = previous[0]["event_id"]
        require(prior is None or prior == (current, previous[1]["frame"][-1]), "Stale release input")
        self.links.append(current)

    def expect(self, image, cells):
        p = image["program"]
        floor, work, blocked = self.top, 0, False

        def lookup(i, x, y):
            nonlocal floor, work, blocked
            changes = self.changes[x, y]
            j = bisect_left(changes, (i,))
            k, old = changes[j - 1] if j else (0, -1)
            work += i - k
            floor = min(floor, k)
            # A prior trial across a gap cannot answer this read. Failure to
            # reach it is different from exhausting a complete new history.
            blocked = not j and self.interrupted
            return [self.top - k if j else 0, old]

        reads = []
        for x, y, _ in cells:
            reads.append(lookup(self.top, x, y))
            if blocked:
                break
        events = []
        fit = dict(status="unopposed", events=events, matches=0, counterexample=None)
        if blocked:
            fit["status"] = "blocked"
        elif any(depth and past != p["value"] for depth, past in reads):
            for src in reversed(image["sources"]):
                row = self.events[src["event"]]
                cmd, pair, before, frames = self.rows[row]
                require(src == pair and list(cmd) == image["binding"]["command"], "Wrong release evidence")
                floor = min(floor, row)
                idx = p["phase"]["index"]
                after = frames[-1 if idx is None else idx]
                found = False
                for x, y in sorted(points(before)):
                    if before[y][x] != p["old"] or before[y][x] == after[y][x]:
                        continue
                    depth, past = lookup(row, x, y)
                    if blocked:
                        fit["status"] = "blocked"
                        break
                    if not depth:
                        continue
                    if past != after[y][x]:
                        fit.update(status="refuted", counterexample=dict(
                            event=src["event"], x=x, y=y, observed=past, value=after[y][x], depth=depth))
                        break
                    found = True
                    fit["matches"] += 1
                if blocked or fit["counterexample"]:
                    break
                if found:
                    events.append(src["event"])
            else:
                fit["status"] = "competing" if len(events) >= 2 else "insufficient"
        return dict(sources=self.links[floor:][::-1], inspected=work, reads=reads, fit=fit)


def alternatives(part):
    history = part.get("release")
    if history and history["fit"]["status"] == "competing":
        for (x, y, _), (depth, prior) in zip(part["cells"], history["reads"], strict=True):
            if depth and prior != part["value"]:
                yield x, y, prior, f"{part['definition']}/history/{history['sources'][depth - 1]}"
