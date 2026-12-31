"""Independent reconstruction of visible, pure typed programs."""
from itertools import product

import numpy as np

from scripts.v22_operational import digest, require

VERSION = "typed/visible-pure/1"
RELATION = "finite-relation"
REVISION = "revision-key"


def mask(sort):
    require(sort in ("finite/0", "finite/1", "finite/2", "finite/3"), "wrong finite sort")
    return int(sort[-1])


def restore(body):
    """Recover the original operand order, not just an equal output."""
    wire = []
    for n in body["nodes"]:
        if body["handler"] == REVISION:
            wire.append(dict(name=n["op"], slot=n["port"] - 1, args=n["args"], sort=n["result"]))
        else:
            args = ".".join(str(mask(s)) for s in n["inputs"])
            name = "/".join([n["op"], args, str(mask(n["result"])), str(n["axis"])])
            wire.append(dict(symbol=name, port=n["port"], args=n["args"]))
    return wire


def result_sort(body, op, slot, axis, args):
    if op == "input":
        require(not args and axis == 0 and 1 <= slot <= len(body["ports"]), "unbound visible slot")
        return body["ports"][slot-1]["sort"]
    require(slot == 0, "constant injection")
    if body["handler"] == REVISION:
        signature = {"join": ["Key", "Key"], "read": ["Visible"]}
        require(axis == 0 and signature.get(op) == args, "wrong revision sort")
        return "Key"
    operands = list(map(mask, args))
    if op == "image":
        require(axis in (1, 2) and len(args) == 1 and operands[0] & (1 << (axis-1)),
                "absent image axis")
        return "finite/" + str(operands[0] ^ (1 << (axis-1)))
    require(axis == 0, "unexpected coordinate")
    if op == "complement":
        require(len(args) == 1, "wrong complement arity")
        return args[0]
    require(len(args) == 2, "wrong arity")
    a, b = operands
    if op == "meet":
        require(a <= b and ((a, b) != (1, 2) or body["output"] == "finite/3"
                           or any(p["sort"] == "finite/3" for p in body["ports"])), "invented product")
        return "finite/" + str(a | b)
    require(op in ("union", "difference") and a == b, "unknown primitive")
    return args[0]


def verify(proof):
    body = proof["body"]
    ports, nodes = body["ports"], body["nodes"]
    require(body["version"] == VERSION and body["handler"] in (RELATION, REVISION), "unknown semantics")
    require(body["phase"] == "before" or (body["handler"] == RELATION and body["phase"] == "receipt"),
            "wrong phase")
    require(nodes and type(body["root"]) is int and body["root"] == len(nodes)
            and nodes[-1]["result"] == body["output"], "wrong root")
    require(ports and len(set(p["role"] for p in ports)) == len(ports), "unbound role")
    if body["handler"] == RELATION:
        mask(body["output"])
    else:
        require(body["output"] == "Key", "missing revision result")
    for i, p in enumerate(ports, 1):
        require(type(p["slot"]) is int and p["slot"] == i, "missing port")
        if body["handler"] == RELATION:
            mask(p["sort"])
        else:
            require(type(p["role"]) is int and p["role"] == i-1 and p["sort"] == ("Key" if i == 1 else "Visible"),
                    "slot drift")
    reads = [[] for _ in ports]
    uses = [[] for _ in nodes]
    uses[-1] = [dict(consumer=0, port=1, sort=body["output"])]
    for i in range(len(nodes), 0, -1):
        n = nodes[i-1]
        require(all(type(n[k]) is int for k in ("version", "axis", "port")), "non-ordinal slot")
        require(uses[i-1] and n["version"] == 1 and n["effect"] == "pure", "unused or impure call")
        require(all(type(k) is int and 1 <= k < i for k in n["args"]), "future operand")
        arguments = [nodes[k-1]["result"] for k in n["args"]]
        require(n["inputs"] == arguments, "input type mismatch")
        require(n["result"] == result_sort(body, n["op"], n["port"], n["axis"], arguments),
                "wrong result sort")
        for j, k in enumerate(n["args"], 1):
            uses[k-1].append(dict(consumer=i, port=j, sort=arguments[j-1]))
        if n["port"]:
            reads[n["port"]-1].append(i)
    expected = dict(status="verified", body=body, uses=uses, reads=reads, definition=digest(body))
    require(digest(proof) == digest(expected), "changed dependency, sharing or definition")
    return restore(body)


