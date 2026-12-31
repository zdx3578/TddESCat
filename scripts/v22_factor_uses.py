"""Reconstruct the relation domains from the original issuers, before opening a receipt."""
from collections import Counter, defaultdict
from functools import lru_cache

from scripts.v22_factor_edits import induction, rebind
from scripts.v22_operational import digest, require
from scripts.v22_step_readings import endpoint


@lru_cache(maxsize=32)
def supplied(commit):
    from scripts.v22_capabilities import snapshot
    src = "julia/TddESCat/src/"
    tags = {src+"FactorUses.jl": b"function feedback!(",
            src+"OnlineDriver.jl": b'["factor_uses"]=TddESCat.FactorUses.freeze(',
            src+"OnlineSession.jl": b'["factor_uses"]=FactorUses.settle!(',
            src+"StepReview.jl": b'factors=signature(record,"factor_uses")',
            src+"TddESCat.jl": b'include("FactorUses.jl")',
            "scripts/v22_search_experiments.py": b"self.factors.prepare("}
    files = snapshot(commit, tags)
    evidence = [tag in files.get(key, b"") for key, tag in tags.items()]
    require(all(evidence) or not any(evidence), "partial factor consumer")
    if not all(evidence):
        return 0
    waking = b"version=8,control=false" in files[src+"FactorUses.jl"]
    portable = waking or b"version=7,control=false" in files[src+"FactorUses.jl"]
    exact = portable or b"version=6,control=false" in files[src+"FactorUses.jl"]
    binding = exact or b"version=5,control=false" in files[src+"FactorUses.jl"]
    if binding or b"version=4,control=false" in files[src+"FactorUses.jl"]:
        programs = {src+"FactorSelection.jl": b"function settle_selection!(",
                    "scripts/v22_factor_selection.py": b"incorrect paired selection comparison"}
        if binding:
            programs.update({src+"FactorBindings.jl": b"function binding_step!(",
                             "scripts/v22_factor_bindings.py": b"def verify_binding("})
        if exact:
            programs.update({src+"BindingSemantics.jl": b"function binding_target(",
                             src+"FactorBindingChecks.jl": b"function binding_candidates(",
                             src+"FactorDistinctions.jl": b"function settle_distinction!(",
                             src+"FactorFibreChecks.jl": b"function fibre_check(",
                             "scripts/v22_binding_frontier.py": b"class Frontier:",
                             "scripts/v22_binding_semantics.py": b"def verify_certificate("})
        if portable:
            programs.update({src+"FactorImplementations.jl": b"function editor_publication!(",
                             src+"FactorPortRebinding.jl": b"function transfer_columns(",
                             "scripts/v22_factor_implementations.py": b"def portable_program("})
        if waking:
            programs.update({src+"FactorReadObligations.jl": b"function settle_read!(",
                             "scripts/v22_binding_obligations.py": b"def open_read("})
        observed = snapshot(commit, programs)
        require(all(tag in observed.get(path, b"") for path, tag in programs.items()) and
                b"selection=settle_selection!(" in files[src+"FactorUses.jl"], "missing selection consumer")
        return 8 if waking else 7 if portable else 6 if exact else 5 if binding else 4
    if b"version=3,control=false" in files[src+"FactorUses.jl"]:
        return 3
    return 2 if b"version=2,control=false" in files[src+"FactorUses.jl"] else 1


def unique(rows):
    return list(dict.fromkeys(rows))


def costs(row):
    require(set(row) == {"elapsed_ns", "allocated", "compile_ns"} and
            all(type(n) is int and n >= 0 for n in row.values()), "invalid factor cost")
    return row["elapsed_ns"]


def profile(sites, paths, images):
    n = len(sites)
    require(n and sites == sorted(set(sites)) and len(paths) == len(set(paths)) == len(images)
            and all(len(v) == n for v in images), "unbound factor interface")
    orders = [list(range(1, n+1))]
    for image in images[1:]:
        order = sorted(orders[0], key=lambda j: image[j-1] == images[0][j-1])
        if order not in orders:
            orders.append(order)
    method = [n, *(len(set(v)) for v in images)]
    compute = [n, len(set(map(tuple, images))), *(n-v.count(v[0]) for v in images)]
    for j, v in enumerate(images):
        for u in images[:j]:
            equal = [a == b for a, b in zip(u, v, strict=True)]
            method.extend((int(equal[0]), sum(equal)))
            compute.append(next((i for i, ok in enumerate(equal, 1) if not ok), n+1))
    return dict(sites=sites, paths=paths, images=images, orders=orders, key=digest([sites, paths, orders]),
                readings=[[v[0] for v in images], method, compute])


