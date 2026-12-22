"""Reconstruct quantifier guards and their real calls using every original row."""

from itertools import product

from scripts.v19_discovery import checked_discovery_sources
from scripts.v20_target_audit import require
from scripts.v21_cover_revisions import interface, truth_losses
from scripts.v21_generator_lineage import active_material, unique
from tests.bench.v14_computation_process import canonical, digest


def _parent_reads(parent):
    return [*parent["reads"], *parent["claims"], parent["generator"]["definition"]]


def _dependencies(t):
    return [t["id"], t["owner"], *t["reads"], *t["groups"]]


def _pool(basis, ledger, invalid):
    pending = []
    for k in sorted(ledger):
        if not k.startswith("reader/"):
            continue
        item = ledger[k]
        if (item["basis"] != basis or item["status"] != "comparison"
                or not invalid.isdisjoint(item["reads"])):
            continue
        adopted = ledger.get("fold/" + item["id"])
        if not adopted:
            pending.append(item)
        elif (adopted["status"] == "adopted" and adopted["basis"] == basis
              and adopted["sequence"] > item["sequence"] and invalid.isdisjoint(adopted["reads"])):
            return item, adopted
    return min(pending, key=lambda c: (c["sequence"], c["id"]), default=None), None


def _inputs(record, groups, invalid, excluded, wanted):
    seen = set(excluded)
    for r in record["interventions"]:
        for s in (r.get("discovery") or {}).get("sources", ()):
            m = s["material"]
            uid = digest(m)
            require(uid == s["definition"], "Changed source for a learned row operation")
            if (m["family"] != "numeric_guard" or "receipt" not in m
                    or "role_cover" in m["receipt"] or not m["reads"]):
                continue
            proof = m["proof"]
            rows = [v["columns"] for v in proof["requirements"]]
            if (not 2 <= len(rows) <= 64 or not rows[0] or any(row != rows[0] for row in rows)
                    or len(proof["selected"]) != 1 or len(proof["deletion"]) != 1
                    or proof["status"] != "covered" or proof["unresolved"]):
                continue
            refs = unique([m["event"], *m["reads"]])
            origins = {groups.get(k) for k in refs}
            if None in origins or not origins.isdisjoint(seen):
                continue
            target = dict(id=uid, owner=f"discovery-source/numeric_guard/{uid}",
                          reads=refs, groups=sorted(origins))
            if not invalid.isdisjoint(_dependencies(target)):
                continue
            checked_discovery_sources([m], ())
            require(len({r["source"] for r in proof["requirements"]}) == len(rows)
                    and all(type(v) is int for row in m["pairs"] for pair in row for v in pair)
                    and all(type(x) is int for row in rows for x in row)
                    and type(proof["selected"][0]) is int and type(proof["deletion"][0]["column"]) is int,
                    "Unbound row occurrence or column")
            yield target, m
            seen.update(origins)
            wanted -= 1
            if not wanted:
                return


def _trials(inputs):
    trials = []
    for target, m in inputs:
        for kind, fold in (("all", all), ("any", any)):
            for keep, drop in ((1, 2), (None, 1)):
                proof = m["proof"]
                observations = {}
                for selection in (proof["selected"], []):
                    truth = [bool(set(selection) & set(r["columns"])) for r in proof["requirements"]]
                    pair = (truth[keep - 1] if keep else fold([]), truth[drop - 1])
                    observations[pair] = selection
                witness = next((s for pair, s in observations.items() if fold(pair) != pair[0]), None)
                trials.append(dict(id=target["id"], reader=dict(kind=kind, threshold=1), keep=keep, drop=drop,
                                   feasible=[p in observations for p in product((False, True), repeat=2)],
                                   accepted=witness is None, counterexample=witness))
    return trials


