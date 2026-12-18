"""Reconstruct a scoped guard projection from the original Boolean incidence."""

from tests.bench.v14_computation_process import digest


def projection_material(rows, answers, definitions, operands):
    from scripts.v14_public_validation import minimal_distinction_cover

    n, width = len(rows), len(definitions)
    if (not n or not width or len(operands) != n or len(answers) != n or set(answers) != {True, False}
            or any(type(y) is not bool for y in answers)
            or any(len(row) != width or any(type(x) is not bool for x in row) for row in rows)):
        raise ValueError("An unread or incomplete policy view cannot be projected")
    samples = [dict(features=r, expected=y) for r, y in zip(rows, answers, strict=True)]
    original = digest(dict(definitions=definitions, samples=samples, operands=operands))
    full = list(range(1, width+1))
    limit = n*max(2*width+1, 4)
    work = 0
    cuts, sources = [], []
    while True:
        cover = minimal_distinction_cover(cuts, sources)
        chosen = cover["selected"]
        if cover["unresolved"]:
            raise ValueError("The original policy already has an unresolved counterexample")
        prior = {}
        pending = None
        for j, (row, answer) in enumerate(zip(rows, answers, strict=True), 1):
            if work + 1 + len(chosen) > limit:
                pending = dict(stage="partition", row=j)
                break
            work += 1 + len(chosen)
            key = tuple(row[i-1] for i in chosen)
            first = prior.setdefault(key, j)
            if answers[first-1] == answer:
                continue
            if work + width > limit:
                pending = dict(stage="distinction", source=[first, j])
                break
            work += width
            cuts.append([i for i in full if row[i-1] != rows[first-1][i-1]])
            sources.append([first, j])
            break
        else:
            status = "projected" if 0 < len(chosen) < width else "unchanged"
            break
        if pending is not None:
            status = "work_limit"
            break
    # An incomplete scan has no authority to drop even one column.
    selected = chosen if status == "projected" else full
    retained = set(selected)
    features = ["atom_"+str(i) for i in selected]
    request = dict(features=features, samples=[
        dict(features=[r[k-1] for k in selected], expected=y) for r, y in zip(rows, answers, strict=True)])
    return dict(version=1, use="synthesize_guard", domain="observed_policy_rows", input=original, n=n, width=width,
                status=status, selected=selected, deferred=[i for i in full if i not in retained], cover=cover,
                pending=pending, work=work, limit=limit, request=digest(request))


def checked_policy_projection(proof, rows, answers, definitions, operands):
    """Check witnesses and every retained equivalence class, including repeated rows."""
    expected = projection_material(rows, answers, definitions, operands)
    if not isinstance(proof, dict):
        raise ValueError("Missing policy projection")
    retry = proof.get("retry")
    if retry is not None and (expected["status"] != "projected" or retry not in ("no_solution", "unknown")):
        raise ValueError("Unexplained change of policy vocabulary")
    retry_request = None
    if retry is not None:
        full = [f"atom_{i}" for i in range(1, len(definitions)+1)]
        samples = [dict(features=r, expected=y) for r, y in zip(rows, answers, strict=True)]
        retry_request = digest(dict(features=full, samples=samples))
    if digest(proof) != digest(dict(expected, retry=retry, retry_request=retry_request)):
        raise ValueError("Altered policy projection, work, aliases or deletion witness")
    selected = expected["selected"]
    classes = {}
    for row, answer in zip(rows, answers, strict=True):
        key = tuple(row[i-1] for i in selected)
        if classes.setdefault(key, answer) is not answer:
            raise ValueError("Policy projection lost an opposing answer")
    for witness in expected["cover"]["deletion"]:
        i, j = witness["source"]
        changed = [k for k in expected["cover"]["selected"] if rows[i-1][k-1] != rows[j-1][k-1]]
        if changed != [witness["column"]] or answers[i-1] == answers[j-1]:
            raise ValueError("A retained column lost its original distinguishing pair")
    grammar = selected if retry is None else range(1, len(definitions)+1)
    return {f"atom_{i}" for i in grammar}