def suppliers(order, initial, signed, pending):
    covered = set()

    def emit(owner, row, values, extras):
        sites = row["sites"]
        baseline = [signed[k-1] for k in sites]
        covered.update(sites)
        ports = [("signed", baseline), *((f"candidate/{i}", v) for i, v in enumerate(values, 1)),
                 ("identity", [initial[k-1] for k in sites]), *extras]
        bound = [(name, [v]*len(sites) if type(v) is int else v) for name, v in ports if v is not None]
        x = profile(sites, *map(list, zip(*bound, strict=True)))
        key = digest([order["anchor"], order["selected"], owner, row["problem"], x["key"]])
        origins = (order["reads"][1:] if owner == "placement" else [row["binding"]] if owner == "uncovered"
                   else unique(row.get("sources", [])))
        require(set(origins) <= set(order["reads"]), "foreign factor observation")
        return dict(owner=owner, id=key, problem=row["problem"], binding=row["binding"],
                    origins=digest(origins)), x, len(values), origins

    if order["served"]:
        p = order["choice"]
        yield emit("ballot", p, p["values"], [("reference", p["reference"]), ("history", p["answers"][-1])])
    if order.get("factor_admission", {}).get("served"):
        p = order["factor_trial"]
        yield emit("rebound", p, [p["predicted"]], [("removed", p["removed"])])
    for p in order.get("predictions", {}).get("rows", ()):
        yield emit("read", p, p["values"], [("reference", p["reference"]), ("latest", p["latest"]),
                                              ("history", p["answers"][-1]), ("cold", p["fallback"])])
    for p in order.get("recursive", {}).get("rows", ()):
        a = p["application"]
        if a["path"] == "withdrawn":
            continue
        values = unique([r["value"] for r in (a["use"], p["trial"]) if r] + a["values"])
        if values:
            yield emit("composition", p, values, [("reference", p["reference"]), ("latest", p["latest"]),
                                                  ("cold", a["cold"])])
    s = order.get("placements")
    if s and s["complete"] and not s["control"] and s["state"] == "checked":
        for p in s["rows"]:
            if p["path"] != "withdrawn":
                yield emit("placement", p, [p["value"]], [("reference", p["reference"]), ("latest", p["latest"]),
                                                          ("history", p["domain_last"]), ("cold", p["cold"])])
    if pending:
        for g in pending["groups"]:
            slots = [(k, v) for k, v in zip(g["sites"], g["actual"], strict=True) if k not in covered]
            if slots:
                yield emit("uncovered", dict(sites=[k for k, _ in slots], problem=g["problem"],
                                             binding=pending["event"]), [[v for _, v in slots]], [])


def identity(xs):
    # Equality partition of the observations, with the query as an extra point.
    seen = {}
    return tuple(seen.setdefault(v, len(seen)) for v in xs)


def intersection(rows, block):
    return set.intersection(*(set(rows[i]) for i in block))


def blocks(cols, keys, n):
    parts = defaultdict(list)
    for i in range(n):
        parts[tuple(cols[j][i] for j in keys)].append(i)
    return parts


def minimal(cols, rows):
    """Use one contradictory class at a time. No powerset of the image domain."""
    queue = {frozenset()}
    answers, seen = set(), set()
    while queue:
        key = queue.pop()
        if key in seen or any(solution <= key for solution in answers):
            continue
        seen.add(key)
        bad = next((b for b in blocks(cols, key, len(rows)).values() if not intersection(rows, b)), None)
        if bad is None:
            answers = {a for a in answers if not key < a} | {key}
            continue
        for j, c in enumerate(cols):
            if j not in key and any(c[i] != c[bad[0]] for i in bad[1:]):
                queue.add(key | {j})
    return answers


