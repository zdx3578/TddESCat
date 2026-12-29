"""从公开原件重建有限定义、读取范围与两份结算，不调用 Julia 或 GAP。"""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import product
from hashlib import sha256

from scripts.v22_operational import action, digest, require


def pattern(row):
    atoms = {}
    return tuple(atoms.setdefault(v, len(atoms)) for v in row)


# Order on the five orbits and the basis follow the external interface.
DOMAIN = sorted({pattern(p) for p in product(range(3), repeat=3)})
SIGNATURE = dict(sizes=[2, 16], inputs=[2]*3, outputs=[1]*3,
                 operations=[[1, 2, 2, 1], [2, 1, 0, 1, 1, 0], [3, 1, 1, 1, 0, 0, 0, 1]],
                 available=[0, 0, 1], phase=1)
QUESTION = digest(dict(scope="public/final-frame/point", phase=1, outputs=[1]*3,
                       inputs={k: SIGNATURE[k] for k in ("inputs", "sizes", "operations", "available")}))
CALLERS = (("relative", [1, 2]), ("joint", [3]))


def adjudicate(a, b, r):
    return (int(a == r and b != r), int(b == r and a != r), int(a != r and b != r))


@lru_cache(maxsize=32)
def executable(observed):
    # Construct independent Boolean truth sets, then retain only the
    # ancestors of the first representative of each supported result.
    nodes = [(0, i+1, 0, 2) for i in range(3)]
    patterns = {}
    universe = frozenset(range(len(DOMAIN)))

    def record(vals, op, a, b):
        if vals not in patterns:
            nodes.append((op, a, b, 1))
            patterns[vals] = len(nodes)

    for a in range(3):
        for b in range(a+1):
            record(frozenset(i for i, r in enumerate(DOMAIN) if r[a] == r[b]), 1, a+1, b+1)
    i = 0
    while i < len(patterns):
        masks = list(patterns)
        x = masks[i]
        record(universe-x, 2, patterns[x], 0)
        for y in masks[:i+1]:
            record(x & y, 3, patterns[x], patterns[y])
        i += 1
    require(len(patterns) == 2**len(DOMAIN), "open finite basis")
    roots = [next(n for mask, n in patterns.items()
                  if all((j-1 in mask) == bool(adjudicate(*DOMAIN[j-1])[port]) for j in observed))
             for port in range(3)]
    used = set(roots)
    for j in range(len(nodes), 0, -1):
        op, a, b, _ = nodes[j-1]
        if j in used and op:
            used.add(a)
            if b:
                used.add(b)
    ordered = sorted(used)
    renumber = {prior: j for j, prior in enumerate(ordered, 1)}
    renumber[0] = 0
    code = []
    for j in ordered:
        op, a, b, t = nodes[j-1]
        code.append([op, renumber[a] if op else a, renumber[b], t])
    program = dict(sig=SIGNATURE, language=dict(nominal=[2], required=[1, 2]), domain=list(map(list, DOMAIN)),
                   observed=list(observed), code=code, roots=[renumber[r] for r in roots])
    return program, digest([QUESTION, program])


def plan_for(pair, seen):
    groups = []
    needed = [0, 0]
    for key, weight in sorted(Counter(pattern(p) for p in zip(*pair, strict=True)).items()):
        rules = []
        fibres = [(i, adjudicate(*p)) for i, p in enumerate(DOMAIN, 1) if p[:2] == key]
        for i, (_, ports) in enumerate(CALLERS):
            constant, witnesses = None, []
            if any(j not in seen for j, _ in fibres):
                status = "partial"
            else:
                items = [(j, [v[p-1] for p in ports]) for j, v in fibres]
                conflict = next((j for j, v in items if v != items[0][1]), None)
                if conflict is None:
                    status, constant = "constant", items[0][1]
                else:
                    status = "read"
                    witnesses.append([3, items[0][0], conflict])
            if constant is None:
                needed[i] += weight
            rules.append(dict(status=status, constant=constant, needed=[3] if constant is None else [],
                              witnesses=witnesses))
        groups.append(dict(key=list(key), weights=weight, plans=rules))
    return dict(groups=groups, needed=needed)


