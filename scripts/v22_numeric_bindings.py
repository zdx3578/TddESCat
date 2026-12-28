"""Replay only the occupied addresses in the frozen common-action proof."""
from decimal import Decimal
from math import factorial, prod

from scripts.v22_health import identity, require


def count_text(n):
    # A count is a product of factorials. Keep the decimal wire convention
    # even when it is longer than the interpreter's integer conversion limit.
    return str(Decimal(n))


def binding_domains(plan):
    """Lift the signed local blocks to the common sites, preserving their order."""
    ids = {tuple(p): j for j, p in enumerate(plan["sites"], 1)}
    require(len(ids) == len(plan["sites"]) == len(plan["members"]), "ambiguous common sites")
    domains, factors, examples = {}, {}, set()
    evidence = set(plan["sources"])
    for key, (rule, command, move) in enumerate(zip(plan["rules"], plan["bindings"], plan["moves"], strict=True), 1):
        local = [ids.get(tuple(p)) for p in rule["sites"]]
        require(local and command == rule["command"] and None not in local and len(local) == len(set(local))
                and [plan["members"][j-1] for j in local] == rule["members"]
                and evidence.issuperset(rule["sources"]), "detached common binding")
        sources, targets = set(), set()
        width = len(local)
        choices = 1
        groups = {}
        expected = list(range(1, len(ids)+1))
        representative = rule["move"]
        if not representative:
            examples.add(key)
        else:
            require(sorted(representative) == list(range(1, width+1)), "invalid preferred binding")
        for block in rule["blocks"]:
            a, b = block["sources"], block["targets"]
            require(len(a) == len(b) == len(set(a)) == len(set(b)) > 0 and sources.isdisjoint(a)
                    and targets.isdisjoint(b) and all(type(i) is int and 1 <= i <= width for i in a+b),
                    "invalid common matching block")
            sources.update(a)
            targets.update(b)
            choices *= factorial(len(a))
            allowed = tuple(local[j-1] for j in b)
            targets_in_block = set(allowed)
            for i, j in zip(a, b, strict=True):
                chosen = local[representative[i-1]-1] if representative else local[j-1]
                require(chosen in targets_in_block, "incompatible common move")
                origin = local[i-1]
                groups[origin] = allowed
                expected[origin-1] = chosen
        require(len(sources) == width and count_text(choices) == rule["alternatives"] and expected == move,
                "changed common matching count or move")
        domains[key], factors[key] = groups, choices
    return domains, factors, examples


def count_answers(path, question, domains, total, trace=None, *, limit=65536):
    """Reuse a command's chosen edges. Count untouched completions analytically.

    The explicit stack follows the original work budget without Python recursion
    or a Cartesian product. Order matters when the budget ends partway through.
    """
    start, goal = question["start"], question["targets"]
    sizes = [len(c["start"]) for c in question.get("components", [question])]
    width = len(start)
    require(width == len(goal) == sum(sizes) > 0 and min(sizes) > 0, "invalid common occupancy")
    layers = [start] + [[0]*width for _ in path]
    chosen, used = {}, {key: set() for key in set(path)}
    yes = no = 0

    def canonical(state):
        result = []
        for size in sizes:
            result.extend(sorted(state[len(result):len(result)+size]))
        return result

    def branch(t, k, count):
        nonlocal yes, no
        if t == len(path):
            if canonical(layers[t]) == goal:
                yes += count
            else:
                no += count
        elif k == width:
            if trace is not None and canonical(layers[t+1]) != trace[t]:
                no += count
            else:
                yield t+1, 0, count
        else:
            key, site = path[t], layers[t][k]
            edge = key, site
            choices = domains[key].get(site)
            if not choices or edge in chosen:
                layers[t+1][k] = chosen.get(edge, site)
                yield t, k+1, count
                return
            free = sum(v not in used[key] for v in choices)
            for value in choices:
                if value in used[key]:
                    continue
                chosen[edge] = layers[t+1][k] = value
                used[key].add(value)
                yield t, k+1, count//free
                used[key].remove(value)
                del chosen[edge]

    stack, work = [branch(0, 0, total)], 1
    while stack:
        child = next(stack[-1], None)
        if child is None:
            stack.pop()
        elif work >= limit:
            break
        else:
            stack.append(branch(*child))
            work += 1
    remaining = total-yes-no
    status = "conflict" if yes and no else "pending" if remaining else "yes" if yes else "no"
    return dict(status=status, work=work, yes=count_text(yes), no=count_text(no), remaining=count_text(remaining))


def binding_scope(plan):
    """Return a separate conditional scope if the chosen trace is not unanimous."""
    domains, factors, examples = binding_domains(plan)
    path, trace, question = plan["path"], plan["trace"], plan["question"]
    require(path and all(type(key) is int and key in domains for key in path) and len(path) == len(trace)
            and trace[-1] == question["targets"], "invalid common trace")
    total = prod(factors.values())
    large = len(path)*len(question["start"]) > 4096
    if large:
        answer = (dict(status="yes", work=len(path), yes="1", no="0", remaining="0") if total == 1 else
                  dict(status="pending", work=0, yes="0", no="0", remaining=count_text(total)))
    else:
        answer = count_answers(path, question, domains, total)
    require(identity(answer) == identity(plan["answer"]) and answer["status"] != "no",
            "changed common terminal answer")
    if plan["projection"]["fields"]:
        guarantee = dict(status="conditional", reason="dependent_read", work=0)
    elif answer["status"] != "yes":
        guarantee = dict(status=answer["status"], reason="terminal_disagreement", work=0)
    elif all(factors[i] == 1 for i in path):
        guarantee = dict(status="unanimous", reason="unique_binding", work=0)
    elif large:
        guarantee = dict(status="pending", reason="work_limit", work=0)
    else:
        guarantee = count_answers(path, question, domains, total, trace)
        guarantee["reason"] = "all_prefixes"
        if guarantee["status"] == "yes":
            guarantee["status"] = "unanimous"
    require(guarantee["status"] != "no" and identity(guarantee) == identity(plan["purpose"]["guarantee"]),
            "changed common prefix guarantee")
    if guarantee["status"] == "unanimous":
        return None
    require(examples.isdisjoint(path), "example without unanimous common trace")
    return dict(answer=answer, guarantee=guarantee, source=identity(plan))


def check_offer(control, plan):
    """The upstream worker audit verifies the signed request and recomputes its choice."""
    offered = [r for r in control["reports"] if r["status"] == "offered"]
    worker = control["backend"]
    proof, result = worker["input"]["proof"], worker["result"]
    i = result["selected"]-1
    require(len(offered) == 1 and control["purpose"] == "reach" and plan["origin"] == control["before"]
            and all(identity(offered[0][k]) == identity(plan[k]) for k in ("question", "answer", "projection"))
            and offered[0]["search"]["status"] == "reached" and offered[0]["search"]["paths"] == proof["paths"]
            and plan["sources"] and set(plan["sources"]) <= set(control["sources"]) and 0 <= i < len(proof["paths"])
            and proof["paths"][i] == plan["path"] and result["traces"][i] == plan["trace"]
            and proof["moves"] == plan["moves"] and proof["bindings"] == plan["bindings"]
            and proof["initial"] == plan["question"]["start"] and proof["targets"] == plan["question"]["targets"]
            and plan["steps"] and control["command"] == plan["steps"][0]["command"], "detached common worker trace")
