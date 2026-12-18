"""Independent replay of role abstraction and its finite projected keys."""

from scripts.v14_public_validation import minimal_distinction_cover
from scripts.v18_scalar_work import require
from scripts.v19_discovery import checked_discovery_sources
from tests.bench.v14_computation_process import digest


def role_call(head):
    def call(op, *args):
        return dict(kind="Call", operator=op, args=list(args))

    return call("all", call("any", call("different", call(head), call("right"))))


def expected_method(sources, source_digests, groups):
    """Source digests must have been pinned by public receipt replay first."""
    require(checked_discovery_sources(sources, []) == sorted(source_digests) and len(sources) == 2,
            "Unverified role source")
    heads, reads, used = [], [], set()
    for source in sources:
        scope = [source["event"], *source["reads"]]
        ancestors = {groups.get(r) for r in scope}
        require(source["reads"] and all(isinstance(a, str) and a for a in ancestors)
                and ancestors.isdisjoint(used), "Overlapping or missing role ancestry")
        used.update(ancestors)
        reads.extend(scope)
        origins = [r["source"] for r in source["proof"]["requirements"]]
        if source["family"] == "numeric_guard":
            anchor = source["receipt"]["anchor"]
            require(type(anchor) is int and anchor > 0 and all(type(i) is int and i > 0 and i != anchor for i in origins),
                    "Malformed fixed anchor")
            pairs = [(anchor, i) for i in origins]
            heads.append("anchor")
        else:
            require(source["family"] == "count_decoder" and "receipt" in source
                    and all(type(i) is int and type(j) is int and 0 < i < j for i, j in origins),
                    "Malformed row pair")
            pairs = origins
            heads.append("left")
        by_index = {}
        for pair, matrix in zip(pairs, source["pairs"], strict=True):
            for index, values in zip(pair, zip(*matrix, strict=True), strict=True):
                require(all(type(v) is int for v in values) and by_index.setdefault(index, values) == values,
                        "Inconsistent repeated row")
    reads = sorted(set(reads))
    method = dict(version=1, body=role_call(1), parameters=[dict(inputs=[], output="record")],
                  bindings=[[h] for h in heads], calls=[role_call(h) for h in heads],
                  sources=list(map(digest, sources)), reads=reads, origins=[groups[r] for r in reads], groups=sorted(used))
    return dict(status="generated", method=method, definition=digest(method))


def verify_method(sources, source_digests, groups, learned):
    expected = expected_method(sources, source_digests, groups)
    require(digest(learned) == digest(expected), "Changed role program or substitutions")
    return expected


def integer_paths(record):
    def descend(value, prefix):
        if type(value) is int:
            yield prefix
        elif isinstance(value, dict):
            for k, v in value.items():
                yield from descend(v, (*prefix, k))

    return set(descend(record, ()))


def read(value, path):
    for field in path:
        value = value[field]
    return value


def expected_projection(learned, cases, groups):
    """Replay every collision and check the final projection over all rows."""
    method = learned["method"]
    require(digest(method) == learned["definition"] and method["origins"] == [groups.get(r) for r in method["reads"]],
            "Stale generating method")
    reads = sorted({r[k] for r in cases for k in ("event", "before")})
    origins = [groups.get(r) for r in reads]
    require(cases and all(isinstance(a, str) and a for a in origins) and set(origins).isdisjoint(method["groups"])
            and set(reads).isdisjoint(method["reads"]), "Overlapping or missing projection source")
    ports = sorted(set.intersection(*(integer_paths(c["inputs"]) for c in cases)))
    require(ports and all(c["answer"] is not None and c["context"] is not None for c in cases), "Missing inputs")
    cells = [[read(c["inputs"], p) for p in ports] for c in cases]
    cuts, pairs = [], []
    work = 0
    while True:
        cover = minimal_distinction_cover(cuts, pairs)
        if cover["status"] == "unseparated":
            break
        seen = {}
        for j, row in enumerate(cases):
            work += 1
            key = (digest(row["context"]), *(cells[j][k-1] for k in cover["selected"]))
            i = seen.setdefault(key, j)
            if digest(row["answer"]) != digest(cases[i]["answer"]):
                work += len(ports)
                pairs.append([i+1, j+1])
                cuts.append([k+1 for k in range(len(ports)) if cells[i][k] != cells[j][k]])
                break
        else:
            break
    material = dict(method=learned["definition"], call=role_call("representative"), paths=list(map(list, ports)),
                    cover=cover, reads=reads, groups=sorted(set(origins)), origins=origins, input=digest(cases))
    return dict(status=cover["status"], material=material, definition=digest(material), work=work)