def applications(decision):
    issue = decision.get("capability")
    if decision.get("scoped_use_version") != 6:
        require("capability" not in decision, "unversioned finite capability")
        return []
    require(("capability" in decision) == ("generated_reads" in decision), "missing or unsolicited finite call")
    if issue is None:
        return []
    before, cmd = decision["before_ref"], list(action(decision["action"]))
    require(issue["seal"] == digest({k: v for k, v in issue.items() if k != "seal"})
            and issue["before"] == before and issue["command"] == cmd, "foreign finite dispatch")
    proof = issue["proof"]
    name = proof["definition"]
    require(proof["question"] == QUESTION, "wrong finite interface")
    if name is None:
        require(proof["program"] is None and issue["selected"] is None, "unlearned finite answer")
        return []
    require(name == digest([QUESTION, proof["program"]]), "changed finite program")
    rows = []
    for slot, (reader, ports) in enumerate(CALLERS, 1):
        binding = digest([before, cmd, [issue["seal"], ports]])
        uid = digest([QUESTION, name, binding, reader, "settlement"])
        rows.append(dict(id=uid, question=QUESTION, definition=name, binding=binding,
                         reader=reader, role="settlement", slot=slot))
    return rows


def payment(row, decision, check, event):
    result = check["capability"]
    slot = row["slot"]-1
    require(result["seal"] == decision["capability"]["seal"] and result["event"] == event["event_id"]
            and result["before"] == event["before_ref"] and result["definition"] == row["definition"]
            and len(result["uses"]) == len(CALLERS), "wrong finite payment")
    use = result["uses"][slot]
    status = "supported" if use["answer"] is not None and use["answer"]["missing"] == 0 else "unreadable"
    require(use["id"] == row["id"] and use["reader"] == row["reader"] and use["status"] == status,
            "substituted finite consumer")
    return status


def surface(state):
    return [int(v) for row in state["frame"][-1] for v in row]


