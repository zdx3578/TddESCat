"""Reconstruct generated pre-action readers from public pixels and issued commands.

The only inputs are signed decisions, public receipts and their ordered prefix.
This checker never calls Julia, CAP or the learner and never sees a reference
list of expected discoveries. Internal sample indices are zero based.
"""

from collections import Counter, defaultdict
from copy import copy
from dataclasses import dataclass
from hashlib import sha256

import numpy as np

from scripts.v22_operational import action, digest, legal, require
from scripts.v22_phase_availability import audit_availability, settle_availability
from scripts.v22_phase_projection import audit_projection, settle_projection
from scripts.v22_phase_regions import audit_region, settle_region


def read_factor(fine, coarse):
    require(len(fine) == len(coarse), "misaligned support")
    images, missing, seen = [], [], {}
    for i, (left, right) in enumerate(zip(fine, coarse, strict=True), 1):
        if -1 in (left, right):
            missing.append(i)
        elif left not in seen:
            seen[left] = i, right
            images.append([left, right])
        elif seen[left][1] != right:
            return dict(status="conflict", image=images, missing=missing, witness=[seen[left][0], i])
    return dict(status="partial" if missing or not images else "factor", image=images, missing=missing, witness=None)


def minimal_keys(edges):
    """An independent incremental transversal computation, retaining the empty key."""
    keys = {frozenset()}
    for edge in edges:
        grown = set()
        for key in keys:
            if key.intersection(edge):
                grown.add(key)
            else:
                grown.update(key.union((port,)) for port in edge)
        keys = set()
        for key in sorted(grown, key=len):
            if not any(smaller <= key for smaller in keys):
                keys.add(key)
    return keys


def obstructions(bad):
    minimum = {}
    for row, edge in bad.items():
        if any(other <= edge for other in minimum.values()):
            continue
        minimum = {i: x for i, x in minimum.items() if not edge <= x}
        minimum[row] = edge
    return minimum


def validate_conditions(proof, bad, *, originals=None):
    minimum = obstructions(bad)
    require(proof["rows"] == list(minimum if originals is None else originals), "changed joint obstruction")
    sets = {frozenset(key) for key in proof["keys"]}
    require(len(sets) == len(proof["keys"]) == len(proof["witnesses"]), "repeated or missing joint proof")
    if proof["status"] == "factored":
        clauses = [sorted(bad[i]) for i in (minimum if originals is None else originals)]
        require(proof["clauses"] == clauses and proof["cursor"] is None and sets, "changed factored formula")
        # Every single deletion must have a surviving binding or a real singleton obstruction.
        for k in proof["keys"][0]:
            require([k] in clauses or any(k not in key for key in sets), "lost alternative binding")
    else:
        require(not proof.get("clauses"), "unexpected auxiliary formula")
        required = "missing_read" if any(not edge for edge in bad.values()) else "complete"
        require(proof["status"] == required and proof["cursor"] is None and
                sets == minimal_keys(minimum.values()), "incomplete minimal covers")
    for key, copied in zip(proof["keys"], proof["witnesses"], strict=True):
        require(sorted(set(key)) == key and all(set(key) & edge for edge in bad.values()), "insufficient condition")
        witnesses = [[k, next((i for i, edge in bad.items() if edge.intersection(key) == {k}), None)] for k in key]
        require(copied == witnesses and all(i is not None for _, i in witnesses), "false deletion witness")


