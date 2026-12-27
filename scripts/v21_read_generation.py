"""Replay the read generator actually used by the phase learner."""
from collections import Counter

from scripts.v21_effect_invention import PORTS, canonical, digest, require
from scripts.v21_generator_edits import compare, reconstruct, unpack, verify_admission, verify_derivation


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


METRICS = ("states", "calls", "created", "removed", "probes", "refused", "reads")


def compare_read_route(parent, route, traces, *, parent_budget=100000):
    """Withdraw the last approved edit and replay the same sequence of cuts.

    The evidence for a later cut is relevant only when the previous round
    selected the same ports. Parent and child each spend their own budget.
    A truncated comparison never earns credit for the unvisited suffix.
    """
    rules = unpack(parent)
    require(len(traces) == len(route["conflict"]) + 1, "Missing generation round")
    before, after = Counter(), Counter()
    cuts, rounds = [], []
    work, issued, complete = 0, 0, True
    for (q, limit, actual), witness in zip(traces, [*route["conflict"], None], strict=True):
        require(q["rows"] == cuts and actual["status"] == "solved"
                and actual["selected"] == (witness or route)["selected"] and limit == 100000 - issued,
                "Unbound read generation round")
        after.update({k: actual[k] for k in METRICS})
        overhead = 0 if witness is None else 6 + len(witness["cut"])
        issued += actual["states"] + overhead
        if complete:
            left = parent_budget - work
            old = reconstruct(q, rules, left) if left > 0 else None
            row = dict(question=digest(q), parent_limit=max(0, left), child_limit=limit,
                       status=old["status"] if old else "exhausted", child=digest(actual))
            if old:
                row.update(parent=digest(old), difference=compare(old, actual))
                before.update({k: old[k] for k in METRICS})
                work += old["states"] + overhead
            rounds.append(row)
            complete = bool(old and old["status"] == "solved")
        if witness is not None:
            cuts.append(witness["cut"])
    require(issued == route["work"], "Changed read generation charge")
    for bill in (before, after):
        bill["extensions"] = bill["created"] - bill["removed"]
    savings = None
    status = "incomplete"
    if complete:
        savings = {k: before[k] - after[k] for k in ("states", "extensions")}
        status = ("regressed" if min(savings.values()) < 0 else
                  "reduced" if min(savings.values()) > 0 else "partial" if max(savings.values()) > 0 else "equal")
    return dict(route=digest(route), status=status, rounds=rounds, parent=dict(before), child=dict(after),
                parent_work=work if complete else None, child_work=issued, savings=savings)


def actual_read_work(packet, pairs, traces, factorized):
    """Compare physical states, charging each arm's own (question, remaining budget) once."""
    incomplete = next((p for p in pairs if p["savings"] is None), None)
    if incomplete is not None:
        return dict(status="incomplete", savings=None, position=incomplete["position"])
    totals = {side: dict(rounds=0, states=0, extensions=0) for side in ("parent", "child")}
    owners = {side: set() for side in totals}
    first = None
    for pair, trace in zip(pairs, traces, strict=True):
        for step, (row, (_, _, solved)) in enumerate(zip(pair["rounds"], trace, strict=True), 1):
            difference = row["difference"]
            if first is None and difference["first"] is not None:
                first = dict(position=pair["position"], step=step, fork=difference["first"], query=row["question"])
            for side, meter in totals.items():
                key = (row["question"], row[side + "_limit"])
                if factorized and key in owners[side]:
                    continue
                owners[side].add(key)
                meter["rounds"] += 1
                meter["states"] += solved["states"] + (difference["states"] if side == "parent" else 0)
                meter["extensions"] += (solved["created"] - solved["removed"] +
                                        (difference["extensions"] if side == "parent" else 0))
    execution = packet.get("execution")
    bill = execution["executed"] if execution else packet["counters"]
    require(totals["child"]["states"] == bill["states"] and
            totals["child"]["extensions"] == bill["created"] - bill["removed"], "Detached read execution")
    savings = {k: totals["parent"][k] - totals["child"][k] for k in ("states", "extensions")}
    status = ("regressed" if min(savings.values()) < 0 else "reduced" if min(savings.values()) > 0 else
              "partial" if max(savings.values()) > 0 else "equal")
    return dict(status=status, savings=savings, first_change=first, **totals)


