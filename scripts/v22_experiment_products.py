"""Verify query-supported finite products by their complete matching columns."""
from scripts.v22_experiment_definitions import collision, fibre
from scripts.v22_operational import require

READ_BUDGET = 65536
COMMAND_BUDGET = 8 * READ_BUDGET


def rebind(inputs, ports, data, answers):
    """Construct keys straight from old observations. A row id is never a reading."""
    cols = []
    for k in inputs:
        if k < 0:
            if -k > len(answers):
                return None
            cols.append([-1]*(-k)+answers[:len(answers)+1+k])
        else:
            if k not in ports:
                return None
            cols.append(data[:, ports.index(k)].tolist())
    return list(zip(*cols, strict=True))


def problem(ports, table, request, spec, canonical, budget):
    direct = spec["inputs"]+spec["ordered"]["trace"]
    if (canonical and canonical["eligible"]) or any(
            x["proof"]["eligible"] and x["proof"]["body"] for x in direct):
        return None
    answers, exact = request["answers"], spec["exact"]
    n = len(answers)
    classes = {}
    for k, col in zip(ports, table.T, strict=True):
        classes.setdefault(bytes(col), k)
    fields = [(k, list(col)) for col, k in classes.items()]
    stages, alternatives = [], []
    left = budget
    depths = [0, max(exact)-1] if exact and max(exact) > 1 else [0]
    for depth in depths:
        misses = []
        state = dict(depth=depth, complete=False, rejected=misses)
        stages.append(state)
        cost = depth*(n+1)
        if cost > left:
            left = 0
            break
        left -= cost
        for k in range(1, depth+1):
            fields.append((-k, [-1]*k+answers[:n+1-k]))
        completed = True
        # For each row, no column unequal to the current query can occur in
        # a supporting key. Check sufficiency of all permissible columns
        # directly. Then reconstruct the producer's smaller witness.
        proven = set()
        for j in exact:
            if answers[j-1] in proven:
                continue
            allowed = [(k, col) for k, col in fields if col[j-1] == col[-1]]
            full = list(zip(*(col for _, col in allowed), strict=True)) if allowed else [()]*(n+1)
            pair = collision(full[:-1], answers)
            chosen = []
            keys = [()]*(n+1)
            while (cut := collision(keys[:-1], answers)) is not None:
                a, b = cut
                index = next((i for i, (_, col) in enumerate(fields)
                              if col[j-1] == col[-1] and col[a-1] != col[b-1]), None)
                charge = len(fields) if index is None else index+1
                if charge > left:
                    left = 0
                    completed = False
                    break
                left -= charge
                if index is None:
                    require(pair is not None, "lost maximal product")
                    misses.append([j, a, b])
                    break
                if left < n:
                    completed = False
                    break
                left -= n
                chosen.append(index)
                keys = [k+(v,) for k, v in zip(keys, fields[index][1], strict=True)]
            if not completed:
                break
            if cut is not None:
                continue
            require(pair is None, "inconsistent complete product")
            for pos in range(len(chosen)-1, -1, -1):
                cost = n*(len(chosen)-1)
                if cost > left:
                    completed = False
                    break
                left -= cost
                smaller = [k[:pos]+k[pos+1:] for k in keys]
                if collision(smaller[:-1], answers) is None:
                    chosen.pop(pos)
                    keys = smaller
            if not completed:
                break
            proof = fibre(keys[:-1], answers, keys[-1], exact)
            require(proof["status"] == "defined" and j in proof["eligible"] and
                    all(proof["deletions"]), "unverified product basis")
            proven.add(answers[j-1])
            alternatives.append(dict(row=j, inputs=[fields[x][0] for x in chosen], proof=proof))
        state["complete"] = completed
        if not completed or alternatives:
            break
    if not stages[-1]["complete"]:
        status, alternatives = "incomplete", []
    elif not exact:
        status = "missing"
    else:
        status = "split" if len(alternatives) > 1 else "defined" if alternatives else "conflict"
    return dict(status=status, budget=budget, spent=budget-left, stages=stages, alternatives=alternatives)