def _program(parent):
    rules = []
    for kind in ("all", "any"):
        condition = truth_losses(dict(kind=kind, threshold=1))
        guard = dict(version=2, interface=interface(), scope="equal_rows", condition=condition)
        rules.append(dict(kind=kind, condition=condition, method=digest(guard)))
    body = dict(version=1, operation="equal_row_fold", parent=parent["generator"]["definition"], rules=rules)
    return dict(body=body, definition=digest(body))


def _derivation(parent, program, trials):
    """Enumerate every Boolean bijection and check the empty fold as well."""
    body = parent["generator"]["body"]
    source = body["rule"]
    guard = dict(version=source["version"], interface=interface(),
                 condition=truth_losses(dict(kind="all", threshold=1)))
    if source["version"] == 2:
        guard["scope"] = "equal_rows"
    require(body["solver"] == "learned" and type(source["version"]) is int
            and source["version"] in (1, 2) and source["reader"] == dict(kind="all", threshold=1)
            and source["condition"] == guard["condition"] and source["method"] == digest(guard),
            "Different source for fold transport")
    pairs = list(product((False, True), repeat=2))
    steps = []
    for rule in program["body"]["rules"]:
        kind = rule["kind"]
        fold = {"any": any, "all": all}[kind]
        valid = []
        for values in ((False, True), (True, False)):
            if all(values[all(args)] == fold(values[x] for x in args)
                   for n in range(3) for args in product((False, True), repeat=n)):
                valid.append(values)
        require(len(valid) == 1, "No unique fold transport")
        values, = valid
        indices = [1+pairs.index((values[a], values[b])) for a, b in pairs]
        require(rule["condition"] == sorted(indices[j-1] for j in source["condition"]),
                "Changed transported deletion guard")
        examples = sum(t["reader"]["kind"] == kind for t in trials)
        steps.append(dict(kind=kind, flip=values[False], indices=indices, method=rule["method"], examples=examples))
    return dict(version=1, source=source["method"], inherited=True, inversions=0, work=0, steps=steps)


def _answers(m):
    proof = m["proof"]
    selected = proof["selected"]
    answers = []
    for outer, inner in product(("any", "all"), ("all", "any")):
        fold = all if outer == "all" else any
        combine = all if inner == "all" else any

        def read(omit):
            return fold(combine(a != b for j, (a, b) in enumerate(row, 1) if j in selected and j != omit)
                        for row in m["pairs"])

        if read(None) and not any(read(j) for j in selected):
            answers.append(dict(op="different", outer=outer, inner=inner))
    return answers


def _timed(row):
    result = row.copy()
    for field in ("elapsed_ns", "allocated"):
        value = result.pop(field)
        require(type(value) is int and value >= 0, "Invalid reader price")
    return result


def _actual_reads(record, definition):
    sources = record["discovery"]["sources"]
    if {m["family"] for m in sources} != {"numeric_guard", "count_decoder"}:
        return []
    checked_discovery_sources(sources, ())
    calls = []
    for m in sources:
        proof = m["proof"]
        rows = [r["columns"] for r in proof["requirements"]]
        if len(rows) >= 2 and all(r == rows[0] for r in rows):
            calls.append(dict(id=digest(m), program=definition, rows=len(rows), supplied=1,
                              original=digest(proof), answers=_answers(m)))
    return calls