def compare_read_use(grants, grant, packet, routes, traces):
    # A grandchild is charged against its immediate parent. Removing an
    # entire lineage at once would also count the parent's own savings.
    prior = grant["prior"]
    by_id = {g["definition"]: g for g in grants}
    require(len(by_id) == len(grants) and by_id.get(grant["definition"]) == grant,
            "Missing or repeated read grant")
    parent = unedited() if prior is None else by_id[prior]["program"]
    require(parent["definition"] == grant["parent"] and packet["proof"] == grant["definition"]
            and packet["program"] == grant["program"]["definition"] and grant["through"] < packet["order"]
            and packet["scope"]["root"] not in grant["roots"], "Detached generation parent")
    pairs = [dict(position=i, **compare_read_route(parent, route, trace))
             for i, (route, trace) in enumerate(zip(routes, traces, strict=True), 1)]
    require(len(pairs) == packet["questions"] and
            all(sum(row["child"][k] for row in pairs) == packet["counters"][k] for k in METRICS),
            "Incomplete read generation attribution")
    return dict(event=packet["scope"]["events"][-1], root=packet["scope"]["root"], order=packet["order"],
                grant=grant["definition"], before=parent["definition"], after=packet["program"], pairs=pairs)


def read_comparison_report(grants, applications):
    published = []
    for grant in grants:
        published.append({k: grant[k] for k in ("definition", "prior", "parent", "proposal", "roots", "through",
                                                "training", "sources", "epoch")} | dict(child=grant["program"]["definition"]))
    pairs = [p for t in applications for p in t["pairs"]]
    matched = [p for p in pairs if p["savings"] is not None]
    totals = {side: {k: sum(p[side][k] for p in matched) for k in (*METRICS, "extensions")}
              for side in ("parent", "child")}
    return dict(publications=published, applications=applications, charged=len(pairs), compared=len(matched),
                outcomes=dict(Counter(p["status"] for p in pairs)), matched_costs=totals)


def read_cases(program, scope, order, routes, *, ports=PORTS, traces=None, execution=None):
    counts = Counter()
    examples = []
    seen = set()
    rules = unpack(program)
    base = question(ports)
    # One transaction, one program and one priced port layout. The
    # verifier still solves every occurrence, including the repeated ones.
    first, repeated, executed = {}, [], Counter()
    rounds = 0
    for route in routes:
        if traces is not None:
            traces.append([])
        cuts = []
        used = 0
        for w in [*route["conflict"], None]:
            limit = 100000 - used
            q = dict(base, rows=list(cuts))
            result = reconstruct(q, rules, limit)
            if execution is not None:
                rounds += 1
                owner = first.setdefault((limit, tuple(map(tuple, cuts))), rounds)
                if owner != rounds:
                    repeated.append([rounds, owner])
                else:
                    executed.update({k: result[k] for k in METRICS})
            if traces is not None:
                traces[-1].append((q, limit, result))
            for field in METRICS:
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
    if execution is not None:
        execution.update(version=1, rounds=rounds, reused=repeated, executed=dict(executed))
    return dict(counts), examples


def read_opportunity(examples):
    """Rebuild the opportunity test from parent forks, before opening any proposal."""
    from scripts.v21_generator_edits import evaluation, conclusion
    cost = dict(forks=0, selectors=0, aliases=0, exchanges=0, conclusions=0)
    for example in examples:
        q = example["q"]
        for index, fork in enumerate(example["trace"]["forks"], 1):
            cost["forks"] += 1
            active = fork["remaining"]
            if not active:
                continue
            chosen = set(fork["selected"])
            residual = [row for row in q["rows"] if chosen.isdisjoint(row)]
            order, compare_pair = evaluation(q, chosen, residual)
            bindings = {}
            for position in range(7):
                target = min(active, key=lambda i: order(i)[position])
                bindings.setdefault(target, []).append(position + 1)
            cost["selectors"] += 7
            cost["aliases"] += 7 - len(bindings)
            for y, selectors in sorted(bindings.items()):
                origin = dict(id=example["id"], fork=index, selectors=selectors)
                cost["conclusions"] += 1
                _, proof = conclusion(active, y, order, compare_pair, residual)
                if proof is not None:
                    return dict(cost, witness=dict(origin, kind="conclusion", proof=proof))
                for x in active:
                    if x != y:
                        cost["exchanges"] += 1
                        _, proof = compare_pair(x, y)
                        if proof is not None:
                            return dict(cost, witness=dict(origin, kind="exchange", proof=proof))
    return dict(cost, witness=None)