def points(width, sites):
    return [[(i-1) % width, (i-1)//width] for i in sites]


def encoded(command):
    a, x, y = command
    return a*4225 + (x+1)*65 + y+1


def ends(value):
    return list(divmod(value, 256)) if value else [-1, -1]


@dataclass
class Sample:
    event: str
    before: str
    command: list
    prior: np.ndarray
    windows: list
    words: dict
    edits: dict


def original(event, command, prior, windows):
    words = defaultdict(list)
    old = prior
    for phase, new in enumerate(windows, 1):
        require(old.shape == new.shape, "phase changed extent")
        for i in np.flatnonzero(new != old).tolist():
            words[i+1].append((phase, int(old[i]), int(new[i])))
        old = new
    edits = {i+1: int(prior[i])*256 + int(old[i]) for i in np.flatnonzero(old != prior).tolist()}
    return Sample(event["event_id"], event["before_ref"], command, prior, windows,
                  {p: tuple(w) for p, w in words.items()}, edits)


def resulting(sample, width):
    pieces = defaultdict(list)
    omitted = []
    for i, word in sorted(sample.words.items()):
        pieces[word].append(i)
        a, b = word[0][1], word[-1][-1]
        for phase, _, value in word:
            if value not in (a, b):
                omitted.append([*points(width, [i])[0], phase, value, b])
    candidates = []
    for word, sites in pieces.items():
        if len(sites) <= 1:
            continue
        colors = list(dict.fromkeys([word[0][1], *(v for _, _, v in word)]))
        trace = dict(colors=colors, phases=[i for i, _, _ in word], start=word[0][1], stop=word[-1][2],
                     occurrences=len(sites)*len(word))
        candidates.append(dict(members=points(width, sites), word=list(map(list, word)), trace=trace,
                               control=False, identity=False))
    return omitted, candidates


def window_loss(sample, width):
    """Find an endpoint collision with an actual, different ordered reading."""
    first, hidden, pair = {}, None, None
    for site, word in sorted(sample.words.items()):
        prior, endpoint = word[0][1], word[-1][2]
        if hidden is None:
            for phase, _, value in word:
                if value not in (prior, endpoint):
                    hidden = dict(point=points(width, [site])[0], phase=phase, prior=prior,
                                  observed=value, endpoint=endpoint)
                    break
        old = first.setdefault((prior, endpoint), site)
        if pair is None and word != sample.words[old]:
            phase, a, b = next((i, int(frame[old-1]), int(frame[site-1]))
                               for i, frame in enumerate(sample.windows, 1) if frame[old-1] != frame[site-1])
            pair = dict(points=points(width, [old, site]), phase=phase, prior=prior, observed=[a, b],
                        endpoint=endpoint)
        if hidden and pair:
            break
    if hidden is None and pair is None:
        return None
    return dict(event=sample.event, equal_frames=not sample.edits, hidden=hidden, pair=pair)


def partition(values):
    """Represent each equal-value fiber by its exact set of sample indices."""
    bits = {}
    for i, value in enumerate(values):
        bits[value] = bits.get(value, 0) | 1 << i
    return tuple(bits.values())


def collisions(mask, outputs):
    """Count unordered different-output pairs, without constructing pairs."""
    return (mask.bit_count() ** 2 - sum((mask & m).bit_count() ** 2 for m in outputs)) // 2


class Prefix:
    def __init__(self, samples, prior, command):
        self.samples = tuple(samples)
        self.width = prior.shape[1]
        self.current = prior.ravel()
        self.command = command
        self.columns = {}
        self.pairs = {}
        self.fibers = {}
        self.port_groups = {}
        self.lost_supports = {}
        self.group_index = {}
        self.group_values = {}
        self.command_column = None
        self.plain = self.current.tolist()

    def with_command(self, command):
        """Reuse one historical prefix. Never share current command values."""
        child = copy(self)
        child.command = command
        child.command_column = None
        child.plain = self.current.tolist()
        return child

    def predictions(self):
        latest = self.current.tolist()
        for row in reversed(self.samples):
            if row.command == self.command:
                for i, changed in row.edits.items():
                    old, new = ends(changed)
                    if latest[i-1] == old:
                        latest[i-1] = new
                break
        return self.plain, latest

    def groups(self, phase=False, *, focus=None):
        if focus is not None:
            focus = set(focus)
            if not focus:
                return
        if phase not in self.group_index:
            touched = defaultdict(list)
            for i, sample in enumerate(self.samples):
                for site, val in (sample.words if phase else sample.edits).items():
                    touched[site].append((i, val))
            coedits = defaultdict(list)
            for site, history in sorted(touched.items()):
                coedits[tuple(history)].append(site)
            self.group_index[phase] = [(hist, sites) for hist, sites in coedits.items()
                                       if not phase or any(len(v) > 1 for _, v in hist)]
        for history, members in self.group_index[phase]:
            if focus is not None and focus.isdisjoint(members):
                continue
            key = phase, members[0]
            if key not in self.group_values:
                values = [0] * len(self.samples)
                for i, v in history:
                    values[i] = v
                self.group_values[key] = values
            yield members, self.group_values[key]

    def value(self, i, port):
        lag, k = port
        require(lag >= 0 and (lag or k >= 0), "future observation in a generated reader")
        j = i-lag
        if j < 0:
            return -1
        live = j == len(self.samples)
        if not k:
            return encoded(self.command if live else self.samples[j].command)
        if k > 0:
            return int((self.current if live else self.samples[j].prior)[k-1])
        phase, site = divmod(-k-1, self.current.size)
        windows = self.samples[j].windows
        return int(windows[phase][site]) if phase < len(windows) else -1

    def column(self, port):
        if port == (0, 0):
            if self.command_column is None:
                self.command_column = [encoded(row.command) for row in self.samples] + [encoded(self.command)]
            return self.command_column
        if port not in self.columns:
            self.columns[port] = [self.value(i, port) for i in range(len(self.samples)+1)]
        return self.columns[port]

    def ports(self, a, b):
        if (a, b) in self.pairs:
            return self.pairs[a, b]
        candidates = []
        for lag in range(min(a, b)+1):
            x, y = self.samples[a-lag], self.samples[b-lag]
            if x.command != y.command:
                candidates.append((lag, 0))
            candidates.extend((lag, k+1) for k in np.flatnonzero(x.prior != y.prior).tolist())
            if lag and not candidates:
                earliest = {}
                for phase, (left, right) in enumerate(zip(x.windows, y.windows)):
                    for k in np.flatnonzero(left != right).tolist():
                        earliest.setdefault(k, -(phase*self.current.size+k+1))
                candidates.extend((lag, earliest[k]) for k in sorted(earliest))
            if candidates:
                break
        self.pairs[a, b] = candidates
        return candidates

    def classes(self, i, j, ports):
        # Only the partition of previous measurements matters to the score.
        # Keep every original address in trial order, and the missing mask.
        if (i, j) not in self.port_groups:
            representatives = {}
            classes = []
            for p in ports:
                if p not in self.fibers:
                    col = self.column(p)
                    if col[-1] == -1:
                        self.fibers[p] = None
                    else:
                        cells = {}
                        for k, val in enumerate(col[:-1]):
                            cells[val] = cells.get(val, 0) | 1 << k
                        self.fibers[p] = (cells.pop(-1, 0), tuple(cells.values()))
                group = self.fibers[p]
                if group is not None:
                    idx = representatives.setdefault(group, len(representatives))
                    classes.append((p, idx))
            self.port_groups[i, j] = tuple(representatives), classes
        return self.port_groups[i, j]

    def query(self, values, *, control=False, excluded=None):
        active = list(range(len(values)))
        outputs = () if control else partition(values)
        path, steps = [], []
        while active:
            i = active[0]
            j = next((k for k in active if values[k] != values[i]), None)
            if j is None:
                return "known", path, active, steps, None
            ports = self.ports(i, j)
            if not ports or control and ports[0][0]:
                return "inseparable", path, active, steps, [i+1, j+1]
            if control:
                p = ports[0]
            else:
                classes, available = self.classes(i, j, ports)
                if excluded:
                    if all((i, j, p) in excluded for p in ports):
                        return "withdrawn", path, active, steps, [i+1, j+1]
                    available = [(p, label) for p, label in available if (i, j, p) not in excluded]
                if not available:
                    return "missing_read", path, active, steps, [i+1, j+1]
                mask = sum(1 << k for k in active)
                total = collisions(mask, outputs)
                gains = []
                for absent, groups in classes:
                    before = collisions(mask & ~absent, outputs) if absent & mask else total
                    gains.append(before-sum(collisions(mask & group, outputs) for group in groups))
                largest = max(gains[label] for _, label in available) if excluded else max(gains)
                tied = [q for q, label in available if gains[label] == largest]
                p = tied[0]
                steps.append((i, j, p, total, largest, tied))
            col = self.column(p)
            path.append([*p, col[-1]])
            active = [k for k in active if col[k] == col[-1]]
        return "unseen", path, active, steps, None

    def rebound_query(self, values, sites, retired=()):
        """Only the caller may authorize withdrawals, never a candidate receipt."""
        withdrawn, excluded = [], set()
        while True:
            q = self.query(values, excluded=excluded)
            changes = list(self.repairs(q[3], values, sites))
            rejected = next((k for k, r in enumerate(changes) if r["id"] in retired), None)
            if rejected is None:
                return q, changes, withdrawn
            withdrawn.append(changes[rejected]["id"])
            excluded.add(q[3][rejected][:3])

    def projection(self, values, prior):
        status, path, active, _, _ = self.query(values, control=True)
        if status != "known" or not values[active[0]]:
            return None
        old, value = ends(values[active[0]])
        if old != prior:
            return None
        bad = {i+1: {j for j, (lag, slot, x) in enumerate(path) if self.column((lag, slot))[i] != x}
               for i, v in enumerate(values) if v != values[active[0]]}

        def delete(order):
            left = set(range(len(path)))
            for j in order:
                if all(edge.intersection(left - {j}) for edge in bad.values()):
                    left.remove(j)
            return sorted(left)

        kept = delete(reversed(range(len(path))))
        other = delete(range(len(path)))
        return dict(path=path, prior=old, value=value, short=[path[j] for j in kept], other=[path[j] for j in other],
                    witnesses=[[j+1, next(i for i, edge in bad.items() if edge.intersection(kept) == {j})] for j in kept],
                    removed=[g for j, g in enumerate(path) if j not in kept])

    def validate_guards(self, proof, values, path, active, steps):
        dissent = [i for i, v in enumerate(values) if v != values[active[0]]]
        allowed = dict.fromkeys((a, b) for a, b, _ in path)
        for *_, alternatives in steps:
            allowed.update(dict.fromkeys(alternatives))
        groups = defaultdict(list)
        unknown = set()
        for port in allowed:
            col = self.column(port)
            if col[-1] == -1 or not all(col[i] == col[-1] for i in active):
                continue
            unknown.update(i+1 for i in dissent if col[i] == -1)
            hits = tuple(i for i in dissent if col[i] not in (-1, col[-1]))
            if hits:
                groups[hits].append([*port, col[-1]])
        original = {i+1: {j for j, edge in enumerate(groups, 1) if i in edge} for i in dissent}
        minimal = obstructions(original)
        if all(minimal.values()):
            essential = defaultdict(list)
            for hits, ports in groups.items():
                restricted = tuple(i for i in hits if i+1 in minimal)
                if restricted:
                    essential[restricted].extend(ports)
            aliases = list(essential.values())
        else:
            aliases = list(groups.values())
        guards = [group[0] for group in aliases]
        missing = sorted(unknown)
        require(proof and proof["guards"] == guards and proof["aliases"] == aliases and proof["missing"] == missing,
                "reader substitution or changed domain")
        bad = {i+1: {j for j, (a, b, value) in enumerate(guards, 1)
                     if self.column((a, b))[i] not in (-1, value)} for i in dissent}
        validate_conditions(proof, bad, originals=minimal)
        counts = Counter()
        if proof["keys"]:
            primary = set(proof["keys"][0])
            for edge in bad.values():
                hit = primary & edge
                if len(hit) == 1:
                    counts[next(iter(hit))] += 1
        return proof["status"], counts

    def repairs(self, steps, values, sites):
        old = []
        members = points(self.width, sites)
        for i, j, p, total, removed, _ in steps:
            a, b = self.samples[i], self.samples[j]
            conflict = [a.event, b.event]
            different = [self.value(k, p) for k in (i, j)]
            answers = [ends(values[k]) for k in (i, j)]
            refs = [a.before, a.event, b.before, b.event]
            for lag, _ in [*old, p]:
                for k in (i, j):
                    refs.extend(self.samples[r].before for r in range(k-lag, k))
            key = "generated-read/"+digest([conflict, members, old, p, different, answers])
            yield dict(id=key, conflict=conflict, members=members, phase=0, commands=[a.command, b.command],
                       answers=answers, old=old.copy(), added=list(p), values=different, sources=list(dict.fromkeys(refs)),
                       total=total, removed=removed)
            old.append(list(p))

    def phases(self):
        for sites, words in self.groups(phase=True):
            status, _, active, _, _ = self.query(words)
            if status != "known" or not words[active[0]]:
                continue
            path = words[active[0]]
            prior = path[0][1]
            if any(self.current[i-1] != prior for i in sites):
                continue
            for phase, _, value in path:
                if value != path[-1][-1]:
                    yield dict(id=digest([sites, phase, prior, value]), phase=phase, members=points(self.width, sites),
                               prior=prior, value=value, sources=sorted(self.samples[i].event for i in active))

    def impacts(self, issue):
        """Delete one actual guard and re-enable every admissible alias and key.

        Store one raw witness per observed outcome class, with a multiplicity.
        Every individual deletion is retained in the signed source row.
        """
        witnesses = {}
        generated = {r["id"]: r for r in issue["repairs"]}
        samples = {r.event: r for r in self.samples}
        for ordinal, row in enumerate(issue["rows"], 1):
            proof = row["conditions"]
            if row["status"] != "known" or not proof["keys"]:
                continue
            primary = proof["keys"][0]
            left = self.samples[row["support"][0]-1]
            for guard, old in proof["witnesses"][0]:
                lag, slot, value = proof["guards"][guard-1]
                right = self.samples[old-1]
                site = row["sites"][0]
                a, b = left.edits.get(site, 0), right.edits.get(site, 0)
                require(guard in primary and a != b, "missing deletion conflict")
                aliases = proof["aliases"][guard-1]
                substitute = next((k for k in proof["keys"] if guard not in k), None)
                alternative = "alias" if len(aliases) > 1 else "key" if substitute is not None else None
                difference = "domain" if left.prior[site-1] != right.prior[site-1] else "output"
                direct_collision = left.command == right.command and np.array_equal(left.prior, right.prior)
                lag_origin = None
                if lag:
                    # Trigger and deletion are different comparisons. A
                    # minimal-key witness can be any opposing support row.
                    lag_origin = next(generated[r]["conflict"] for r in row["causes"]
                                      if generated[r]["added"][0] == lag)
                    a0, b0 = (samples[t] for t in lag_origin)
                    require(a0.command == b0.command and np.array_equal(a0.prior, b0.prior),
                            "history used before a direct collision")
                kind = "command" if not slot else "pixel" if slot > 0 else "ordered"
                complete = all(self.column(tuple(proof["guards"][k-1][:2]))[old-1] != -1
                               for k in primary if k != guard)
                matches = self.lost_supports[ordinal][guard]
                profile = (kind, lag, alternative, difference, direct_collision, complete, matches == 1)
                if profile not in witnesses:
                    readings = [self.column((lag, slot))[k-1] for k in (row["support"][0], old)]
                    require(matches and readings[0] == value and readings[1] not in (value, -1),
                            "unmeasured deletion witness")
                    witnesses[profile] = dict(row=ordinal, guard=guard, id=row["id"], kind=kind, lag=lag,
                                              measured=readings, lost_supports=matches, complete=complete,
                                              point=points(self.width, [site])[0], members=len(row["sites"]),
                                              priors=[int(x.prior[site-1]) for x in (left, right)],
                                              outputs=[int(x.windows[-1][site-1]) for x in (left, right)],
                                              value=value, slot=slot, source=left.event, conflict=right.event,
                                              replacement=alternative, alternative=substitute,
                                              alias=aliases[1] if len(aliases) > 1 else None,
                                              loss=difference, direct_collision=direct_collision, lag_origin=lag_origin, count=0)
                witnesses[profile]["count"] += 1
        return list(witnesses.values())

    def verify_rows(self, issue, counts, retired=()):
        repairs, ports, touched = [], set(), 0
        groups = list(self.groups())
        require(len(issue["rows"]) == len(groups), "omitted generated query")
        for ordinal, ((sites, values), row) in enumerate(zip(groups, issue["rows"], strict=True), 1):
            q, created, withdrawn = self.rebound_query(values, sites, retired)
            status, path, support, steps, conflict = q
            repairs.extend(created)
            touched += len(sites)
            prior, = {int(self.current[i-1]) for i in sites}
            value = None
            if status == "known":
                t = values[support[0]]
                if t and t//256 != prior:
                    status = "inapplicable"
                else:
                    value = t % 256 if t else prior
            ports.update((a, b) for a, b, _ in path)
            proof = row["conditions"]
            if status == "known":
                coverage, self.lost_supports[ordinal] = self.validate_guards(proof, values, path, support, steps)
                counts["factored"] += int(coverage == "factored")
                if coverage not in ("complete", "factored"):
                    status, value = coverage, None
                counts["joint"] += int(any(len(key) > 1 for key in proof["keys"]))
                counts["alternatives"] += int(len(proof["keys"]) > 1)
                counts["deletions"] += sum(map(len, proof["witnesses"]))
                counts["missing"] += len(proof["missing"])
            else:
                require(proof is None, "published unknown read")
            expected = dict(sites=sites, id=digest([sites, 0, prior, value]), prior=prior, value=value,
                            status=status, path=path, support=[i+1 for i in support], conflict=conflict,
                            causes=[r["id"] for r in created], projection=self.projection(values, prior))
            if withdrawn:
                expected["withdrawn"] = withdrawn
            require({k: v for k, v in row.items() if k != "conditions"} == expected, "unbound generated reader")
            if expected["projection"]:
                for i in sites:
                    self.plain[i-1] = expected["projection"]["value"]
            counts[status] += 1
        phases = list(self.phases())
        require(repairs == issue["repairs"] and self.current.size-touched == issue["untouched"] and
                phases == issue["phases"], "wrong repair, member or phase")
        self.phase_obligations = (tuple(self.command), digest(phases))
        edges = []
        ports = sorted(ports)
        for i, p in enumerate(ports, 1):
            for j in range(1, i):
                a, b = self.column(p)[:-1], self.column(ports[j-1])[:-1]
                edges.append(dict(fine=i, coarse=j, forward=read_factor(a, b), reverse=read_factor(b, a)))
        require(issue["order"] == dict(ports=list(map(list, ports)), edges=edges), "unverified recovery order")
        counts["factors"] = sum(edge[d]["status"] == "factor" for edge in edges for d in ("forward", "reverse"))
        return repairs


def uses_and_failures(issue, sample, width):
    uses, failures = [], []
    for row in issue["rows"]:
        if row["status"] != "known":
            continue
        buckets = defaultdict(list)
        for i in row["sites"]:
            buckets[int(sample.windows[-1][i-1])].append(i)
        for actual, sites in sorted(buckets.items()):
            status = "supported" if row["value"] == actual else "refuted"
            trial = dict(expected=row["value"], actual=actual, members=points(width, sites))
            for k in row["causes"] or [row["id"]]:
                uses.append(dict(id=k, **trial, status=status, phase=0))
            if status == "refuted":
                failures.append(dict(id=row["id"], **trial, scope="endpoint",
                                     reason="split_members" if len(buckets) > 1 else "conflicting_output"))
    for row in issue["phases"]:
        for x, y in row["members"]:
            phase = row["phase"]
            actual = int(sample.windows[phase-1][y*width+x]) if phase <= len(sample.windows) else None
            status = "unknown" if actual is None else "supported" if actual == row["value"] else "refuted"
            trial = dict(id=row["id"], expected=row["value"], actual=actual, members=[[x, y]])
            uses.append(dict(**trial, status=status, phase=phase))
            if status == "refuted":
                failures.append(dict(**trial, scope="phase", reason="conflicting_output"))
    return uses, failures


def revisit(prefix, waiting, issue):
    trials, carry = [], []

    def accepts(path):
        return all(prefix.column((a, b))[-1] == v for a, b, v in path)

    for task in waiting:
        selected = [i for i in task["sites"] if prefix.current[i-1] == task["prior"]]
        left = sorted(set(task["sites"]).difference(selected))
        if left:
            carry.append(dict(task, sites=left))
        if selected:
            trials.append(dict(id=task["id"], source=task["source"], sites=selected, prior=task["prior"],
                               value=task["value"], full=accepts(task["path"]), reduced=accepts(task["short"]),
                               other=accepts(task["other"]), complete=not left, removed=task["removed"]))
    require(issue["trials"] == trials and not issue["dropped"], "lost or misaligned first revisit")
    return carry


def settle_trials(issue, sample, carry, failures, width, waiting, received):
    closed = []
    for t in issue["trials"]:
        full, reduced, other = (t["value"] if t[k] else t["prior"] for k in ("full", "reduced", "other"))
        actual = [int(sample.windows[-1][i-1]) for i in t["sites"]]
        lost = [i for i, v in zip(t["sites"], actual, strict=True) if v == full and v != reduced]
        if lost:
            scope = "generated-scope/" + digest([t["id"], issue["command"], lost])
            original = next(item for item in waiting if item["id"] == t["id"])
            notice = "generated-feedback/"+digest([scope, sample.event])
            received.append(dict(id=notice, source=t["source"], loss=sample.event, scope=scope, sites=lost,
                                 command=sample.command, prior=t["prior"], value=t["value"],
                                 short=original["short"], removed=original["removed"]))
            failures.append(dict(id=scope, expected=reduced, actual=full, members=points(width, lost),
                                 scope="reduced", reason="lost_guard"))
        closed.append(dict(id=t["id"], source=t["source"], sites=t["sites"], complete=t["complete"],
                           full=full, reduced=reduced, other=other, actual=actual, removed=t["removed"],
                           regressed=len(lost), improved=sum(v != full and v == reduced for v in actual)))
    for row in issue["rows"]:
        p = row["projection"]
        if p and all(sample.windows[-1][i-1] == p["value"] for i in row["sites"]):
            key = "generated-revisit/"+digest([sample.event, row["sites"], p])
            carry.append(dict(id=key, source=sample.event, sites=row["sites"], **p))
    return closed


def feedback_plan(prefix, pending):
    """Repair by the first *observed* difference between both unaltered inputs."""
    positions = {s.event: i for i, s in enumerate(prefix.samples)}
    process, use = [], []
    for notice, rule in pending:
        identity = notice["id"]
        loss = notice["loss"]
        if rule is None:
            i = positions[notice["source"]]
            j = positions[loss]
            require(i < j, "late feedback")
            for guard in notice["removed"]:
                a, b, expected = guard
                col = prefix.column((a, b))
                if col[i] == expected and col[j] not in (-1, expected):
                    process.append(dict(notice=identity, loss=loss, guard=guard,
                                        revision="generated-correction/"+digest([identity, guard])))
                    break
        elif notice["command"] == prefix.command:
            a, b, expected = rule["guard"]
            if (prefix.column((a, b))[-1] != expected and
                    all(prefix.column((a, b))[-1] == expected for a, b, expected in notice["short"]) and
                    all(prefix.current[k-1] == notice["prior"] for k in notice["sites"])):
                use.append(dict(notice=identity, loss=loss, revision=rule["revision"], processed=rule["processed"],
                                sites=notice["sites"], without=notice["value"], predicted=notice["prior"]))
    return dict(process=process, use=use)


def feedback_result(plan, pending, received, event, observed):
    processed, reused, queue = [], [], []
    if observed is not None:
        edits = {r["notice"]: r for r in plan["process"]}
        trials = {t["notice"]: t for t in plan["use"]}
        for notice, rule in pending:
            key = notice["id"]
            if key in trials:
                t = trials[key]
                actual = [int(observed[i-1]) for i in t["sites"]]
                reused.append(dict(t, event=event, actual=actual, improved=actual.count(t["predicted"]),
                                   regressed=actual.count(t["without"])))
                continue
            if key in edits:
                rule = dict(edits[key], processed=event)
                processed.append(rule)
            queue.append((notice, rule))
        queue.extend((m, None) for m in received)
    return dict(processed=processed, reused=reused, received=received, waiting=len(queue)), queue


class GeneratedReadAudit:
    def __init__(self, *, strict_regions=True, strict_projection=True, strict_availability=True):
        require(type(strict_availability) is bool, "invalid phase availability contract")
        self.strict_availability = strict_availability
        self.semantics = None
        require(type(strict_projection) is bool, "invalid phase projection contract")
        self.strict_projection = strict_projection
        require(type(strict_regions) is bool, "invalid ordered reading contract")
        self.strict_regions = strict_regions
        self.samples = []
        self.seen = set()
        self.waiting = []
        self.feedback = []
        self.availability = []
        self.registered = set()
        self.origin = {}
        self.profiles = set()
        self.predictions = None

    def examples(self, prefix, issue, result):
        """Keep one linked paid case per role and outcome, after verification."""
        for repair in result["repairs"]:
            self.origin[repair["id"]] = result["event"]
        current = {r["id"]: r for r in issue["repairs"]}
        if not current:
            return []
        positions = {s.event: i for i, s in enumerate(prefix.samples)}
        out = []
        for use in result["uses"]:
            key = use["id"]
            if key not in current or key not in self.origin:
                continue
            row = current[key]
            issued = self.origin[key]
            age, slot = row["added"]
            profile = ("paid", bool(age), (slot > 0) - (slot < 0), bool(row["old"]),
                       issued == result["event"], use["status"])
            if profile in self.profiles:
                continue
            self.profiles.add(profile)
            old = [[prefix.value(positions[e], p) for p in row["old"]] for e in row["conflict"]]
            require(old[0] == old[1] and -1 not in old[0] and row["values"][0] != row["values"][1]
                    and row["answers"][0] != row["answers"][1], "unproved construction")
            out.append(dict(program=row, issued=issued, old=old, use=use))
        return out

    def orders(self, prefix, issue):
        """Retain support columns for a representative of each observed preorder pair."""
        examples = []
        ports = issue["order"]["ports"]
        for edge in issue["order"]["edges"]:
            kinds = [edge[k]["status"] for k in ("forward", "reverse")]
            profile = ("order", *kinds)
            if profile in self.profiles:
                continue
            self.profiles.add(profile)
            a, b = [ports[edge[k]-1] for k in ("fine", "coarse")]
            columns = [list(prefix.column(tuple(p))[:-1]) for p in (a, b)]
            examples.append(dict(ports=[a, b], support=[s.event for s in prefix.samples],
                                 readings=columns, forward=edge["forward"], reverse=edge["reverse"]))
        return examples

    def reset(self):
        if self.semantics is not None:
            self.semantics.reset()
        self.samples.clear()
        self.predictions = None
        self.waiting.clear()
        self.feedback.clear()
        self.availability.clear()

    def verify(self, event, decision, check, prior, data, boundary, *, retired=(), before_search=None):
        self.predictions = None
        obligations = None
        if self.semantics is not None:
            obligations = self.semantics.check(event, decision, check, prior, data, boundary, retired=retired)
        before, ref = event["before_ref"], event["event_id"]
        require(ref not in self.seen and ref != before, "duplicate discovery receipt")
        self.seen.add(ref)
        issue, result = decision.get("generated_reads"), check.get("generated_reads")
        command = list(action(event["action"]))
        version = (decision.get("adjacent_effect") or {}).get("version", 0)
        excluded = not 1 <= command[0] <= 6 or "isolated_probe" in decision
        if excluded or issue is None:
            require(issue is None and result is None and "generated_read_version" not in decision and
                    (excluded or (not self.strict_regions and not self.strict_projection
                                  and not self.strict_availability and version < 57)),
                    "missing or prohibited generated read")
            # An isolated probe earns no use. Its actual, continuous public
            # action still belongs to the same trial archive.
            if boundary == "isolated_probe" and 1 <= command[0] <= 6:
                frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
                self.samples.append(original(event, command, frame.ravel(),
                                             [np.asarray(f, dtype=np.uint8).ravel() for f in data["frame"]]))
            else:
                self.reset()
            return None
        frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
        counts = Counter()
        require(issue["version"] == decision["generated_read_version"] == 1 and
                issue["before"] == before and issue["command"] == command and
                legal(command, frame, prior["available_actions"]) and issue["extent"] == list(frame.shape) and
                issue["image"] == sha256(frame.tobytes(order="F")).hexdigest() and
                issue["seal"] == digest({k: v for k, v in issue.items() if k != "seal"}), "misbound discovery ticket")
        if self.samples:
            require(self.samples[-1].event == before and np.array_equal(frame.ravel(), self.samples[-1].windows[-1]),
                    "disconnected trial history")
        # The independently validated operational domain may have lost a
        # source. Remove only the earlier prefix, never bridge the new gap.
        domain = decision.get("operational_domain") or {}
        if "events" in domain and not domain.get("stamp", {}).get("locked"):
            authorized = set(domain["events"])
            lost = max((j+1 for j, r in enumerate(self.samples) if r.event not in authorized), default=0)
            if lost:
                del self.samples[:lost]
                self.waiting.clear()
                self.feedback.clear()
                self.availability.clear()
        ids = [s.before for s in self.samples]+[before]
        require(issue["reads"] == ids and issue["anchor"] == ids[0] and
                issue["status"] == ("frozen" if self.samples else "no_samples"), "disconnected or late discovery evidence")
        counts[issue["status"]] += 1
        prefix = Prefix(self.samples, frame, command)
        repairs = prefix.verify_rows(issue, counts, retired)
        if before_search is not None:
            before_search(prefix, issue, decision.get("unified_search"), retired)
        carry = revisit(prefix, self.waiting, issue)
        predictions = prefix.predictions()
        impacts = prefix.impacts(issue)
        orders = self.orders(prefix, issue)
        announced = feedback_plan(prefix, self.feedback)
        require(announced == issue["feedback"], "changed correction or suppressed notice")
        region = audit_region(prefix, issue, retired, strict=self.strict_regions)
        read = audit_projection(prefix, issue, retired, strict=self.strict_projection)
        offered = audit_availability(prefix, issue, self.availability, retired, strict=self.strict_availability)
        requests = self.availability.copy()
        # The current response is not used before all predictions are reconstructed.
        active = boundary == "continuous"
        expected = dict(status="settled" if active else boundary, event=ref, source=issue["seal"],
                        repairs=[], uses=[], failures=[], omissions=[], candidates=[], trials=[], waiting=0, dropped=[])
        received = []
        phase_evidence = None
        if active:
            sample = original(event, command, frame.ravel(),
                              [np.asarray(f, dtype=np.uint8).ravel() for f in data["frame"]])
            expected["omissions"], expected["candidates"] = resulting(sample, prefix.width)
            phase_evidence = window_loss(sample, prefix.width)
            expected["uses"], expected["failures"] = uses_and_failures(issue, sample, prefix.width)
            expected["trials"] = settle_trials(issue, sample, carry, expected["failures"], prefix.width,
                                               self.waiting, received)
            expected["waiting"] = sum(len(t["sites"]) for t in carry)
            for r in repairs:
                if r["id"] not in self.registered:
                    self.registered.add(r["id"])
                    expected["repairs"].append(r)
            self.samples.append(sample)
            self.waiting = carry
        else:
            self.reset()
        expected["feedback"], self.feedback = feedback_result(
            announced, self.feedback, received, ref, sample.windows[-1] if active else None)
        if region is not None:
            outcome = settle_region(region, sample if active else None)
            expected["region"] = outcome
            counts["region_checked"] += 1
            counts["region_" + outcome["status"]] += 1
            if outcome["status"] in ("supported", "refuted"):
                option, = region["options"]
                counts["region_" + option["kind"]] += 1
                counts["region_new_edits"] += option["added"]
        if read is not None:
            credit = settle_projection(read, sample if active else None)
            expected["phase_projection"] = credit
            counts.update({"phase_projection_"+k: v for k, v in credit["counts"].items()})
            candidate = credit["cells"]["candidate"]
            counts["phase_projection_fixed"] += candidate["wrong_right"]
            counts["phase_projection_added"] += candidate["right_wrong"]
        if self.strict_availability:
            answer, self.availability = settle_availability(issue, requests, ref, sample if active else None, retired)
            if answer is not None:
                expected["phase_availability"] = answer
                counts.update(observation_received=len(answer["received"]), observation_dropped=len(answer["dropped"]),
                              observation_retired=len(answer["retired"]), observation_pending=answer["waiting"],
                              observation_reopened=sum(r["generation"] > 1 for r in answer["received"]))
                for u in answer["uses"]:
                    counts["observation_mode_"+u["mode"]] += 1
                    counts["observation_"+u["status"]] += 1
                    counts.update(observation_agreed=u["agreed"], observation_disagreed=u["disagreed"],
                                  observation_missed=u["missed"])
        self.predictions = predictions
        require(result and expected.keys() == result.keys(), "incomplete discovery receipt")
        for field, expected_value in expected.items():
            same = (digest(result[field]) == digest(expected_value)
                    if field in ("region", "phase_projection", "phase_availability") else result[field] == expected_value)
            require(same, "incorrect discovery " + field)
        counts.update(checked=1, settled=int(active), boundary=int(not active), waiting=result["waiting"])
        counts.update({k: len(result[k]) for k in ("uses", "failures", "repairs", "omissions", "candidates")})
        counts.update(u["status"] for u in result["uses"])
        counts.update(phase_uses=sum(u["phase"] > 0 for u in result["uses"]),
                      historical=sum(r["added"][0] > 0 for r in result["repairs"]),
                      pixel=sum(r["added"][1] > 0 for r in result["repairs"]),
                      command=sum(r["added"][1] == 0 for r in result["repairs"]),
                      revisits=sum(len(t["sites"]) for t in result["trials"]),
                      improved=sum(t["improved"] for t in result["trials"]),
                      regressed=sum(t["regressed"] for t in result["trials"]),
                      shortened=sum(bool(t["removed"]) for t in result["trials"]),
                      no_reply=sum(len(row["sites"]) for row in issue["rows"] if row["status"] != "known"))
        paid = {u["id"] for u in result["uses"]}
        counts["derived_uses"] = len(paid.intersection(self.registered))
        counts["reused"] = len(paid.intersection(self.registered) - {r["id"] for r in result["repairs"]})
        changes = [dict(id=r["id"], conflict=r["conflict"], added=r["added"], consumed=r["id"] in paid)
                   for r in result["repairs"]]
        feedback = expected["feedback"]
        counts.update(essential=sum(i["count"] for i in impacts if i["complete"] and i["replacement"] is None),
                      replaced=sum(i["count"] for i in impacts if i["complete"] and i["replacement"] is not None),
                      unmeasured=sum(i["count"] for i in impacts if not i["complete"]),
                      received=len(feedback["received"]), processed=len(feedback["processed"]),
                      used_again=len(feedback["reused"]), pending_feedback=feedback["waiting"],
                      revised_gain=sum(t["improved"] for t in feedback["reused"]),
                      revised_loss=sum(t["regressed"] for t in feedback["reused"]))
        report = dict(event=ref, before=before, seal=issue["seal"], status=result["status"], counts=dict(counts),
                      changes=changes, feedback=feedback, impacts=impacts, window_loss=phase_evidence,
                      registered=len(self.registered), examples=self.examples(prefix, issue, result), orders=orders)
        if obligations is not None:
            report["semantics"] = obligations
        if region is not None:
            report["region"] = dict(issue=region, settlement=outcome)
        if read is not None:
            report["phase_projection"] = credit
        if "phase_availability" in expected:
            report["phase_availability"] = dict(issue=offered, settlement=expected["phase_availability"])
        return report