def expected_revision(record, parent, ledger, groups, invalid):
    basis = digest(active_material(parent))
    scope = dict(game=record["game"], window=record["id"], revision=record["revision"], cutoff=record["raw_cutoff"])
    prefix = dict(version=1, basis=basis, scope=scope)
    if record["cognition"]["open"]:
        return dict(prefix, status="open_receipts")
    if not parent["claims"]:
        return dict(prefix, status="missing_parent")
    if not invalid.isdisjoint(_parent_reads(parent)):
        return dict(prefix, status="withdrawn")
    program = _program(parent)
    claim, proof = _pool(basis, ledger, invalid)
    if claim is None:
        inputs = list(_inputs(record, groups, invalid, parent["groups"], 2))
        roots = [dict(target=t, proof=digest(m["proof"])) for t, m in inputs]
        if len(inputs) < 2:
            return dict(prefix, status="insufficient_roots", roots=roots)
        offer = dict(prefix, roots=roots, trials=_trials(inputs), status="proposed",
                     permission="comparison", program=program)
        if "derivation" in record["discovery"]["reader_revision"]:
            offer["derivation"] = _derivation(parent, program, offer["trials"])
        uid = digest(offer)
        if uid in invalid or program["definition"] in invalid:
            return dict(prefix, roots=roots, status="withdrawn")
        return dict(offer, id=uid)
    require(claim["definition"] == program["definition"], "Stale executable reader")
    prefix["claim"] = claim["id"]
    if proof:
        return dict(prefix, status="adopted", validation=proof["record"],
                    calls=_actual_reads(record, claim["definition"]))
    test = next(_inputs(record, groups, invalid, claim["groups"], 1), None)
    if test is None:
        return dict(prefix, status="no_independent_target")
    target, m = test
    answers = _answers(m)
    base = dict(method=None, supplied=len(m["pairs"]), answers=answers)
    trial = dict(method=claim["definition"], supplied=1, answers=answers)
    require(any(a["outer"] == "any" for a in answers), "No genuine existential witness")
    return dict(prefix, status="verified", proof=digest(m["proof"]), target=target, arms=[base, trial, base])


def verify_reader(record, parent, ledger, groups, invalid):
    report = record["discovery"]["reader_revision"].copy()
    require(not _timed(report.pop("price")), "Unexpected reader cost fields")
    for field in ("arms", "calls"):
        if field in report:
            report[field] = [_timed(row) for row in report[field]]
    expected = expected_revision(record, parent, ledger, groups, invalid)
    require(canonical(report) == canonical(expected), "Changed row operation, training, comparison or real read")
    return expected


def publish_reader(next_state, results, previous, parent, record, ref, event, sequence, groups, invalid):
    actual = record["discovery"].get("reader_revision") or {}
    if (actual.get("status") not in ("proposed", "verified")
            or canonical(record["discovery"]["generator"]["active"]) != canonical(active_material(parent))):
        return
    # The immutable window was checked on creation. A new withdrawal
    # between it and this settlement may change the first usable target.
    evidence = [r["target"] for r in actual.get("roots", ())]
    if "target" in actual:
        evidence.append(actual["target"])
    if any(not invalid.isdisjoint(_dependencies(target)) for target in evidence):
        return
    p = expected_revision(record, parent, previous, groups, invalid)
    if p["status"] != actual["status"]:
        return
    verify_reader(record, parent, previous, groups, invalid)
    if p["status"] == "proposed":
        uid, definition = p["id"], p["program"]["definition"]
        blocked = sorted(set(parent["groups"]).union(*(r["target"]["groups"] for r in p["roots"])))
        reads = unique([*_parent_reads(parent), uid, definition, ref,
                        *(d for r in p["roots"] for d in _dependencies(r["target"]))])
        key, status, kind = "reader/" + uid, "comparison", "reader"
    else:
        uid = p["claim"]
        claim = previous["reader/" + uid]
        if claim["sequence"] >= record["source_sequence"]:
            return
        definition = claim["definition"]
        blocked = sorted(set(claim["groups"]) | set(p["target"]["groups"]))
        reads = unique([*claim["reads"], ref, *_dependencies(p["target"])])
        key, status, kind = "fold/" + uid, "adopted", "reader_adoption"
    if key not in next_state and invalid.isdisjoint(reads):
        receipt = dict(id=uid, record=ref, status=status)
        next_state[key] = dict(receipt, basis=p["basis"], definition=definition, groups=blocked,
                               reads=reads, claimed=event, sequence=sequence)
        results.append(dict(receipt, kind=kind))
