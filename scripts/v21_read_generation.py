"""Replay the read generator actually used by the phase learner."""
from collections import Counter

from scripts.v21_effect_invention import PORTS, canonical, digest, require
from scripts.v21_generator_edits import reconstruct, unpack, verify_admission, verify_derivation


def unedited():
    data = dict(version=1, nodes=[dict(op="input", sort="residual", args=[], value=0),
                                  dict(op="pivot", sort="ports", args=[1], value=0),
                                  dict(op="expand", sort="children", args=[2], value=0)])
    return dict(data, definition=digest(data))


def question(ports):
    prices = {}
    positions = {}
    resources = []
    for port in ports:
        keys = set()
        for name, price in port["inputs"]:
            require(prices.setdefault(name, price) == price, "Unstable input cost")
            keys.add(positions.setdefault(name, len(positions) + 1))
        resources.append(sorted(keys))
    return dict(rows=[], resources=resources, costs=[p["cost"] for p in ports], prices=list(prices.values()))


def source_scope(rows, groups):
    events = [pair["event"] for pair in rows]
    prior = [pair["before"] for pair in rows]
    support = set(events + prior)
    support.update(groups[e] for e in events + prior if groups.get(e))
    data = dict(events=events, prior=prior, support=sorted(support), known=all(groups.get(e) for e in events))
    return dict(data, root=digest(data))


def read_cases(program, scope, order, routes, *, ports=PORTS):
    counts = Counter()
    examples = []
    seen = set()
    rules = unpack(program)
    base = question(ports)
    for route in routes:
        cuts = []
        used = 0
        for w in [*route["conflict"], None]:
            limit = 100000 - used
            q = dict(base, rows=list(cuts))
            result = reconstruct(q, rules, limit)
            for field in ("states", "calls", "created", "removed", "probes", "refused", "reads"):
                counts[field] += result[field]
            used += result["states"]
            require(result["status"] == "solved" and result["selected"] == (w or route)["selected"],
                    "Changed generated read choice")
            if w is not None:
                # Independent two-binding conflict, omission proof, one-cut
                # cover and successful assignment belong to discover_section.
                used += 6 + len(w["cut"])
                cuts.append(w["cut"])
        require(used == route["work"], "Incorrect phase synthesis work")
        key = digest(q)
        if cuts and key not in seen:
            seen.add(key)
            item = dict(parent=program["definition"], q=q, root=scope["root"], order=order, limit=limit, trace=result)
            examples.append(dict(item, id=digest(item)))
    return dict(counts), examples


class ReadGenerationAudit:
    def __init__(self):
        self.order = 0
        self.events = set()
        self.sources = {}
        self.pending = []
        self.edit = None
        self.grants = []
        self.stats = Counter()
        self.first = {}

    def choice(self, scope, invalid):
        support = set(scope["support"])
        lost, shared = set(), []
        for root, sample in self.sources.items():
            if not support.isdisjoint(sample["support"]):
                shared.append(root)
            if not invalid.isdisjoint(sample["support"] + sample["ids"] + [root]):
                lost.add(root)
        if self.edit and self.edit["proposal"]["definition"] in invalid:
            lost.add(self.edit["proposal"]["definition"])
        for g in self.grants:
            lost.update(invalid.intersection((g["definition"], g["proposal"], g["program"]["definition"])))
        status = "available"
        if not scope["known"]:
            status = "unconfirmed"
        elif not invalid.isdisjoint(support) or scope["root"] in invalid:
            status = "withdrawn"
        elif shared:
            status = "shared"
        usable = {None}
        grant = None
        if status in ("available", "shared"):
            for g in self.grants:
                if (g["prior"] not in usable or g["through"] >= self.order or
                        not lost.isdisjoint([g["definition"], g["program"]["definition"], g["proposal"], *g["roots"]])
                        or not set(g["roots"]).isdisjoint(shared)):
                    continue
                usable.add(g["definition"])
                if grant is None or g["epoch"] > grant["epoch"]:
                    grant = g
        return grant, status, shared, sorted(lost)

    def review(self, scope, program, grant, examples, lost, result):
        root = scope["root"]
        prior = grant["definition"] if grant else None
        if (any(self.sources[k]["proof"] != prior or k in lost for k in self.pending)
                or self.edit and self.edit["proposal"]["definition"] in lost):
            self.pending.clear()
            self.edit = None
        self.sources[root] = dict(proof=prior, support=scope["support"], ids=[e["id"] for e in examples], body=examples)
        self.pending.append(root)
        stage = len(self.pending)
        if stage in (1, 3):
            return dict(status="first_training" if stage == 1 else "first_validation")
        training = [e for k in self.pending[:2] for e in self.sources[k]["body"]]
        if stage == 2:
            require(result["work"]["language"] == "open", "Changed read edit language")
            verify_derivation(program, result, training)
            if result["status"] == "candidate" and len(result["proposal"]["support"]) >= 2:
                self.edit = result
                return dict(status="proposed", result=result)
            self.pending.clear()
            return dict(status="not_proposed", result=result)
        require(stage == 4 and self.edit, "Validation without an earlier edit")
        validation = [e for k in self.pending[2:] for e in self.sources[k]["body"]]
        state = dict(edit=self.edit, program=program, grant=grant, training=training)
        verify_admission(state, result, validation)
        if result["status"] == "verified":
            self.grants.append(state["grant"])
        self.pending.clear()
        self.edit = None
        return dict(status=result["status"], result=result)

    def verify(self, packet, rows, groups, routes, *, invalid=frozenset(), ports=PORTS):
        scope = source_scope(rows, groups)
        event = scope["events"][-1]
        require(event not in self.events, "Duplicate generation transaction")
        self.events.add(event)
        self.order += 1
        grant, status, shared, withdrawn = self.choice(scope, invalid)
        program = grant["program"] if grant else unedited()
        counts, examples = read_cases(program, scope, self.order, routes, ports=ports)
        if status != "available":
            examples = []
            decision = dict(status=status)
        elif not examples:
            decision = dict(status="no_witness")
        else:
            decision = self.review(scope, program, grant, examples, withdrawn, packet["decision"].get("result"))
        expected = dict(version=1, scope=scope, order=self.order, program=program["definition"],
                        proof=grant["definition"] if grant else None, epoch=grant["epoch"] if grant else 0,
                        shared=shared, withdrawn=withdrawn, questions=len(routes), counters=counts,
                        sources=[e["id"] for e in examples], decision=decision)
        require(canonical(expected) == canonical(packet), "Changed generation authority, identity, costs or use")
        self.stats.update(counts)
        self.stats.update(transactions=1, questions=len(routes), roots=int(bool(examples)), examples=len(examples),
                          uses=len(routes) if grant else 0)
        self.stats[decision["status"]] += 1
        self.first.setdefault(decision["status"], event)
        if grant and routes:
            self.first.setdefault("used", event)
            if counts["removed"]:
                self.first.setdefault("changed", event)

    def report(self):
        return dict(counts=dict(self.stats), first=dict(self.first), grants=[g["definition"] for g in self.grants])