def conclusion(cols, rows, t):
    def fibre(key):
        ids = [i for i in range(len(rows)) if all(cols[j][i] == cols[j][-1] for j in key)]
        return dict(key=[j+1 for j in key], support=[i+1 for i in ids],
                    options=sorted(intersection(rows, ids)) if ids else [])

    status = t["status"]
    images, core, options = [], [], []
    scope, need = "unknown", "evidence"
    all_keys = tuple(range(len(cols)))
    if not rows:
        require(status == "missing_output", "invented historical permission")
    elif any(not intersection(rows, b) for b in blocks(cols, all_keys, len(rows)).values()):
        require(status == ("inconsistent_row" if not all(rows) else "inseparable"),
                "global contradiction discarded")
        f = fibre(all_keys)
        images = [f]
        options = f["options"]
        if not f["support"]:
            need = "transfer"
        elif not options:
            core = f["support"].copy()
            for j in reversed(f["support"]):
                if len(core) > 1 and not intersection(rows, [i-1 for i in core if i != j]):
                    core.remove(j)
            scope, need = "conflict", "operation" if len(core) == 1 else "reading"
        else:
            scope = "local"
    else:
        keys = [tuple(i-1 for i in k) for k in t["minimal"]]
        require(status == "complete" and {frozenset(k) for k in keys} == minimal(cols, rows)
                and len(keys) == len(set(keys)) and all(k == tuple(sorted(set(k))) for k in keys),
                "incomplete minimal permission factors")
        images = [fibre(k) for k in keys]
        if all(x["support"] for x in images):
            options = sorted(set().union(*(x["options"] for x in images)))
            scope = "global"
        else:
            need = "transfer"
    if options:
        need = "verify" if len(options) == 1 else "distinguish"
    return dict(images=images, options=options, core=core, scope=scope, need=need)


def layer(history, x, slot, purpose, part):
    values = [r["readings"][slot] for r in history] + [x["readings"][slot]]
    aliases, cols = {}, []
    for index, raw in enumerate(zip(*values, strict=True), 1):
        partition = identity(raw)
        if partition not in aliases:
            cols.append(raw)
        aliases.setdefault(partition, []).append(index)
    require(part["aliases"] == list(aliases.values()), "changed reading projection")
    rows = [r["allowed"][slot] for r in history]
    previous, depth = None, 0
    for j, t in enumerate(part["trace"], 1):
        if previous is not None:
            require(previous["need"] == "reading", "unwarranted expansion")
            while depth < len(rows):
                depth += 1
                c = [None if i < depth else tuple(rows[i-depth]) for i in range(len(rows)+1)]
                if len({c[i-1] for i in previous["core"]}) > 1:
                    cols.append(c)
                    break
            else:
                raise ValueError("no separating predecessor")
        prior = digest([purpose, slot+1, j])
        require(t["occurrence"] == prior and t["steps"] == depth, "swapped consumer or temporal read")
        previous = conclusion(cols, rows, t)
        require(digest(previous) == digest(t["factor"]), "changed local inverse image")
    if part["scope"] == "pending":
        c = part["cursor"]
        require(c and digest(c["body"]) == c["seal"] and not part["options"], "missing continuation")
        return
    require(previous and all(previous[k] == part[k] for k in ("scope", "need", "options"))
            and part["cursor"] is None, "unverified permission")


def decision(history, x, use):
    outputs = ([v[0] for v in x["images"]], x["images"], x["orders"])
    chosen = []
    for slot, part in enumerate(use["layers"]):
        layer(history, x, slot, use["purpose"], part)
        options = [outputs[slot][j-1] for j in part["options"]]
        chosen.append(options[0] if options and all(v == options[0] for v in options) else None)
    require(len(chosen) == 3 and dict(zip(("value", "image", "order"), chosen, strict=True)) == use["execution"],
            "unbound factor execution")


def mask_inputs(x, index):
    first, target = x["images"][0], x["images"][index-1]
    inputs = [[a != b for a, b in zip(first, target, strict=True)]]
    for i, v in enumerate(x["images"], 1):
        if i not in (1, index):
            inputs.extend([[a == b for a, b in zip(v, image, strict=True)] for image in (first, target)])
    return inputs + x.get("extra", [])


def evaluate(x, index, graph):
    """Evaluate the typed mask graph from visible operands only."""
    first, target = x["images"][0], x["images"][index-1]
    mask = evaluate_mask(mask_inputs(x, index), graph)
    return mask, [b if use else a for a, b, use in zip(first, target, mask, strict=True)]


def evaluate_mask(inputs, graph):
    # Inputs have one member axis. No operation can manufacture another.
    results = []
    for node in graph:
        name, sorts, output, axis = node["symbol"].split("/")
        args = node["args"]
        require(set(node) == {"symbol", "port", "args"} and type(node["port"]) is int
                and (name == "image" or axis == "0") and all(type(j) is int and 0 < j <= len(results) for j in args) and
                ".".join(results[j-1][0] for j in args) == sorts and output in ("0", "1"),
                "unbound operands")
        if name == "input":
            require(not args and output == "1" and 1 <= node["port"] <= len(inputs), "missing read port")
            value = inputs[node["port"]-1]
        else:
            require(node["port"] == 0 and args, "unbound operation")
            operands = [results[j-1][1] for j in args]
            if name == "image":
                require(axis == "1" and sorts == "1" and output == "0", "bad image")
                value = [any(operands[0])]
            elif name == "complement":
                require(sorts == output, "bad complement")
                value = [not b for b in operands[0]]
            else:
                operations = {"meet": lambda a, b: a and b, "union": lambda a, b: a or b,
                              "difference": lambda a, b: a and not b}
                require(name in operations and len(args) == 2 and sorted(sorts.split(".")) == sorts.split(".") and
                        max(sorts.split(".")) == output and
                        (name == "meet" or sorts == output+"."+output), "bad Boolean operation")
                size = len(inputs[0]) if output == "1" else 1
                value = [operations[name](*(v[j % len(v)] for v in operands)) for j in range(size)]
        results.append((output, value))
    require(results and results[-1][0] == "1", "not a mask")
    used = {len(graph)}
    for j in range(len(graph), 0, -1):
        require(j in used, "unused mask operation")
        used.update(graph[j-1]["args"])
    return results[-1][1]