class ReadGenerationAudit:
    def __init__(self, *, compare_uses=False, factorized=False, opportunity=False):
        self.factorized = factorized
        self.opportunity = opportunity
        self.applications = [] if compare_uses else None
        self.order = 0
        self.events = set()
        self.last = None
        self.sources = {}
        self.pending = []
        self.edit = None
        self.grants = []
        self.stats = Counter()
        self.first = {}

    def choice(self, scope, invalid, *, reasons=None):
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
        for g in self.grants:
            if status not in ("available", "shared"):
                reason = status
            elif g["through"] >= self.order:
                reason = "not_yet"
            elif not lost.isdisjoint([g["definition"], g["program"]["definition"], g["proposal"], *g["roots"]]):
                reason = "withdrawn"
            elif g["prior"] not in usable:
                reason = "parent_unavailable"
            elif not set(g["roots"]).isdisjoint(shared):
                reason = "shared"
            else:
                usable.add(g["definition"])
                if grant is None or g["epoch"] > grant["epoch"]:
                    grant = g
                reason = "eligible"
            if reasons is not None:
                reasons[g["definition"]] = reason
        return grant, status, shared, sorted(lost)

    def review(self, scope, program, grant, examples, lost, result, opportunity):
        root = scope["root"]
        prior = grant["definition"] if grant else None
        if (any(self.sources[k]["proof"] != prior or k in lost for k in self.pending)
                or self.edit and self.edit["proposal"]["definition"] in lost):
            self.pending.clear()
            self.edit = None
        if opportunity is not None and opportunity["witness"] is None:
            return dict(status="no_opportunity")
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
        reasons = {} if self.applications is not None else None
        grant, status, shared, withdrawn = self.choice(scope, invalid, reasons=reasons)
        program = grant["program"] if grant else unedited()
        traces = [] if self.applications is not None and grant and routes else None
        execution = {} if self.factorized or "execution" in packet else None
        counts, examples = read_cases(program, scope, self.order, routes, ports=ports, traces=traces, execution=execution)
        opportunity = None
        if status != "available":
            examples = []
            decision = dict(status=status)
        elif not examples:
            decision = dict(status="no_witness")
        else:
            if self.opportunity:
                opportunity = read_opportunity(examples)
            decision = self.review(scope, program, grant, examples, withdrawn,
                                   packet["decision"].get("result"), opportunity)
        expected = dict(version=1, scope=scope, order=self.order, program=program["definition"],
                        proof=grant["definition"] if grant else None, epoch=grant["epoch"] if grant else 0,
                        shared=shared, withdrawn=withdrawn, questions=len(routes), counters=counts,
                        sources=[e["id"] for e in examples], decision=decision)
        if opportunity is not None:
            expected["opportunity"] = opportunity
        if execution and execution["reused"]:
            expected["execution"] = execution
        require(canonical(expected) == canonical(packet), "Changed generation authority, identity, costs or use")
        if opportunity is not None:
            self.stats.update({"opportunity_" + k: v for k, v in opportunity.items() if k != "witness"})
            self.stats.update(opportunity_roots=int(opportunity["witness"] is not None))
        if self.factorized:
            self.stats.update(read_rounds=execution["rounds"], reused_rounds=len(execution["reused"]))
            self.stats.update({"executed_"+k: v for k, v in execution["executed"].items()})
        work = None
        if traces is not None:
            application = compare_read_use(self.grants, grant, expected, routes, traces)
            self.applications.append(application)
            work = actual_read_work(expected, application["pairs"], traces, execution is not None)
        if reasons is not None:
            selected = expected["proof"]
            for identifier, reason in reasons.items():
                if reason == "eligible":
                    reasons[identifier] = ("no_question" if not routes else
                                           "used" if identifier == selected else "lower_priority")
            publication = self.grants[-1]["definition"] if decision["status"] == "verified" else None
            self.last = dict(event=event, order=self.order, before=scope["prior"][-1], root=scope["root"],
                             program=expected["program"],
                             proof=selected, parent=grant["parent"] if grant else None, reasons=reasons,
                             status=decision["status"], publication=publication, withdrawn=withdrawn,
                             roots=self.grants[-1]["roots"] if publication else [],
                             opportunity=opportunity, questions=len(routes), work=work)
        self.stats.update(counts)
        self.stats.update(transactions=1, questions=len(routes), roots=int(bool(examples)), examples=len(examples),
                          uses=len(routes) if grant else 0)
        self.stats[decision["status"]] += 1
        self.first.setdefault(decision["status"], event)
        if grant and routes:
            self.first.setdefault("used", event)
            if counts["removed"]:
                self.first.setdefault("changed", event)

    def comparisons(self):
        require(self.applications is not None, "Missing generation comparisons")
        result = read_comparison_report(self.grants, self.applications)
        require(result["charged"] == self.stats["uses"], "Unmatched generator use")
        return result

    def report(self):
        return dict(counts=dict(self.stats), first=dict(self.first), grants=[g["definition"] for g in self.grants])