def verify_projection(learned, cases, groups, result):
    expected = expected_projection(learned, cases, groups)
    require(digest(result) == digest(expected), "Changed projection, origin, deletion or work")
    material = expected["material"]
    return [tuple(material["paths"][k-1]) for k in material["cover"]["selected"]]


def verify_reads(learned, cases, groups, result, held_out, answers):
    paths = verify_projection(learned, cases, groups, result)
    index = {}
    if result["status"] == "covered":
        for row in cases:
            key = (digest(row["context"]), *(read(row["inputs"], p) for p in paths))
            require(digest(index.setdefault(key, row["answer"])) == digest(row["answer"]), "Conflicting answers")
    live = True
    for test, answer in zip(held_out, answers, strict=True):
        key = (digest(test["context"]), *(read(test["inputs"], p) for p in paths))
        value = index.get(key) if live else None
        status = ("withdrawn" if not live else "unknown" if value is None else
                  "supported" if digest(value) == digest(test["answer"]) else "refuted")
        require(digest(answer) == digest(dict(value=value, status=status)), "Unverified value or missing withdrawal")
        if status == "refuted":
            live = False
    return paths


def checked_paid_role(check, event, receipt, check_at, groups):
    """Rebuild the two source calls and every delivered count proof from
    public frames. No output matrix or eligibility claim is trusted."""
    from scripts.v14_public_prefix import receipt_boundary
    from scripts.v19_discovery import checked_receipt_source

    report = check.get("role_cover")
    require(isinstance(report, dict) and isinstance(report.get("inputs"), list)
            and len(report["inputs"]) == 2, "Missing paid role producer")
    sources = []
    for ref in report["inputs"]:
        source_event, _ = receipt(ref["event"])
        require(source_event["sequence"] < event["sequence"] and source_event["event_id"] == ref["event"],
                "Future role source")
        matches = [r["material"] for r in check_at(ref["event"]).get("discovery_sources", ())
                   if r["definition"] == ref["definition"]]
        require(len(matches) == 1 and digest(matches[0]) == ref["definition"]
                and matches[0]["event"] == ref["event"] and "receipt" in matches[0]
                and "role_cover" not in matches[0]["receipt"], "Lost original role source")
        checked_receipt_source(matches[0], source_event, receipt)
        sources.append(matches[0])
    require([s["family"] for s in sources] == ["numeric_guard", "count_decoder"], "Altered role families")
    learned = expected_method(sources, list(map(digest, sources)), groups)
    before, ref = event["before_ref"], event["event_id"]
    _, prior = receipt(before)
    _, after = receipt(ref)
    require(receipt_boundary(event, prior, after) == "continuous", "Unaligned count projection")
    old = prior["frame"][-1]
    deliveries = []
    published = []
    for phase, new in enumerate(after["frame"], 1):
        rows = sorted((x, y, a, b) for y, (r, s) in enumerate(zip(old, new, strict=True))
                      for x, (a, b) in enumerate(zip(r, s, strict=True)) if a != b)
        old = new
        if not 2 <= len(rows) <= 64:
            continue
        cases = [dict(event=ref, before=before, context=[a, b], inputs=dict(x=x, y=y), answer=[x, y])
                 for x, y, a, b in rows]
        result = expected_projection(learned, cases, groups)
        proof = result["material"]["cover"]
        deliveries.append(dict(phase=phase, definition=result["definition"], work=result["work"],
                               selected=proof["selected"]))
        if len(proof["selected"]) > 1:
            published.append(dict(receipt=dict(phase=phase, role_cover=result["definition"]), proof=proof))
            break
    expected = dict(version=1, reader="count_decoder",
                    inputs=[dict(event=s["event"], definition=digest(s)) for s in sources],
                    method=learned["definition"], deliveries=deliveries)
    outputs = [dict(receipt=r["material"].get("receipt"), proof=r["material"]["proof"])
               for r in check.get("discovery_sources", ()) if r["material"]["family"] == "count_decoder"]
    require(deliveries and digest(expected) == digest(report) and digest(published) == digest(outputs),
            "Changed role deliveries or published count proof")
    return expected