def observe(x, use, actual):
    images = x["images"]
    roles = [j for j, v in enumerate(images, 1) if v == actual]
    allowed = [[j for j, v in enumerate(images, 1) if v[0] == actual[0]], roles]
    counts = [sum(next((k for k, site in enumerate(order, 1) if v[site-1] != actual[site-1]), len(order))
                  for v in set(map(tuple, images))) for order in x["orders"]]
    allowed.append([j for j, c in enumerate(counts, 1) if c == min(counts)])
    action = use["execution"]
    n = None if action["order"] is None else counts[x["orders"].index(action["order"])]
    verdicts = [None if decision is None else decision == label
                for decision, label in ((action["value"], actual[0]), (action["image"], actual), (n, min(counts)))]
    return dict(allowed=allowed, counts=counts, verdicts=verdicts, comparisons=n)


def compare(x, use, actual):
    def errors(v):
        return None if v is None else sum(a != b for a, b in zip(v, actual, strict=True))
    return dict(references=[errors(v) for v in x["images"]], active=errors(use["execution"]["image"]),
                added=[dict(id=p["id"], without=errors(p["old"]),
                            changed=None if not p["generated"] else errors(p["generated"]["image"]))
                       for p in use["edits"]])


def surfaces(pairs, base, signed, actual):
    def errors(image):
        return sum(a != b for a, b in zip(image, actual, strict=True))

    def overlay(key):
        writes = {}
        for x, use in pairs:
            if not use["valid"]:
                continue
            if key == "active":
                images = [use["execution"]["image"]]
            else:
                images = [p["generated"][key] if p["generated"] else p["old"] for p in use["edits"]]
            for v in images:
                if v is None:
                    continue
                for k, b in zip(x["sites"], v, strict=True):
                    if writes.setdefault(k, b) != b:
                        return None
        return errors([writes.get(i, a) for i, a in enumerate(signed, 1)])
    return dict(signed=errors(signed), unchanged=errors(base), active=overlay("active"), removed=overlay("without"),
                proposed=overlay("image"), control=False)


def obligations(pairs, signed, actual):
    offered, correct, full = set(), set(), set()
    for x, _ in pairs:
        target = [actual[k-1] for k in x["sites"]]
        offered.update(x["sites"])
        for v in x["images"]:
            correct.update(k for k, a, b in zip(x["sites"], v, target, strict=True) if a == b)
            if v == target:
                full.update(x["sites"])
    gaps = dict(domain=[], operation=[], relation=[], selection=[])
    for k, (a, b) in enumerate(zip(signed, actual, strict=True), 1):
        if a != b:
            kind = "selection" if k in full else "relation" if k in correct else "operation" if k in offered else "domain"
            gaps[kind].append(k)
    return gaps


def obstruction(rows, index):
    return conflict([(mask_inputs(x, index), truth) for x, truth in rows])


def conflict(rows):
    seen = {}
    for j, (inputs, target) in enumerate(rows, 1):
        labels = list(zip(*inputs, strict=True))
        context = frozenset(labels)
        for i, (label, answer) in enumerate(zip(labels, target, strict=True), 1):
            a, b, old = seen.setdefault((context, label), (j, i, answer))
            if old != answer:
                return [[a, b], [j, i]]
    return []