class FiniteAudit:
    """Each ledger owns an empty library. Only earlier comparable receipts can license a definition."""
    def __init__(self):
        self.closed = {}
        self.paths = defaultdict(set)
        self.evidence = []
        self.support = None
        self.name = None

    def proof(self):
        observed = tuple(sorted(self.paths))
        program, name = executable(observed) if observed else (None, None)
        sources = sorted({r for paths in self.paths.values() for r in min(paths)})
        require(name == self.name, "finite proof changed without evidence")
        return dict(question=QUESTION, program=program, definition=name, support=self.support, sources=sources,
                    alternatives=[len(self.paths[k]) for k in observed])

    def verify(self, event, decision, check, prior, data, boundary, forecasts):
        if decision.get("scoped_use_version") != 6 or forecasts is None:
            require("capability" not in decision and "capability" not in check, "unissued finite capability")
            return
        before, ref = event["before_ref"], event["event_id"]
        require(ref != before and ref not in self.closed, "duplicate finite payment")
        reads = decision["generated_reads"]["reads"]
        require(reads and reads[-1] == before and len(set(reads)) == len(reads) and ref not in reads,
                "cyclic finite observation")
        balance = sum(self.closed.get(e, 0) for e in reads)
        proof = self.proof()
        name = proof["definition"]
        selected = (1 if balance > 0 else 2) if name else None
        first = surface(prior)
        forecasts = [list(map(int, p)) for p in forecasts]
        edits = [[[i, y] for i, (x, y) in enumerate(zip(first, p, strict=True), 1) if x != y] for p in forecasts]
        plan = plan_for(forecasts, self.paths) if name else dict(groups=[], needed=[0, 0])
        expected = dict(before=before, command=list(action(event["action"])), at=event["sequence"],
                        proof=proof, reads=reads, edits=edits, balance=balance, selected=selected, plan=plan)
        expected["seal"] = digest(expected)
        require(digest(decision["capability"]) == digest(expected), "substituted finite definition, prefix or read plan")
        callers = applications(decision)
        actual_calls = decision["scoped_uses"]["applications"]
        require([r for r in actual_calls if r["reader"] in ("relative", "joint")] == callers,
                "lost a finite reader or duplicate charge")
        allowed = boundary == "continuous"
        status = ("settled" if name else "learning") if allowed else "boundary"
        delta = 0
        revision = values = errors = None
        uses = []
        if allowed:
            actual = surface(data)
            counts = Counter(zip(*forecasts, actual, strict=True))
            costs = [sum(x != y for x, y in zip(f, actual, strict=True)) for f in forecasts]
            errors = costs + [costs[selected-1] if selected else None]
            shapes = Counter()
            for triple, n in counts.items():
                shapes[DOMAIN.index(pattern(triple))+1] += n
            if name:
                unseen = sum(n for k, n in shapes.items() if k not in self.paths)
                outputs = [sum(adjudicate(*DOMAIN[k-1])[j]*n for k, n in shapes.items() if k in self.paths)
                           for j in range(3)]
                values = dict(totals=outputs, open=[unseen]*2, evaluations=len(shapes))
                if unseen:
                    status = "partial"
                else:
                    delta = costs[1]-costs[0]
                    require(delta == outputs[0]-outputs[1], "finite selection lost a position")
            self.evidence.append(ref)
            for k in shapes:
                self.paths[k].add((before, ref))
            _, self.name = executable(tuple(sorted(self.paths)))
            changed = name != self.name
            if changed:
                self.support = "capability-proof/"+digest([self.name, self.evidence])
            release = ("complete" if len(self.paths) == len(DOMAIN) else "partial") if changed else "reused"
            revision = dict(status=release, definition=self.name, shapes=len(counts), positions=len(first))
        for i, call in enumerate(callers):
            answer = None
            if allowed:
                answer = dict(counts=[values["totals"][k-1] for k in CALLERS[i][1]], missing=values["open"][i])
            uses.append(dict(reader=call["reader"], id=call["id"], answer=answer,
                             status="supported" if answer and not answer["missing"] else "unreadable"))
        # Even a new colour in the same equality orbit changes the paid
        # occurrence. Hash every window in the original column order.
        image = digest([[[len(f), len(f[0])], sha256(bytes(v for col in zip(*f, strict=True)
                                                           for v in col)).hexdigest()] for f in data["frame"]])
        result = dict(event=ref, before=before, seal=expected["seal"], image=image, status=status, definition=name,
                      uses=uses, values=values, errors=errors, delta=delta, revision=revision)
        require(digest(result) == digest(check["capability"]), "incorrect finite settlement or later revision")
        settled = check["scoped_settlement"]["applications"]
        require([r for r in settled if r["use"] in {u["id"] for u in uses}] ==
                [dict(use=u["id"], status=u["status"]) for u in uses], "unpaid finite consumer")
        self.closed[ref] = delta
        return dict(event=ref, before=before, sources=proof["sources"], status=status, definition=name, selected=selected,
                    needed=plan["needed"], outcomes=values and values["totals"], missing=values and values["open"],
                    comparisons=values and values["evaluations"], errors=errors, alternatives=proof["alternatives"],
                    revision=revision, changed=bool(selected == 1 and edits[0] != edits[1]),
                    uses=[dict(c, reads=plan["needed"][i], status=uses[i]["status"]) for i, c in enumerate(callers)])


def finite_window(rows):
    counts = Counter()
    for row in rows:
        part = row.get("capability")
        if part is None:
            counts["unavailable"] += 1
            continue
        counts[part["status"]] += 1
        counts["calls"] += len(part["uses"])
        counts["changed"] += int(part["changed"])
        if part["status"] in ("partial", "settled"):
            counts["needed_relative"] += part["needed"][0]
            counts["needed_joint"] += part["needed"][1]
            counts["uncovered"] += part["missing"][0]
            one, two, picked = part["errors"]
            counts.update(plain_errors=one, last_errors=two, selected_errors=picked,
                          better_than_plain=one-picked, better_than_last=two-picked,
                          joint_errors=part["outcomes"][2], evaluations=part["comparisons"])
            counts["positions"] += part["revision"]["positions"]
        revision = part.get("revision")
        if revision:
            counts["release_"+revision["status"]] += 1
    return dict(counts)
