"""Track each original, complete common action into its first changed context.

This observer never proposes a binding or an action. A matching site, a
shared colour, or a correct endpoint cannot establish identity or causation.
"""
from collections import Counter, defaultdict
from hashlib import sha256

import numpy as np

from scripts.v22_generated_reads import resulting
from scripts.v22_operational import digest, require


def evidence(step, seal, sample, candidates, width):
    """The observed ordered changes, including returns, alone determine the old grouping."""
    require(resulting(sample, width)[1] == candidates, "changed original transformation or membership")
    out = []
    for ordinal, candidate in enumerate(candidates, 1):
        body = dict(ordinal=ordinal, step=step, seal=seal, event=sample.event, before=sample.before,
                    command=sample.command, sites=[y*width+x+1 for x, y in candidate["members"]],
                    word=candidate["word"])
        out.append(dict(body, id=digest(body)))
    return out


def rank(prefix, old, samples=None):
    if prefix.command != old["command"]:
        return "no_command"
    prior = old["word"][0][1]
    if any(prefix.current[k-1] != prior for k in old["sites"]):
        return "wrong_prior"
    samples = samples or {s.event: s for s in prefix.samples}
    require(old["event"] in samples, "unavailable source candidate")
    return "same_frame" if np.array_equal(samples[old["event"]].prior, prefix.current) else "eligible"


class Roles:
    """Index the actual, already-issued uses once, only for a matching command."""
    def __init__(self, prefix, issue, cuts):
        self.prefix, self.issue = prefix, issue
        self.samples = {s.event: s for s in prefix.samples}
        self.indices = {s.event: i for i, s in enumerate(prefix.samples, 1)}
        self.terminal = {i: r for r in issue["rows"] for i in r["sites"]}
        self.cuts = cuts
        self.phases = {}
        for r in issue["phases"]:
            for x, y in r["members"]:
                idx = (y*prefix.width+x+1, r["phase"])
                require(idx not in self.phases, "duplicate issued phase")
                self.phases[idx] = r

    def bind(self, old):
        issue = self.issue
        prefix = self.prefix
        require(rank(prefix, old, self.samples) == "eligible" and
                old["id"] == digest({k: v for k, v in old.items() if k != "id"}) and
                issue["command"] == prefix.command and issue["before"] == prefix.samples[-1].event,
                "changed original membership or current question")
        source = self.samples[old["event"]]
        sites, word = old["sites"], old["word"]
        group = set(sites)
        path = tuple(map(tuple, word))
        require(source.command == prefix.command and source.before == old["before"] and
                sites == sorted(k for k, v in source.words.items() if v == path), "incomplete source group")
        outside = int(np.argmax(source.prior != prefix.current))
        require(outside+1 not in group and source.prior[outside] != prefix.current[outside],
                "repeated the same context")
        predicted = []
        parts = {}
        roles, external, phases = [], [], []
        source_bound = True
        stop = word[-1][2]
        for k in sites:
            r = self.terminal.get(k)
            if not r or r["status"] != "known":
                predicted.append(None)
                roles.append(None)
                source_bound = False
            else:
                predicted.append(r["value"])
                roles.append(r["id"])
                source_bound &= self.indices[source.event] in r["support"] and r["value"] == stop
                parts[r["id"]] = r
            for t, _, target in word:
                if target == stop:
                    continue
                p = self.phases.get((k, t))
                if p:
                    phases.append(dict(site=k, t=t, target=target, role=p["id"], value=p["value"],
                                       linked=source.event in p["sources"]))
        for key, row in parts.items():
            if self.indices[source.event] not in row["support"]:
                continue
            for cut in self.cuts.get(key, ()):
                lag, site, value = cut["test"]
                if cut["key"] != 1 or lag or site <= 0 or site in group:
                    continue
                other = prefix.samples[cut["witness"]-1]
                require(source.prior[site-1] == prefix.current[site-1] == value != cut["observed"] ==
                        other.prior[site-1], "changed external requirement")
                external.append(dict(role=key, test=cut["test"], status=cut["status"], loss=cut["loss"],
                                     opposing=other.event, observed=cut["observed"]))
        plan = dict(source=old, before=issue["before"], seal=issue["seal"], roles=roles, predicted=predicted,
                    source_bound=bool(source_bound), external=external, phases=phases,
                    outside=[outside+1, int(source.prior[outside]), int(prefix.current[outside])],
                    image=sha256(prefix.current.tobytes()).hexdigest())
        return dict(plan, claim=digest(plan))