def extension_for(previous, rows, witness, current, prefix, *, order=None, index=None):
    if previous is None:
        return None
    ports, core, blocked = previous[:3]
    if not ports and not core:
        return None
    ports = ports.copy()
    stamps = [i//2 for i in witness]
    require(len(stamps) == len(rows), "unbound observation row")
    width = len(current["images"])

    def values(x, at, p):
        if p > 0:
            return x["images"][p-1]
        require(1 <= at+p <= len(prefix), "unbound predecessor")
        return [int(prefix[at+p-1][k-1]) for k in x["sites"]]

    def column(x, at, port):
        return [a == b for a, b in zip(*(values(x, at, p) for p in port), strict=True)]

    proof = None
    if core and order:
        from scripts.v22_binding_semantics import fibre_check
        teaching = [(mask_inputs(x, index), t) for x, t in rows]
        source = [(at, sorted(w["roots"]), x["images"], inputs, target)
                  for (at, w), (x, _), (inputs, target) in zip(witness.items(), rows, teaching, strict=True)]
        key = digest([order["anchor"], order["build"], order["catalog"], current["sites"], source, ports])
        if not blocked or previous[3] != key:
            before = after = fibre_check(teaching)
            scanned = 0
            for pending in before["conflicts"]:
                trial = extension_for((ports, pending, False), rows, witness, current, prefix)
                probe = trial["proof"]
                scanned += probe["scanned"]
                if probe["port"]:
                    after = fibre_check([(inputs+[v], t) for (inputs, t), v in zip(
                        teaching, probe["columns"], strict=True)])
                    ports = trial["ports"]
                    break
            proof = dict(probe, scanned=scanned, before=before, after=after, key=key)
    elif core and not blocked:
        limit = min(stamps)-1 if prefix else 0
        first, second = {}, {}
        pair = None
        tests = [*range(1, width+1), *range(-1, -limit-1, -1)]
        for scanned, p in enumerate(tests, 1):
            a, b = (values(rows[j-1][0], stamps[j-1], p)[i-1] for j, i in core)
            if a in first and first[a][0] != b:
                pair = [first[a][1], p]
                break
            if b in second and second[b][0] != a:
                pair = [second[b][1], p]
                break
            first.setdefault(a, (b, p))
            second.setdefault(b, (a, p))
        columns = []
        if pair:
            ports.append(pair)
            columns = [column(x, t, pair) for (x, _), t in zip(rows, stamps, strict=True)]
        proof = dict(port=pair, scanned=scanned, columns=columns)
    return dict(ports=ports, proof=proof, columns=[column(current, (len(prefix) if prefix is not None else 0)+1, port) for port in ports])


class Review:
    def __init__(self, version=8, *, observe_binding=None):
        self.version = version
        self.observe_binding = observe_binding
        self.language = {}
        self.rows = defaultdict(list)
        self.missing = {}
        self.issued = {}
        self.solver = {}
        self.training = defaultdict(list)
        self.witnesses = defaultdict(dict)
        self.programs = {}
        self.tested = {}
        self.rules = {}
        self.live = {}
        self.published = {}
        self.editor_paths = {}
        self.port_programs = {}
        self.portability = {}
        self.examined = set()
        self.comparisons = []
        self.parents = {}
        self.bindings = []
        self.binding_ports = {}
        self.binding_frontiers = {}
        self.disputes = {}
        self.waiting_reads = []
        self.generated_columns = {}
        self.latest = {}
        self.retired = set()

    def prepare(self, order, frame, decision_record, *, prefix=None):
        plan = decision_record["factor_uses"]
        require(plan["version"] == self.version and plan["control"] is False and plan["order"] == order["seal"]
                and plan["at"] == 2*len(order["reads"]) and plan["seal"] == decision_record["step_review"]["factors"]
                and digest({k: v for k, v in plan.items() if k != "seal"}) == plan["seal"], "unbound factor plan")
        forecast = decision_record["adjacent_effect"]["forecast"]
        changes = endpoint(forecast, frame)
        base = list(map(int, frame.ravel()))
        signed = base.copy()
        for x, y, _, value in changes:
            signed[x+frame.shape[1]*y] = value
        state = ("disabled" if order["mode"] == "no_discovery" else "signed"
                 if changes or forecast.get("expects_empty") else "unsigned")
        require(plan["state"] == state, "incorrectly declared factor opportunity")
        key = (order["anchor"], tuple(order["selected"]))
        pending = self.missing.get(key) if state == "signed" else None
        require(plan["pending"] == pending, "lost or fabricated member demand")
        pairs = []
        proposed = suppliers(order, base, signed, pending) if state == "signed" else []
        for i, ((stamp, x, count, origins), use) in enumerate(zip(proposed, plan["uses"], strict=True), 1):
            history = self.rows[stamp["id"]]
            purpose = digest([order["anchor"], order["before"], order["selected"], i, stamp["owner"]])
            require(all(use[k] == v for k, v in stamp.items()) and use["input"] == digest(x)
                    and use["sources"] == [r["event"] for r in history] and use["purpose"] == purpose
                    and use["evidence"] == digest(history), "unbound purpose or permission history")
            images = list(map(tuple, x["images"]))
            prior = unique(images[:1]+images[1+count:])
            require(use["effect"] == dict(before=digest(prior), current=digest(unique(images)), without=digest(prior),
                                          different=[j for j, v in enumerate(images, 1) if v not in prior]),
                    "alternative image mismatch")
            require(use["valid"], "unproved missing factor permission")
            decision(history, x, use)
            slots, seen = [], {images[0]}
            if order["mode"] not in ("no_failure", "no_retention", "shadow"):
                for j in range(1, 1+count):
                    if images[j] not in seen:
                        slots.append(j+1)
                        seen.add(images[j])
            for index, p in zip(slots, use["edits"], strict=True):
                identity = digest([use["id"], index])
                extra, ports = [], []
                if self.version >= 2:
                    ext = extension_for(self.language.get(identity), self.training[identity],
                                        self.witnesses[identity], x, prefix,
                                        order=order if self.version >= 6 else None, index=index)
                    require(digest(p["extension"]) == digest(ext), "unproved expression extension")
                    if ext:
                        extra, ports = ext["columns"], ext["ports"]
                surface = dict(x, extra=extra)
                graphs = self.solver.get(identity)
                old = list(images[index-1])
                if graphs:
                    masks = [evaluate(surface, index, g) for g in graphs]
                    old = masks[0][1] if all(t[0] == masks[0][0] for t in masks) else None
                n = 2*len(images)-3+len(extra)
                shape = [[1]*n, "before", x["paths"][index-1], x["paths"][1:]]
                schema = digest([shape, ports] if ports else shape)
                require(index == p["index"] and p["id"] == identity and old == p["old"] and p["schema"] == schema
                        and p["program"] == self.programs.get(identity) and p["previous"] == self.issued.get(identity),
                        "changed pre-action scope")
                rule = self.live.get(schema)
                roots = {r for w in self.witnesses[identity].values() for r in w["roots"]}
                expected = None
                if (rule and identity not in rule["parents"] and (identity, rule["id"]) not in self.retired
                        and set(rule["roots"]).isdisjoint(roots | set(origins) | {stamp["binding"]})):
                    expected = rebind([self.rules[h] for h in rule["lineage"]]+[rule],
                                      surface, index, old, self.tested.get(identity), evaluate)
                require(digest(expected) == digest(p["generated"]), "unbound transferred editor")
                if self.version >= 6:
                    from scripts.v22_binding_semantics import questions
                    trials = questions(self, p, surface, roots | set(origins) | {stamp["binding"]},
                                       order["before"], plan["at"])
                    require(digest(trials) == digest(p["distinctions"]), "unreachable binding question")
            pairs.append((x, use))
        if self.version >= 8 and state == "signed":
            from scripts.v22_binding_obligations import open_read
            enabled = order["mode"] not in ("no_retention", "shadow", "no_failure")
            expected = open_read(self, order, prefix) if enabled else None
            require(digest(plan["wake"]) == digest(expected), "detached reader issue")
        if self.version >= 4 and state == "signed":
            from scripts.v22_factor_selection import audit
            audit(self.comparisons, order, pairs, base, signed, plan["selection"])
        else:
            require("selection" not in plan, "unexpected comparison")
        return plan, key, base, signed, pairs

    def settle(self, frozen, order, payment, paid, data, groups):
        plan, key, base, signed, pairs = frozen
        event = payment["event"]
        out = Counter(factor_issues=1, factor_proposal_ns=costs(plan["cost"]),
                      factor_settlement_ns=costs(paid["costs"]["feedback"]))
        if self.version >= 5:
            timings = paid["costs"]["verification"]
            require(set(timings) == {"chosen_ns", "direct_ns", "fixed_ns"}
                    and all(type(x) is int and x >= 0 for x in timings.values())
                    and sum(timings.values()) <= out["factor_settlement_ns"], "invalid verification cost")
            out.update({"factor_verify_"+k: v for k, v in timings.items()})
        state = plan["state"] if plan["state"] != "signed" else (
            "checked" if payment["boundary"] == "continuous" else "boundary")
        require(paid["state"] == state and paid["seal"] == plan["seal"] and paid["event"] == event,
                "detached receipt")
        out["factor_"+state] += 1
        if "factor_trial" in order:
            from scripts.v22_factor_trials import settle
            settle(self, order, payment, out)
        if state != "checked":
            require(not any(out.get("factor_verify_"+k) for k in ("chosen_ns", "fixed_ns", "direct_ns")),
                    "charged unobserved verification")
            return dict(out)
        group = groups[event]
        origins = [groups.get(r) for r in order["reads"][1:]]
        separate = ("overlap" if group is not None and group in origins else "unknown"
                    if group is None or None in origins or not origins else "separate")
        retain = group is not None and separate != "overlap" and order["mode"] not in ("no_retention", "shadow")
        require(paid["group"] == group and paid["separation"] == separate and paid["retain"] is retain,
                "changed source independence")
        actual = [v for row in data["frame"][-1] for v in row]
        if self.version >= 4:
            from scripts.v22_factor_selection import measure
            measure(self.comparisons, plan["selection"], paid["selection"], pairs, base, signed, actual,
                    retain, event, group, out)
            if separate == "separate" and paid["selection"]:
                c = paid["selection"]
                out.update(factor_selection_pairs=1, factor_selection_net=c["net"],
                           factor_selection_cells=c["positions"], factor_selection_intervention=c["intervention"],
                           factor_selection_added=int(not c["selected"] and c["original"] > 0),
                           factor_selection_lost=int(not c["original"] and c["selected"] > 0))
        surface = surfaces(pairs, base, signed, actual)
        gaps = obligations(pairs, signed, actual)
        require(paid["surface_scores"] == surface and paid["gaps"] == gaps and
                paid["original"] == surface["signed"] == sum(map(len, gaps.values())), "incomplete grid check")
        out.update({"factor_gap_"+k: len(v) for k, v in gaps.items()})
        if retain and order["mode"] != "no_failure":
            sources = [event] if group == event else [event, group]
            pending = [dict(problem=digest([order["anchor"], order["selected"], sites]), sites=sites,
                            actual=[actual[k-1] for k in sites]) for sites in list(gaps.values())[:3] if sites]
            self.missing[key] = dict(event=event, groups=pending, roots=sources, support=[order["seal"]])
        for (x, use), q in zip(pairs, paid["checked"], strict=True):
            values = [actual[k-1] for k in x["sites"]]
            outcome = observe(x, use, values)
            require(q["purpose"] == use["purpose"] and q["state"] == "measured" and
                    q["outcome"] == outcome and q["comparison"] == compare(x, use, values), "unbound factor check")
            if outcome["comparisons"] is not None:
                out.update(factor_verify_calls=1, factor_verify_chosen=outcome["comparisons"],
                           factor_verify_fixed=outcome["counts"][0])
            for part, result in zip(use["layers"], outcome["verdicts"], strict=True):
                out["factor_need_"+part["need"]] += 1
                out["factor_scope_"+part["scope"]] += 1
                out["factor_recursive"] += len(part["trace"]) > 1
                out["factor_answered"] += result is not None
                out["factor_correct"] += result is True
            if retain:
                self.rows[use["id"]].append(dict(event=event, group=group, binding=use["binding"],
                                                 readings=x["readings"], allowed=outcome["allowed"]))
                for p, check in zip(use["edits"], q["edits"], strict=True):
                    self.verify_edit(x, p, check, event, group, values, out, plan["at"]+1)
            else:
                require(not q["edits"], "retention while disabled")
        if self.version >= 5:
            from scripts.v22_factor_bindings import verify_binding
            require(out["factor_verify_calls"] or not any(timings.values()), "charged absent verification")
            if self.version >= 6:
                from scripts.v22_binding_semantics import resolve
                if retain and separate == "separate" and order["mode"] != "no_failure":
                    resolve(self, pairs, paid["distinctions"], actual, event, group, plan["at"]+1, out)
                else:
                    require(not paid["distinctions"], "unconfirmed discrimination")
            if self.version >= 8:
                from scripts.v22_binding_obligations import settle_read
                issued = plan["wake"] if retain and order["mode"] != "no_failure" else None
                settle_read(self, issued, paid["wake"], out)
            verify_binding(self, paid["binding"], plan["at"]+1, retain and order["mode"] != "no_failure", out, order)
        if separate == "separate" and any(p["generated"] for _, u in pairs for p in u["edits"]):
            a, b = surface["proposed"], surface["removed"]
            if a is not None and b is not None:
                out["factor_transfer_compared"] += 1
                out["factor_transfer_frame_net"] += int(a == 0)-int(b == 0)
                out["factor_transfer_cell_net"] += b-a
        return dict(out)

    def verify_edit(self, x, p, check, event, group, actual, out, at):
        index, key = p["index"], p["id"]
        require(key == check["id"], "swapped scope")
        self.issued[key] = event
        sample = [a == b and a != c for a, b, c in zip(actual, x["images"][index-1], x["images"][0], strict=True)]
        ext = p.get("extension")
        proof = (ext or {}).get("proof")
        if ext:
            x = dict(x, extra=ext["columns"])
            if proof and proof["port"]:
                out["factor_new_readings"] += 1
                for (row, _), column in zip(self.training[key], proof["columns"], strict=True):
                    row["extra"] = row.get("extra", []) + [column]
        else:
            x = dict(x)
        self.training[key].append((x, sample))
        inputs = mask_inputs(x, index)
        if self.version >= 2:
            core = obstruction(self.training[key], index)
            blocked = bool(core and (self.language.get(key, (None, None, False))[2] or
                                     proof and proof["port"] is None))
            if self.version >= 6:
                old = self.language.get(key)
                blocked_on = ((old[3] if old else None) if proof is None else
                              proof["key"] if proof["port"] is None else None) if core else None
                blocked = blocked_on is not None
                self.language[key] = (ext or {}).get("ports", []), core, blocked, blocked_on
            else:
                self.language[key] = (ext or {}).get("ports", []), core, blocked
            require(check["obstruction"] == core and check["blocked"] is blocked
                    and bool(core) == (check["state"] == "reading"), "changed expression obstruction")
        else:
            core = obstruction([(x, sample)], index)
            require(check["core"] == [i for _, i in core] and bool(core) == (check["state"] == "reading"),
                    "changed expression failure")
        taken = self.solver.get(key, [])
        surviving = [g for g in taken if evaluate(x, index, g)[0] == sample]
        self.solver[key] = surviving
        if not surviving:
            self.programs.pop(key, None)
        elif len(surviving) < len(taken):
            self.programs[key] = digest([event, key, surviving])
        self.witnesses[key][at] = dict(roots={event, group}, x=x, truth=sample, program=p["program"])
        out["factor_edit_"+check["state"]] += 1
        if check["state"] == "repaired":
            programs = [g for g in check["proof"]["programs"] if all(evaluate(f, index, g)[0] == target
                        for f, target in self.training[key])]
            require(programs, "no fitting relation")
            self.solver[key] = programs
            self.programs[key] = digest([key, event, check["proof"]["signature"], programs])
        elif check["state"] == "reading":
            self.solver[key] = []
            self.programs.pop(key, None)
        elif check["state"] == "refuted":
            self.solver[key] = []
            self.programs.pop(key, None)
        changed = None
        if p["generated"]:
            g = p["generated"]
            correct = evaluate(x, index, g["graph"])[0] == sample
            self.tested[key] = g["id"]
            def errors(v):
                return None if v is None else sum(i != j for i, j in zip(v, actual, strict=True))
            changed = dict(id=g["id"], correct=correct, errors=errors(g["image"]), removed=errors(g["without"]))
            if not correct:
                self.retired.add((key, g["id"]))
            out["factor_rebuilt"] += 1
            out["factor_opportunities"] += g["opportunity"]
        require(digest(changed) == digest(check["changed"]), "unverified child result")
        teaching = check["teaching"]
        if teaching:
            w = teaching["ticket"]
            observations = self.witnesses[key]
            train = [observations[t] for t in w["training"]]
            roots = set().union(*(e["roots"] for e in train))
            require(w["parent"] == key and w["training"] == sorted(set(w["training"]))
                    and max(w["training"]) < w["issued"] < w["settled"] == at
                    and roots.isdisjoint((event, group)) and w["roots"] == sorted(roots | {event, group})
                    and taken == surviving == [w["replacement"]] and p["program"] and p["old"] is not None
                    and all(evaluate(q["x"], index, w["replacement"])[0] == q["truth"] for q in train)
                    and any(evaluate(q["x"], index, w["old"])[0] != q["truth"] for q in train),
                    "unsupported correction or reused confirmation")
            if self.version >= 5:
                from scripts.v22_factor_bindings import verify_teaching
                verify_teaching(self, teaching, p, len(inputs), out)
            elif teaching["state"] == "generated":
                prior = next(h for h in teaching["parents"] if h != key)
                left = self.parents[(p["schema"], prior, w["ancestor"])]
                rule = induction(left, w, len(inputs), [self.rules[i] for i in teaching["lineage"]])
                require(rule["id"] not in self.rules and all(teaching[k] == v for k, v in rule.items() if k != "body"),
                        "unproved or repeated generation")
                self.rules[rule["id"]] = self.live[p["schema"]] = rule
                if not (p.get("extension") or {}).get("ports"):
                    self.published[p["schema"]] = rule
                del self.parents[(p["schema"], prior, w["ancestor"])]
                out["factor_learned"] += 1
            else:
                require(teaching["state"] == "waiting", "unknown teaching claim")
                self.parents[(p["schema"], key, w["ancestor"])] = w
