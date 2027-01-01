"""A small typed synthesizer. Its only data input is a stream of finite relations.

Rows have numeric fields and one opaque nominal key. A response concerns a
whole fibre, not the identity or motion of any individual row. Terms can
only read the current relation. No external imports, files, evaluation of
text, previous study questions or process-global learned state.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import sys


def check(test, message):
    if not test:
        raise ValueError(message)


def key(data):
    return sha256(json.dumps(data, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def weight(term):
    op = term[0]
    if op in ("get", "lit"):
        return 1
    return 1 + sum(weight(t) for t in term[1:])


def reads(term):
    if term[0] == "get":
        return {term[1]}
    if term[0] in ("lit", "bind"):
        return set()
    return set().union(*(reads(t) for t in term[1:]))


def evaluate(term, row):
    op = term[0]
    if op == "get":
        return row[term[1]]
    if op == "lit":
        return term[1]
    a = evaluate(term[1], row)
    if op == "case":
        return evaluate(term[2] if a else term[3], row)
    b = evaluate(term[2], row)
    if op == "add":
        return a + b
    if op == "sub":
        return a - b
    if op == "eq":
        return a == b
    if op == "le":
        return a <= b
    raise ValueError("unknown primitive")


def pattern(term):
    """Keep the operation and the type of a parameter, discard its value."""
    if term[0] == "lit":
        return ("hole",)
    if term[0] == "get":
        return term
    return (term[0], *(pattern(t) for t in term[1:]))


def generalize(a, b):
    """First-order anti-unification on two typed derivations.

    Positions of distinct parameters in both derivations are separate holes.
    A repeated pair is bound just once. Equal fixed parameters are retained.
    """
    holes = {}

    def visit(x, y):
        if x == y:
            return x
        if x[0] != y[0] or x[0] == "get":
            raise ValueError("incompatible derivations")
        if x[0] == "lit":
            return ("bind", holes.setdefault((x[1], y[1]), len(holes)))
        return (x[0], *(visit(left, right) for left, right in zip(x[1:], y[1:], strict=True)))

    return tuple(visit(x, y) for x, y in zip(a, b, strict=True))


def leaves(columns, answers, cost):
    """Solve an integer or a projection. No output table is a callable term."""
    if len(set(answers)) == 1:
        yield ("lit", answers[0])
    for k, col in enumerate(columns):
        cost["equality"] += 1
        if col == answers:
            yield ("get", k)


def guard_cuts(xs, answers):
    """Every observed equality and order cut separating two output classes."""
    a, b = min(answers), max(answers)
    if a == b or any(v not in (a, b) for v in answers):
        return
    left = [x for x, y in zip(xs, answers) if y == a]
    right = [x for x, y in zip(xs, answers) if y == b]
    for p, q, yes, no in ((left, right, a, b), (right, left, b, a)):
        if min(p) == max(p) and p[0] not in q:
            yield "eq", p[0], yes, no
        if max(p) < min(q):
            yield "le", max(p), yes, no


def conditions(columns, answers, cost):
    if len(set(answers)) != 2:
        return
    for i, col in enumerate(columns):
        cost["partition"] += 1
        for op, t, yes, no in guard_cuts(col, answers):
            yield ("case", (op, ("get", i), ("lit", t)), ("lit", yes), ("lit", no))


def obligations(columns, answers, cost):
    """Inverse specifications for the left/right arguments of the integer primitives."""
    for i, col in enumerate(columns):
        cost["inverse"] += 3
        x = ("get", i)
        yield ("add", x, None), tuple(y-v for v, y in zip(col, answers))
        yield ("sub", x, None), tuple(v-y for v, y in zip(col, answers))
        yield ("sub", None, x), tuple(y+v for v, y in zip(col, answers))


def plug(shell, term):
    return tuple(term if v is None else v for v in shell)


def synthesize(columns, answers, cost):
    """Bottom-up by size with top-down constraints, at most eight nodes.

    Integer leaves, binary integer operations on leaves, conditionals
    between integer constants, and one binary operation on a projection
    and such a conditional. Keep every minimum-size answer.
    """
    terms = list(leaves(columns, answers, cost))
    if not terms:
        pending = list(obligations(columns, answers, cost))
        terms = [plug(op, atom) for op, goal in pending for atom in leaves(columns, goal, cost)]
        if not terms:
            terms = list(conditions(columns, answers, cost))
        if not terms:
            terms = [plug(op, t) for op, goal in pending for t in conditions(columns, goal, cost)]
    return tuple(sorted(set(terms)))


def instantiate(template, columns, answers, env, meter):
    """Compile a learned pattern into a constrained search on new examples."""
    op = template[0]
    meter["bindings"] += 1
    if op == "get":
        if columns[template[1]] == answers:
            yield template, env
    elif op in ("lit", "bind"):
        value = answers[0]
        if any(v != value for v in answers):
            return
        if op == "lit" and template[1] == value:
            yield template, env
        if op == "bind" and env.get(template[1], value) == value:
            yield ("lit", value), {**env, template[1]: value}
    elif op in ("add", "sub"):
        i = 1 if template[1][0] == "get" else 2
        check(template[i][0] == "get", "ungrounded operation")
        arg = columns[template[i][1]]
        if op == "add":
            goal = tuple(y-x for x, y in zip(arg, answers))
        elif i == 1:
            goal = tuple(x-y for x, y in zip(arg, answers))
        else:
            goal = tuple(y+x for x, y in zip(arg, answers))
        for result, state in instantiate(template[3-i], columns, goal, env, meter):
            yield (op, template[1], result) if i == 1 else (op, result, template[2]), state
    elif op == "case":
        _, pred, left, right = template
        for tag, t, a, b in guard_cuts(columns[pred[1][1]], answers):
            if tag != pred[0]:
                continue
            for cut, e in instantiate(pred[2], columns, (t,), env, meter):
                for x, f in instantiate(left, columns, (a,), e, meter):
                    for y, g in instantiate(right, columns, (b,), f, meter):
                        yield ("case", (tag, pred[1], cut), x, y), g
    else:
        raise ValueError("bad generator")


def bind(method, columns, target, meter):
    def visit(i, program, env):
        if i == len(target):
            yield program
            return
        for result, state in instantiate(method[i], columns, target[i], env, meter):
            yield from visit(i+1, program+(result,), state)
    yield from visit(0, (), {})


def attributes(relation, detailed):
    if not detailed:
        return relation
    columns = tuple(zip(*relation))
    summary = (len(relation), *map(min, columns), *map(max, columns))
    return tuple((*row, rank, *summary) for rank, row in enumerate(relation))


def census(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row[-1]].append(tuple(row[:-1]))
    return {k: tuple(sorted(values)) for k, values in groups.items()}


def read_table(rows, shape):
    result = census(rows)
    seen = set()
    for label, points in result.items():
        check(type(label) is int and label >= 0, "non-nominal record")
        for p in points:
            check(p not in seen and len(p) == len(shape) and
                  all(type(x) is int and 0 <= x < d for x, d in zip(p, shape)), "invalid public relation")
            seen.add(p)
    n = 1
    for size in shape:
        n *= size
    check(n == len(seen) and n > 0, "incomplete relation")
    return result


def collision(inputs, outputs):
    previous = {}
    for i, (x, y) in enumerate(zip(inputs, outputs, strict=True)):
        if x in previous and outputs[previous[x]] != y:
            return previous[x], i
        previous.setdefault(x, i)


def effects(before, after):
    """Exact, ordered, reconstructible edits, including a later restoration."""
    edits = []
    for position, (x, y) in enumerate(zip(before, after, strict=True)):
        check(x[:-1] == y[:-1], "reordered public observation")
        if x[-1] != y[-1]:
            edits.append((position, x[-1], y[-1]))
    return edits

def numbered(values):
    ids = {}
    return tuple(ids.setdefault(v, len(ids)+1) for v in values)


class Descent:
    """Partition by whole fibres. One canonical finite-set diagram per block.

    For a positive check we retain at most two occurrences per fibre and
    expand the returned factor at *every* original occurrence. A negative
    certificate consists of two concrete rows with a common input.
    """
    def __init__(self, verify):
        self.verify = verify
        self.proofs = {}
        self.new = []

    def certify(self, x, y):
        a, b = numbered(x), numbered(y)
        table = (a, b)
        if table not in self.proofs:
            result = self.verify(a, b)
            check((result is None) == (collision(a, b) is not None) and
                  (result is None or tuple(result) == b), "native result differs from table")
            self.proofs[table] = None if result is None else tuple(result)
            self.new.append(dict(inputs=a, outputs=b, factor=result))
        return self.proofs[table]

    def check(self, inputs, answers, meter):
        meter["checked_rows"] += len(inputs)
        outputs, twice = {}, set()
        for i, x in enumerate(inputs):
            if x not in outputs:
                outputs[x] = i
                continue
            j = outputs[x]
            if answers[j] != answers[i]:
                meter["obstructions"] += 1
                check(self.certify((x, x), (answers[j], answers[i])) is None, "accepted collision")
                return j, i
            twice.add(x)
        # Partition *between* fibres, never within one. Two classes
        # with at most two witnesses each keep the ordinary FinSets
        # image calculation bounded even for a large repeated domain.
        keys = tuple(outputs)
        shapes = set()
        for offset in range(0, len(keys), 2):
            block = keys[offset:offset+2]
            # Up to relabelling a block is determined by its size,
            # repeated inputs and whether the two outputs coincide.
            same = len(block) == 2 and answers[outputs[block[0]]] == answers[outputs[block[1]]]
            shape = (same, tuple(v in twice for v in block))
            if shape not in shapes:
                x = block + tuple(v for v in block if v in twice)
                y = tuple(answers[outputs[v]] for v in x)
                result = self.certify(x, y)
                check(result is not None, "missing native factor")
                shapes.add(shape)
        meter["factor_blocks"] += (len(keys)+1)//2
        meter["factor_shapes"] += len(shapes)
        check(all(answers[outputs[x]] == answers[i] for i, x in enumerate(inputs)), "bad expansion")


def minimum_projections(xs, ys, meter):
    """Enumeration by uncovered collision, keeping incomparable minima."""
    pending = [()]
    seen = set()
    good = []
    cuts = []
    for cols in pending:
        if cols in seen or any(set(m).issubset(cols) for m in good):
            continue
        seen.add(cols)
        meter["quotient_queries"] += 1
        pair = collision([tuple(x[k] for k in cols) for x in xs], ys)
        if pair is None:
            good.append(cols)
            continue
        i, j = pair
        options = [k for k in range(len(xs[i])) if xs[i][k] != xs[j][k]]
        cuts.append((cols, i, j, options))
        for k in options:
            pending.append(tuple(sorted((*cols, k))))
    return good, cuts


def eval_term(term, xs):
    return tuple(evaluate(term, x) for x in xs)


def compatible(term, width):
    return all(0 <= k < width for k in reads(term))


def build(programs, xs, ys, native, meter):
    for field, terms in enumerate(programs):
        answers = tuple(y[field] for y in ys)
        checks = set()
        for term in terms:
            meter["verified_terms"] += 1
            check(eval_term(term, xs) == answers, "synthesis did not meet obligation")
            cols = tuple(sorted(reads(term)))
            if cols not in checks:
                projection = [tuple(row[k] for k in cols) for row in xs]
                check(native.check(projection, answers, meter) is None, "invalid variable selection")
                checks.add(cols)


def collapse(vectors):
    classes = {}
    for index, result in enumerate(vectors):
        classes.setdefault(result, []).append(index)
    return classes


def combinations(parts, prefix=()):
    if not parts:
        yield prefix
        return
    for item in parts[0]:
        yield from combinations(parts[1:], prefix+(item,))


def interpret(parts, data, shape, coupled, meter):
    """Keep all distinct, defined results, plus unknown hypotheses.

    Independently synthesized fields form a product. Fields from the same
    method binding must remain together. Count only observable alternatives.
    """
    out = {}
    unknown = False
    programs = 0
    lines = []
    for terms, extent in zip(parts, shape, strict=True):
        table = {}
        for term in terms:
            if term not in table:
                column = eval_term(term, data)
                valid = all(0 <= value < extent for value in column)
                table[term] = column if valid else None
                meter["executed_terms"] += 1
        lines.append([table[t] for t in terms])
    layers = [collapse(v) for v in lines]
    if coupled:
        options = ((tuple(row), tuple(terms[j] for terms in parts))
                   for j, row in enumerate(zip(*lines, strict=True)))
    else:
        options = ((row, tuple(parts[i][layers[i][v][0]] for i, v in enumerate(row)))
                   for row in combinations(layers))
    for row, program in options:
        programs += 1
        if None in row:
            unknown = True
            continue
        answer = tuple(sorted(zip(*row)))
        if len(set(answer)) != len(answer):
            unknown = True
            continue
        out.setdefault(answer, program)
    meter["evaluations"] += programs
    return out, unknown


def with_parameter(t):
    return t[0] == "bind" or (t[0] not in ("get", "lit") and any(with_parameter(a) for a in t[1:]))


class Library:
    """Only derivations cross source boundaries. No prior answers are replayed."""
    def __init__(self, enabled):
        self.enabled = enabled
        self.examples = defaultdict(dict)
        self.methods = {}
        self.active = {}
        self.changes = []
        self.roots = {}

    def withdraw(self, identity, event):
        if identity not in self.roots:
            return
        dead = {identity}
        # Entries are appended in causal order.
        for mid, info in self.methods.items():
            if mid in self.active and dead.intersection(info["parents"]):
                dead.add(mid)
                del self.active[mid]
                self.changes.append(dict(kind="withdraw", method=mid, by=identity, event=event))
        for examples in self.examples.values():
            for site, item in list(examples.items()):
                if item["id"] == identity or item["via"] in dead:
                    del examples[site]
        for pid, example in list(self.roots.items()):
            if pid == identity or example["via"] in dead:
                del self.roots[pid]

    def teach(self, site, event, port, plan, program):
        if not self.enabled or plan["id"] in self.roots or len(plan.get("paths", ())) > 1:
            return
        if not any(reads(t) for t in program):
            return
        signature = (plan["detailed"], tuple(pattern(t) for t in program))
        examples = self.examples[signature]
        via = plan.get("method")
        if via and via not in self.active:
            return
        ancestry = self.methods[via]["sources"] if via else ()
        sample = dict(site=site, event=event, port=port, program=program, id=plan["id"],
                      via=via, sources=tuple(sorted({*ancestry, site})))
        self.roots[plan["id"]] = sample
        self.changes.append(dict(kind="demonstration", example=sample))
        for other in examples.values():
            if not set(sample["sources"]).isdisjoint(other["sources"]):
                continue
            template = generalize(other["program"], program)
            if not any(with_parameter(t) for t in template):
                continue
            parents = tuple(p for p in (other["id"], sample["id"], via, other["via"]) if p)
            sources = tuple(sorted(sample["sources"]+other["sources"]))
            mid = key((parents, template))
            if mid in self.methods:
                continue
            depth = 1 + max((self.methods[p]["depth"] for p in parents if p in self.methods), default=0)
            method = dict(id=mid, parents=parents, template=template, sources=sources,
                          detailed=plan["detailed"], depth=depth, created=event)
            self.methods[mid] = self.active[mid] = method
            self.changes.append(dict(kind="generate", method=method))
        examples.setdefault(site, sample)

    def apply(self, site, detailed, columns, target, meter, rejected):
        # Restrict only by type, independent origins and explicit retraction.
        candidates = defaultdict(list)
        for mid, method in self.active.items():
            template = method["template"]
            if (site in method["sources"] or method["detailed"] != detailed or
                    len(target) != len(template) or mid in rejected or
                    not all(compatible(t, len(columns)) for t in template)):
                continue
            candidates[template].append(mid)
        paths = defaultdict(list)
        for template, origins in candidates.items():
            meter["method_tests"] += 1
            for program in set(bind(template, columns, target, meter)):
                paths[program].extend(origins)
        if not paths:
            return (), ()
        programs = sorted(paths)
        return tuple(tuple(paths[p]) for p in programs), tuple(zip(*programs))

def project(rows, indices):
    return tuple(tuple(row[i] for i in indices) for row in rows)


def training(pairs, detailed):
    # The rank correspondence is a witness only. Success always requires
    # recovering the whole unordered target. It does not certify identity.
    rows = {}
    for (a, b), origin in pairs.items():
        for j, (x, y) in enumerate(zip(attributes(a, detailed), b, strict=True)):
            rows.setdefault((x, y), (origin, j))
    xs, ys = zip(*rows)
    return xs, ys, tuple(rows.values())


def separate(xs, ys, native, meter):
    projections, cuts = minimum_projections(xs, ys, meter)
    check(projections, "missing separating projection")
    for cols in projections:
        check(native.check(project(xs, cols), ys, meter) is None, "failed factor")
        for i in cols:
            sub = project(xs, tuple(j for j in cols if i != j))
            check(native.check(sub, ys, meter) is not None, "unnecessary variable retained")
    return dict(choices=projections, constraints=cuts)


def construct(site, port, event, pairs, library, rejected, native, meter):
    plan = dict(site=site, port=port, event=event, evidence=tuple(pairs.values()),
                detailed=False, collisions=[])
    if not pairs:
        return dict(plan, gap="no_sample")
    for (a, b), e in pairs.items():
        if len(a) != len(b):
            return dict(plan, gap="row_correspondence", witness=(e, len(a), len(b)))
    gap = None
    for detail in (False, True):
        plan["detailed"] = detail
        xs, ys, refs = training(pairs, detail)
        conflict = native.check(xs, ys, meter)
        if conflict:
            plan["collisions"].append(dict(detailed=detail,
                witness=[(refs[i], xs[i], ys[i]) for i in conflict]))
            gap = "equal_inputs_different_outputs"
            continue
        columns, targets = tuple(zip(*xs)), tuple(zip(*ys))
        paths, programs = library.apply(site, detail, columns, targets, meter, rejected)
        if not paths:
            programs = tuple(synthesize(columns, answers, meter) for answers in targets)
        if not all(programs):
            gap = "bounded_language"
            plan["unfilled"] = tuple(i for i, choices in enumerate(programs) if not choices)
            continue
        build(programs, xs, ys, native, meter)
        # Only compute the refinement antichain when a coarser map failed.
        if plan["collisions"]:
            plan["refinement"] = separate(xs, ys, native, meter)
        plan.pop("unfilled", None)
        return dict(plan, programs=programs, paths=paths, method=paths[0][0] if paths else None)
    return dict(plan, gap=gap)


class Port:
    def __init__(self, identity):
        self.identity = identity
        self.pairs = {}
        self.plan = None
        self.teachers = {}
        self.rejected = set()
        self.first = None
        self.cache = {}

    def derive(self, run):
        plan = construct(run.site, self.identity, run.event, self.pairs, run.library,
                         self.rejected, run.native, run.meter)
        plan["id"] = key(plan)
        self.plan = plan
        self.cache.clear()
        run.plans.append(plan)

    def forecast(self, run, a):
        if (self.plan is None or any(mid not in run.library.active
                                     for path in self.plan.get("paths", ()) for mid in path)):
            self.derive(run)
        p = self.plan
        if "gap" in p:
            return dict(state=p["gap"], answer=None, alternatives=(), undefined=True, plan=p["id"])
        if a not in self.cache:
            rows = attributes(a, p["detailed"])
            out, unknown = interpret(p["programs"], rows, run.shape, p["method"] is not None, run.meter)
            value = None
            state = "undefined" if unknown else "disagreement"
            if len(out) == 1 and not unknown:
                value = next(iter(out))
                state = "generated" if p["method"] else "synthesized"
            self.cache[a] = dict(answer=value, state=state, plan=p["id"], method=p["method"],
                                 alternatives=tuple(sorted(map(key, out))), undefined=unknown)
        return self.cache[a]

    def settle(self, run, a, b, frozen, fresh):
        previous = self.plan
        actual = frozen["answer"]
        verdict = "unknown" if actual is None else "right" if actual == b else "wrong"
        novel = all(x != a for x, _ in self.pairs)
        result = dict(verdict=verdict, new_input=novel, first=self.first,
                      actual=key(b), state=frozen["state"], plan=frozen.get("plan"))
        if self.first is None:
            self.first = run.event
            result["opportunity"] = "observed_output"
        if frozen["state"] == "prior" and verdict == "wrong":
            result["demand"] = dict(failed="identity", actual=key(b), predicted=key(a))
        for pid, (term, detail) in list(self.teachers.items()):
            rows = attributes(a, detail)
            if tuple(sorted(tuple(evaluate(t, r) for t in term) for r in rows)) != b:
                run.library.withdraw(pid, run.event)
                del self.teachers[pid]
                result.setdefault("refuted", []).append(pid)
        if previous is not None and "programs" in previous:
            if verdict == "wrong" and previous["method"]:
                rejected = sorted({m for path in previous["paths"] for m in path})
                self.rejected.update(rejected)
                result["rejected"] = rejected
            if verdict == "right" and fresh and novel:
                example = tuple(terms[0] for terms in previous["programs"])
                if run.library.enabled:
                    run.library.teach(run.site, run.event, self.identity, previous, example)
                    if previous["id"] in run.library.roots:
                        self.teachers[previous["id"]] = example, previous["detailed"]
        if (a, b) not in self.pairs:
            self.pairs[a, b] = run.event
            if not (previous and previous.get("gap") == "row_correspondence"):
                self.plan = None
            self.cache.clear()
        return result


def evidence(before, frames, shape):
    old = before
    history = []
    for frame in frames:
        read_table(frame, shape)
        history.append(effects(old, frame))
        old = frame
    return history


def decision(items):
    # Exactly one opportunity per fibre. An undefined alternative cannot
    # vote against another. A one-class decision gives no separation.
    total = dict(different=0, pairs=0, undefined_pairs=0, guaranteed=0,
                 commitments=0, unknown=0, prior=0)
    for item in items:
        n = len(item["alternatives"])
        k = n + int(item["undefined"])
        total["different"] += n*(n-1)//2
        total["pairs"] += k*(k-1)//2
        if item["undefined"]:
            total["undefined_pairs"] += n
        elif n >= 2:
            total["guaranteed"] += n-1
        if item["answer"] is None:
            total["unknown"] += 1
        elif item["state"] == "prior":
            total["prior"] += 1
        else:
            total["commitments"] += 1
    return total

def relation(shape, values):
    check(all(type(k) is int and k > 0 for k in shape), "invalid shape")
    indices = combinations([range(k) for k in shape])
    return tuple((*p, v) for p, v in zip(indices, values, strict=True))


class Trial:
    """One protocol, one outstanding action and exactly one public reply."""
    def __init__(self, verify, enabled):
        self.native = Descent(verify)
        self.library = Library(enabled)
        self.site = 0
        self.event = 0
        self.pending = None
        self.selection = None
        self.current = None
        self.ports = {}
        self.seen = set()
        self.meter = Counter()
        self.plans = []

    def start(self, shape, values, new):
        check(type(new) is bool and shape, "invalid initial context")
        check(self.pending is None and self.current is None, "reset while open")
        if new:
            self.site += 1
        check(self.site > 0, "missing origin")
        self.ports = {}
        self.shape = tuple(shape)
        self.current = relation(self.shape, values)
        self.groups = read_table(self.current, self.shape)
        return {"site": self.site}

    def ask(self, commands):
        check(self.pending is None and self.current is not None, "issue out of order")
        check(commands and len(set(commands)) == len(commands) and
              all(c and all(type(v) is int for v in c) for c in commands), "invalid command menu")
        self.event += 1
        self.plans = []
        self.native.new = []
        self.meter = Counter()
        self.pending = {}
        prior = {k: dict(state="prior", answer=a, alternatives=(key(a),), undefined=False)
                 for k, a in self.groups.items()}
        offers = []
        for cmd in commands:
            decisions = {}
            for k, a in self.groups.items():
                port = self.ports.get((cmd, k))
                decisions[k] = prior[k] if port is None else port.forecast(self, a)
            self.pending[cmd] = decisions
            summary = decision(decisions.values())
            frozen = {str(k): {j: v for j, v in r.items() if j != "answer"} for k, r in decisions.items()}
            offers.append(dict(command=cmd, summary=summary, fibres=frozen))
        return dict(event=self.event, offers=offers, plans=self.plans, diagrams=self.native.new,
                    work=dict(self.meter))

    def select(self, cmd):
        check(self.pending is not None and cmd in self.pending and self.selection is None, "unoffered")
        self.selection = cmd
        return dict(event=self.event, command=cmd,
                    answers={str(k): item["answer"] for k, item in self.pending[cmd].items()})

    def pay(self, event, frames, continuous):
        check(type(continuous) is bool and type(event) is int and
              self.selection is not None and event == self.event, "unbound receipt")
        check(frames or not continuous, "no response")
        cmd = self.selection
        settlements = {}
        changes = []
        self.library.changes = []
        if frames:
            path = [relation(self.shape, v) for v in frames]
            changes = evidence(self.current, path, self.shape)
        if continuous:
            actual = read_table(path[-1], self.shape)
            previous = key((cmd, self.current))
            fresh = previous not in self.seen
            self.seen.add(previous)
            for k, a in self.groups.items():
                port = self.ports.setdefault((cmd, k), Port((cmd, k)))
                settlements[str(k)] = port.settle(self, a, actual.get(k, ()), self.pending[cmd][k], fresh)
            self.current, self.groups = path[-1], actual
        else:
            fresh = None
            self.current = None
            self.ports = {}
        self.pending = self.selection = None
        return dict(event=self.event, fresh=fresh, settlements=settlements, changes=changes,
                    learning=self.library.changes)

    def step(self, request):
        op = request["op"]
        if op == "start":
            return self.start(request["shape"], request["data"], request["new"])
        if op == "finish":
            check(self.current is not None and self.pending is None and set(request)=={"op"}, "open source")
            self.current = None
            self.ports = {}
            return {"closed":self.event}
        if op == "ask":
            return self.ask([tuple(c) for c in request["commands"]])
        if op == "select":
            return self.select(tuple(request["command"]))
        if op == "pay":
            return self.pay(request["event"], request["frames"], request["continuous"])
        raise ValueError("unknown operation")


def send(message):
    print(json.dumps(message, separators=(",", ":"), allow_nan=False), flush=True)


def request_factor(x, y):
    send(dict(factor=[x, y]))
    response = json.loads(sys.stdin.readline())
    check(set(response) == {"result"}, "unexpected native message")
    return response["result"]


def main():
    check(sys.argv[1:] in (["learn"], ["cut"]), "invalid experiment group")
    trial = Trial(request_factor, sys.argv[1] == "learn")
    send(dict(ready=True))
    for line in sys.stdin:
        request = json.loads(line)
        if request == {"op": "end"}:
            check(trial.pending is None, "unpaid last issue")
            send(dict(closed=trial.event))
            return
        send(trial.step(request))
    raise ValueError("unsealed stream")


if __name__ == "__main__":
    main()