def bind(prefix, old, issue, cuts):
    return Roles(prefix, issue, cuts).bind(old)


def swap_test(sites, answers, actual):
    """An exchange of two same-prior roles must change what the actual reader got right."""
    first = None
    for i, (value, observed) in enumerate(zip(answers, actual, strict=True)):
        if value != observed:
            continue
        if first is None:
            first = i
        elif answers[first] != value:
            return dict(sites=[sites[first], sites[i]], expected=[answers[first], value],
                        actual=[actual[first], observed], swapped=[value, answers[first]])
    return None


def observe(plan, sample):
    require(plan["claim"] == digest({k: v for k, v in plan.items() if k != "claim"}), "changed pre-action plan")
    old = plan["source"]
    if sample is None:
        return dict(terminal="boundary", process="boundary", source_bound=plan["source_bound"])
    require(sample.before == plan["before"] and sample.event not in (sample.before, old["event"]) and
            sample.command == old["command"] and sha256(sample.prior.tobytes()).hexdigest() == plan["image"],
            "different response to an observed candidate")
    sites = old["sites"]
    word = tuple(map(tuple, old["word"]))
    stop = word[-1][2]
    actual = [int(sample.windows[-1][k-1]) for k in sites]
    predicted = plan["predicted"]
    produced = [i for i, v in enumerate(predicted) if v is not None]
    errors = [i for i in produced if actual[i] != predicted[i]]
    complete = len(produced) == len(sites)
    wrong = len(errors) if complete else None
    uniform = len(sites)-max(Counter(actual).values())
    terminal = ("none" if not produced else "partial" if not complete else
                "refuted" if errors else "supported")
    process = ("short" if len(sample.windows) < word[-1][0] else
               "same" if all(sample.words.get(k) == word for k in sites) else
               "terminal_only" if all(v == stop for v in actual) else
               "split" if uniform else "uniform_other")
    phases = Counter()
    for r in plan["phases"]:
        t, site = r["t"], r["site"]
        same = r["linked"] and r["value"] == r["target"]
        label = "linked" if same else "different"
        state = ("unknown" if t > len(sample.windows) else
                 "supported" if sample.windows[t-1][site-1] == r["value"] else "refuted")
        phases[label+"."+state] += 1
    return dict(terminal=terminal, process=process, source_bound=plan["source_bound"],
                actual=actual, wrong=wrong, uniform=uniform, members=len(sites), issued=len(produced),
                signed_errors=len(errors), old_wrong=sum(v != stop for v in actual), phases=phases,
                beats_uniform=complete and wrong < uniform,
                omit=sites[errors[0]] if complete and len(errors) == 1 else None,
                swap=swap_test(sites, predicted, actual) if complete else None)


class Future:
    """First full changed context only, even if the old reader then has no answer."""
    order = ("no_command", "wrong_prior", "same_frame", "eligible")

    def __init__(self):
        self.waiting = defaultdict(list)
        self.counts = Counter()

    def remember(self, candidates):
        for old in candidates:
            self.counts["candidates"] += 1
            self.waiting[tuple(old["command"])].append((old, 0))

    def expire(self, cause):
        for rows in self.waiting.values():
            for _, seen in rows:
                self.counts[cause+"."+self.order[seen]] += 1
        self.waiting.clear()

    def prepare(self, prefix, issue, cuts):
        key = tuple(prefix.command)
        if key not in self.waiting:
            return []
        plans, later = [], []
        roles = Roles(prefix, issue, cuts)
        for old, seen in self.waiting[key]:
            state = rank(prefix, old, roles.samples)
            if state == "eligible":
                plans.append(roles.bind(old))
                self.counts["eligible"] += 1
            else:
                later.append((old, max(seen, self.order.index(state))))
        self.waiting[key] = later
        return plans

    def finish(self):
        self.expire("pending")
        require(2*self.counts["candidates"] == sum(self.counts.values()), "lost object continuation")
        return self.counts


