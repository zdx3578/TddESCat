"""Independent primitive-level proof grouping and portable port binding."""
from scripts.v22_factor_uses import mask_inputs
from scripts.v22_operational import digest, require


def portable_program(review, step, w, n):
    ports = (step.get("extension") or {}).get("ports", [])
    if not ports:
        return True
    if review.version < 7:
        return False
    m = n-len(ports)
    width = (m+3)//2
    role = step["index"]
    if m < 3 or m % 2 == 0 or not 2 <= role <= width or len(set(map(tuple, ports))) != len(ports):
        return False

    def relocate(i):
        return i if i <= 1 or i > role else 2 if i == role else i+1

    mapped = []
    for a, b in ports:
        if a == b or any(type(v) is not int or v == 0 or v > width for v in (a, b)):
            return False
        mapped.append([relocate(a), relocate(b)])
    for t in [*w["training"], w["settled"]]:
        item = review.witnesses[w["parent"]][t]["x"]
        raw = item["images"]
        inputs = mask_inputs(item, role)
        if len(raw) != width or len(inputs) != n:
            return False
        for j, (a, b) in enumerate(ports):
            if min(a, b) > 0:
                column = [u == v for u, v in zip(raw[a-1], raw[b-1], strict=True)]
                if column != inputs[m+j]:
                    return False
            elif min(a, b) <= -(t//2):
                return False
    return dict(version=1, phase="before", width=width, ports=mapped)


def link_for(review, schema, portable, rule):
    result = {k: v for k, v in rule.items() if k != "body"}
    if review.version >= 7:
        usage = "relation-use/"+digest([schema, rule["definition"], rule["prior"]])
        ids = list(review.editor_paths.get(usage, []))
        require(rule["id"] not in ids, "reused proof path")
        result["proof"] = dict(usage=usage, path_ids=ids+[rule["id"]], portable=portable)
    return result


def transfer_shape(headers, portable):
    if portable is False or headers != [1]*len(headers):
        return None
    n = len(headers)
    if portable is True:
        return n//2 if n >= 3 and n % 2 else None
    width = portable["width"]
    ports = portable["ports"]
    if (portable["phase"] != "before" or portable["version"] != 1 or width < 3
            or not ports or len(set(map(tuple, ports))) != len(ports) or 2*width-3+len(ports) != n):
        return None
    if any(a == b or any(type(i) is not int or i == 0 or i > width for i in (a, b)) for a, b in ports):
        return None
    return width-2


def legal(c):
    return len(c) == 3 and ((1 <= c[0] <= 5 and c[1] == c[2] == -1)
                            or (c[0] == 6 and 0 <= c[1] < 64 and 0 <= c[2] < 64))


def transfer_columns(program, plan, samples, inputs, groups, roots):
    if program is True:
        return [], []
    width = len(inputs[0])
    if len(inputs) != program["width"] or any(len(row) != width for row in inputs):
        return None
    events = []
    lag = max(0, -min(min(pair) for pair in program["ports"]))
    if lag:
        reads = plan["reads"]
        if (lag > len(samples) or len(set(reads)) != len(reads) or reads[-1] != plan["before"]
                or reads != [plan["anchor"]]+[s.event for s in samples]):
            return None
        for sample, ref in zip(samples[-lag:], reads[-lag-1:-1], strict=True):
            if (getattr(sample, "before", None) != ref or not legal(sample.command)
                    or len(sample.prior) != width):
                return None
        events = reads[-lag-1:]
        if any(groups.get(e) is None or e in roots or groups[e] in roots for e in events):
            return None

    def operand(i):
        return inputs[i-1] if i > 0 else list(map(int, samples[i].prior))

    columns = [[x == y for x, y in zip(operand(a), operand(b), strict=True)] for a, b in program["ports"]]
    return columns, events
