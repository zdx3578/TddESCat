"""Deletion-local indexes over an immutable prefix; no conclusions or permissions."""
from collections import defaultdict


class Projection:
    def __init__(self, prefix, command, origins, budget):
        self.history = defaultdict(dict)
        self.omit = defaultdict(set)
        self.exact = []
        self.arrivals = defaultdict(list)
        self.positives = {}
        self.excess = {}
        self.components = {}
        owners = {}
        for i, (s, group) in enumerate(zip(prefix.samples, origins, strict=True)):
            budget[0] -= 1 + len(s.edits)
            if budget[0] < 0:
                return
            exact = list(s.command) == command
            if exact:
                self.exact.append(i)
            for k in sorted(s.edits):
                pair = int(s.prior[k-1]), int(s.windows[-1][k-1])
                self.history[pair].setdefault(i+1, []).append(k)
                if exact:
                    self.arrivals[pair].append((i, k))
                if owners.setdefault(k, group) != group:
                    owners[k] = None
        budget[0] -= len(owners)
        if budget[0] < 0:
            return
        self.owners = owners
        self.active = set(owners)
        for k, group in owners.items():
            if group is not None:
                self.omit[group].add(k)

    def subset(self, group, kept, pairs, incident, focus, budget):
        excluded = self.omit.get(group, ())
        budget[0] -= len(excluded) + len(self.exact)
        selected = [i for i in self.exact if i in kept]
        history = {}
        for pair, rows in self.history.items():
            budget[0] -= 1 + len(rows)
            if budget[0] < 0:
                return None
            history[pair] = {j: sites for j, sites in rows.items() if j-1 in kept}
        for pair, events in self.arrivals.items():
            if focus is not None and pair[0] not in focus and incident is pairs:
                continue
            sink = pairs if focus is None or pair[0] in focus else incident
            if len(selected) == len(self.exact):
                sink[pair] = events
            else:
                budget[0] -= len(events)
                if budget[0] < 0:
                    return None
                subset = [(i, k) for i, k in events if i in kept]
                if subset:
                    sink[pair] = subset
        return selected, self.active.difference(excluded), history

    def relevant(self, pair, candidates, changed, removed, prefix, left, shift):
        # A shift already obeys all positive constraints. It can cease
        # to do so only if a required position disappears with the group.
        if pair not in self.positives:
            left[0] -= len(changed)*len(candidates)
            if left[0] < 0:
                return None
            impacts = {}
            for dx, dy in candidates:
                impacts[dx, dy] = {self.owners[shift(k, -dx, -dy, prefix.width, len(prefix.current))]
                                   for _, k in changed}
            self.positives[pair] = impacts
        return [d for d, owners in self.positives[pair].items() if removed not in owners]

    def overpredicts(self, prefix, i, pair, delta, active, raw, left, shift):
        # A row stays entirely known or disappears. A first surplus
        # donor is still decisive unless this group was its only owner.
        a, b = pair
        key = i, pair, delta
        left[0] -= 1
        if left[0] < 0:
            return None
        if key in self.excess:
            j = self.excess[key]
            if not j or j in active:
                return bool(j)
        s = prefix.samples[i]
        for j in raw[i, b]:
            left[0] -= 1
            if left[0] < 0:
                return None
            k = shift(j, *delta, prefix.width, len(s.prior))
            if k and s.prior[k-1] == a and s.windows[-1][k-1] != b:
                self.excess.setdefault(key, j)
                if j in active:
                    return True
        self.excess.setdefault(key, 0)
        return False


def project(prefix, rows, pair, candidates, active, raw, index, left, shift):
    viable, valid = [], []
    for delta in candidates:
        for which, group in enumerate(rows):
            extra = False
            for i in group:
                extra = index.overpredicts(prefix, i, pair, delta, active, raw, left, shift)
                if extra is None:
                    return None
                if extra:
                    break
            if extra:
                break
            if not which:
                viable.append(delta)
        if not extra:
            valid.append(delta)
            if len(valid) == 2:
                break
    return viable, valid