class Unknown:
    """Follow unresolved phase claims without giving an absent frame a label."""
    def __init__(self):
        self.waiting = defaultdict(list)
        self.counts = Counter()

    def remember(self, step, issue, sample, width):
        pending = []
        for row in issue["phases"]:
            if row["phase"] <= len(sample.windows):
                continue
            sites = [y*width+x+1 for x, y in row["members"]]
            old = dict(event=sample.event, before=sample.before, step=step, seal=issue["seal"],
                       command=sample.command, windows=len(sample.windows), sites=sites,
                       **{k: row[k] for k in ("id", "phase", "prior", "value", "sources")})
            self.counts.update(missing=1, unknown_members=len(sites))
            self.waiting[tuple(sample.command)].append(old)
            pending.append(old)
        return pending

    def prepare(self, prefix, issue):
        key = tuple(prefix.command)
        if not self.waiting.get(key):
            return []
        index = {(row["phase"], y*prefix.width+x+1): row for row in issue["phases"] for x, y in row["members"]}
        prior = {s.event: s for s in prefix.samples}
        plans, later = [], []
        for old in self.waiting[key]:
            event, t, sites = old["event"], old["phase"], old["sites"]
            require(event in prior and prior[event].command == issue["command"] == old["command"] and
                    len(prior[event].windows) == old["windows"] < t and
                    prefix.samples[-1].event == issue["before"], "changed missing phase or prefix")
            if any(prefix.current[k-1] != old["prior"] for k in sites):
                later.append(old)
                continue
            readers = [index.get((t, k)) for k in sites]
            require(all(event not in row["sources"] for row in readers if row),
                    "missing phase served as a label")
            status = ("absent" if not any(readers) else "partial" if not all(readers) else
                      "same" if all(row["id"] == old["id"] for row in readers) else "rebound")
            plan = dict(source=old, status=status, before=issue["before"], seal=issue["seal"],
                        roles=[r and r["id"] for r in readers], predicted=[r and r["value"] for r in readers],
                        image=sha256(prefix.current.tobytes()).hexdigest())
            plans.append(dict(plan, claim=digest(plan)))
        self.waiting[key] = later
        self.counts["returned"] += len(plans)
        return plans

    @staticmethod
    def close(plan, sample):
        require(plan["claim"] == digest({k: v for k, v in plan.items() if k != "claim"}), "changed phase inquiry")
        old = plan["source"]
        if sample is None:
            return dict(state="boundary")
        require(sample.before == plan["before"] and sample.event not in (sample.before, old["event"]) and
                sample.command == old["command"] and sha256(sample.prior.tobytes()).hexdigest() == plan["image"],
                "different phase payment")
        if old["phase"] > len(sample.windows):
            return dict(state="unknown")
        actual = [int(sample.windows[old["phase"]-1][i-1]) for i in old["sites"]]
        issued = [(v, a) for v, a in zip(plan["predicted"], actual, strict=True) if v is not None]
        missed = sum(v != a for v, a in issued)
        state = ("no_answer" if not issued else "partial" if len(issued) < len(actual) else
                 "refuted" if missed else "supported")
        return dict(state=state, actual=actual, issued=len(issued), errors=missed,
                    old_value_misses=sum(v != old["value"] for v in actual))

    def expire(self, cause):
        self.counts[cause] += sum(map(len, self.waiting.values()))
        self.waiting.clear()

    def finish(self):
        self.expire("pending")
        require(sum(v for k, v in self.counts.items() if k not in ("missing", "unknown_members")) ==
                self.counts["missing"], "unknown request lost")
        return self.counts