def evaluate(proof, inputs, origin, *, roots, build, roles, phase, domain=None):
    body = proof["body"]
    verify(proof)
    require(roots and all(isinstance(x, str) and x for x in [*roots, origin, build]), "unbound source")
    require([p["role"] for p in body["ports"]] == roles and phase == body["phase"], "wrong binding")
    require(len(inputs) == len(body["ports"]), "unbound arguments")
    live = [(i, value) for i, value in enumerate(inputs, 1) if proof["reads"][i-1]]
    if body["handler"] == RELATION:
        require(domain and len(domain) == 2 and all(type(x) is int and x > 0 for x in domain),
                "missing carrier")
        args = []
        for p, data in zip(body["ports"], inputs, strict=True):
            k = mask(p["sort"])
            size = (domain[0] if k & 1 else 1, domain[1] if k & 2 else 1)
            require(len(data) == size[0]*size[1] and all(type(bit) is bool for bit in data), "incomplete table")
            args.append(np.array(data).reshape(size, order="F"))
    else:
        require(domain is None and all(type(v) is int and v != -1 for _, v in live), "missing key")
        args = inputs
    ops = {"complement": np.logical_not, "union": np.logical_or, "meet": np.logical_and,
           "difference": lambda a, b: a & ~b, "read": lambda x: x, "join": lambda a, b: [a, b]}
    values = []
    for n in body["nodes"]:
        call = [values[j-1] for j in n["args"]]
        if n["op"] == "input":
            values.append(args[n["port"]-1])
        elif n["op"] == "image":
            values.append(call[0].any(axis=n["axis"]-1, keepdims=True))
        else:
            values.append(ops[n["op"]](*call))
    value = values[-1].ravel(order="F").tolist() if body["handler"] == RELATION else values[-1]
    request = dict(definition=proof["definition"], origin=origin, roots=roots, build=build,
                   phase=body["phase"], domain=domain, operands=live)
    return dict(status="checked", value=value, authority=False, application=digest(request), output=digest(value))


def machine(proof, consumer):
    """Enumerate the finite product and compare shortest concrete evidence."""
    body = proof["body"]
    require(consumer in ("agreement", "changed") and body["handler"] == RELATION, "unknown consumer")
    wire = verify(proof)
    require(wire[0] == dict(symbol="input//3/0", port=1, args=[]), "not the unary fragment")
    inner = outer = projected = False
    for i, row in enumerate(wire[1:], 1):
        require(row["args"] == [i] and not row["port"], "not unary")
        if row["symbol"] == "image/3/2/1" and not projected:
            projected = True
        elif row["symbol"] == "complement/3/3/0" and not projected:
            inner = not inner
        elif row["symbol"] == "complement/2/2/0" and projected:
            outer = not outer
        else:
            raise ValueError("unsupported projection")
    require(projected, "no projection")

    def state(word):
        return any(x != inner for x in word), not all(word)

    def sample(word):
        a, b = state(word)
        return bool(a != outer), bool(b != (consumer == "agreement"))

    reached, rows, bad = set(), [], None
    # A word with two Boolean symbols has a representative of length at
    # most two. The independent evaluator does not rely on the BFS queue.
    for width in (1, 2):
        for word in product((False, True), repeat=width):
            q = state(word)
            if q in reached:
                continue
            reached.add(q)
            value, goal = sample(word)
            if bad is None and value != goal:
                bad = word
            rows.append(dict(q=q, word=word, zero=state((*word, False)), one=state((*word, True)),
                             predicted=value, goal=goal))
    representatives = []
    for word in ((False,), (True,), (False, True)):
        value, goal = sample(word)
        representatives.append(dict(word=word, value=value, goal=goal))
    return dict(status="refuted" if bad else "closed", definition=proof["definition"], consumer=consumer,
                query=dict(inner=inner, outer=outer, axis=1), start=[state([False]), state([True])],
                rows=rows, bad=bad, canonical=representatives, authority=False)
