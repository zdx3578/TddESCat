"""Replay edits using uncompressed rows. A source id is verified by the caller."""
from itertools import product

from scripts.v19_method_order import checked_generator, generator_body, replay_order
from tests.bench.v14_computation_process import canonical, digest


def interface():
    return dict(before=[1, 2], interface=[1], after=[1], restore=[1, 2], check=[1, 2], distinct=True)


def truth_losses(reader):
    def read(values):
        return {"all": all, "any": any, "count": sum, "weighted": tuple}[reader["kind"]](values)

    return [i for i, (k, d) in enumerate(product((False, True), repeat=2), 1) if read((k, d)) != read((k,))]


def replay_trials(roots, max_pairs=2048):
    seen, trials, work = set(), [], 0
    for root in roots:
        reader = root["reader"]
        changed = truth_losses(reader)
        for i, k in enumerate(root["rows"], 1):
            for j, d in enumerate(root["rows"], 1):
                if i == j:
                    continue
                if work >= max_pairs:
                    return dict(status="work_limit", trials=trials, work=work)
                work += 1
                domain = sorted(set(k) | set(d))
                if len(domain) > 10:
                    continue
                witnesses = {}
                for mask in range(1 << len(domain)):
                    chosen = [v for ix, v in enumerate(domain) if mask & (1 << ix)]
                    a, b = (len(set(row).intersection(chosen)) >= reader["threshold"] for row in (k, d))
                    witnesses.setdefault(1 + 2*int(a) + int(b), chosen)
                feasible = [p in witnesses for p in range(1, 5)]
                key = root["id"], digest(reader), tuple(feasible)
                if key in seen:
                    continue
                seen.add(key)
                first = next((c for q, c in witnesses.items() if q in changed), None)
                trials.append(dict(id=root["id"], reader=reader, keep=i, drop=j, feasible=feasible,
                                   accepted=first is None, counterexample=first))
    return dict(status="observed", trials=trials, work=work)


def replay_repetitions(roots):
    trials = []
    for root in roots:
        rows = root["rows"]
        if (len(rows) < 2 or not rows[0] or any(r != rows[0] for r in rows)
                or root["reader"] != dict(kind="all", threshold=1)):
            raise ValueError("Unwitnessed repeated obligation")
        for keep, drop in ((1, 2), (None, 1)):
            # A universal reader accepts the empty conjunction. A remaining
            # copy still rejects the empty selection.
            reachable = {(bool(x) if keep else True, bool(x)) for x in ([], rows[0])}
            losses = [v for v in reachable if all(v) != v[0]]
            trials.append(dict(id=root["id"], reader=root["reader"], keep=keep, drop=drop,
                               feasible=[v in reachable for v in product((False, True), repeat=2)],
                               accepted=not losses, counterexample=[] if losses else None))
    return dict(status="observed", trials=trials, work=len(trials))


def checked_deletion(samples, method):
    roots = sorted(set.intersection(*({s["id"] for s in samples if s["accepted"] is status}
                                     for status in (True, False))))
    reader = samples[0]["reader"]
    required = truth_losses(reader)
    body = dict(version=1, interface=interface(), condition=required)
    repeated = any(s["keep"] is None for s in samples)
    if repeated:
        body.update(version=2, scope="equal_rows")
    if (len(roots) < 2 or method["status"] != "generated" or method["roots"] != roots
            or canonical(method["body"]) != canonical(body) or method["definition"] != digest(body)
            or any(s["keep"] == s["drop"] or truth_losses(s["reader"]) != required
                   or s["accepted"] != (not any(s["feasible"][i-1] for i in required)) for s in samples)):
        raise ValueError("Unbound deletion, unsupported roots, or wrong implication")
    if any(not any(not s["accepted"] and [i for i in required if s["feasible"][i-1]] == [col]
                   for s in samples) for col in required):
        raise ValueError("Missing counterexample to a weaker edit")
    rule = dict(version=body["version"], reader=reader, condition=required, method=digest(body))
    if repeated:
        rule["scope"] = "equal_rows"
    return rule


def checked_controls(problem, controls, rule, knowledge, budget=10000, *, support=False, parent=None):
    if controls["status"] != "equivalent":
        raise ValueError("Inconclusive arms cannot certify equivalence")
    base = dict(version=1, programs=[dict(op=o, outer="all", inner="any") for o in ("equal", "different")],
                sources=[])
    choices = [(False, False), (True, False), (False, True), (True, True), (False, False)]
    from scripts.v14_public_diagnosis_audit import preservation_problem
    if support:
        from scripts.v14_public_validation import minimal_distinction_cover
        rows = problem["strategies"]
        losses = [[i for i, n in enumerate(problem["needs"], 1) if n["support"] not in s["retained"]]
                  for s in rows]
        expected = minimal_distinction_cover(losses, [s["event"] for s in rows])
    else:
        _, expected = preservation_problem(problem["needs"], problem["strategies"])
    for (updated, edited), arm in zip(choices, [*controls["arms"], controls["removed"]], strict=True):
        method = knowledge if updated else base
        source = parent or generator_body()
        g = dict(source, solver="learned", rule=rule) if edited else source
        checked_generator(problem, dict(arm, primary="default_order" if updated else "base_search"), g, budget,
                          support=support)
        paths = replay_order(problem, {}, cold=not updated, body=g, version=5, budget=budget, support=support)[1]
        if (arm["updated"] is not updated or arm["has_edit"] is not edited
                or arm["definition"] != digest(method) or arm["status"] != "verified"
                or type(arm["elapsed_ns"]) is not int or arm["elapsed_ns"] < 0
                or canonical(arm["solution"]) != canonical(dict(program=paths[-1]["program"], cover=expected))):
            raise ValueError("A comparison arm changed its parent or outcome")


def revision_roots(record, groups, excluded=()):
    materials = list(record["discovery"]["sources"])
    for row in record["interventions"]:
        for source in (row.get("discovery") or {}).get("sources", ()):
            if digest(source["material"]) != source["definition"]:
                raise ValueError("Revision source was replaced")
            materials.append(source["material"])
    pool, repeated, pair = [], [], []
    allow_copies = record["discovery"]["generator"]["version"] in (2, 3)
    for m in materials:
        if ("receipt" not in m or "role_cover" in m["receipt"]
                or m["family"] not in ("numeric_guard", "count_decoder")):
            continue
        reads = list(dict.fromkeys([m["event"], *m["reads"]]))
        ancestry = {groups.get(r) for r in reads}
        if None in ancestry or not ancestry.isdisjoint(excluded):
            continue
        rows = [r["columns"] for r in m["proof"]["requirements"]]
        if not 2 <= len(rows) <= 64 or any(not row or sorted(set(row)) != row for row in rows):
            continue
        copies = all(r == rows[0] for r in rows)
        if copies and (not allow_copies or pair):
            continue
        if not copies and not any(set(k) < set(d) for k in rows for d in rows):
            continue
        identity = digest(m)
        root = dict(id=identity, reads=reads, groups=sorted(ancestry), reader=dict(kind="all", threshold=1),
                    owner=f"discovery-source/{m['family']}/{identity}", rows=rows)
        selected = repeated if copies else pool
        for prior in selected:
            if ancestry.isdisjoint(prior["groups"]):
                if not copies:
                    return [prior, root]
                pair = [prior, root]
                break
        if not any(p["groups"] == root["groups"] for p in selected):
            selected.append(root)
    return pair or pool[:1] or repeated[:1]


def checked_proposal(record, groups, active=None):
    from scripts.v21_generator_lineage import original, active_material

    discovery = record["discovery"]
    certificate = discovery["generator"]
    active = active or original()
    live = certificate["version"] == 3
    if live and canonical(certificate["active"]) != canonical(active_material(active)):
        raise ValueError("Wrong proposal ancestor")
    base = active["generator"]["body"]
    parent = digest(base)
    if (record["phase"] != "settled" or record["frozen"] or discovery["version"] != 5
            or certificate["parent"] != parent or type(certificate["version"]) is not int
            or certificate["version"] not in (1, 2, 3) or not live and active["claims"]):
        raise ValueError("Changed generator parent or eligibility")
    actual = certificate["proposal"]
    if record["cognition"]["open"]:
        if actual != dict(status="open_receipts"):
            raise ValueError("An unsettled window proposed a revision")
        return
    scope = dict(game=record["game"], cutoff=record["raw_cutoff"], window=record["id"], revision=record["revision"])
    roots = revision_roots(record, groups, active["groups"])
    expected = dict(version=1, parent=parent, scope=scope, roots=roots, status="insufficient_roots")
    if live:
        expected.update(version=2, ancestors=active["claims"])
    if len(roots) == 2:
        copies = all(len({tuple(row) for row in r["rows"]}) == 1 for r in roots)
        evidence = replay_repetitions(roots) if copies else replay_trials(roots)
        expected.update(evidence=evidence, status=evidence["status"])
        if evidence["status"] == "observed":
            samples = evidence["trials"]
            positive = {r["id"] for r in samples if r["accepted"]}
            negative = {r["id"] for r in samples if not r["accepted"]}
            if len(positive & negative) < 2:
                expected.update(status="insufficient_roots")
            else:
                method = actual["method"]
                rule = checked_deletion(samples, method)
                if set(method) != {"status", "body", "definition", "roots"}:
                    raise ValueError("Unexpected edit parameters")
                if base["solver"] == "original" or (base["solver"] == "learned" and
                                                     base["rule"]["version"] == 2 and rule["version"] == 1):
                    child = dict(base, solver="learned", rule=rule)
                    expected.update(status="proposed", method=method, permission="comparison",
                                    child=dict(body=child, definition=digest(child)))
                    expected["id"] = digest(expected)
                else:
                    expected.update(status="no_extension", method=method)
    if canonical(expected) != canonical(actual):
        raise ValueError("Generator proposal differs from frozen independent roots")


def checked_revision_window(record, groups, previous):
    from scripts.v21_generator_lineage import parent_from_records

    d = record["discovery"]
    active = parent_from_records(d["generator"], previous)
    checked_proposal(record, groups, active)
    probe = d["generator"]["probe"]
    if d["learning"] != "generated":
        if probe != dict(status="missing_knowledge"):
            raise ValueError("Generator comparison without knowledge")
        return
    if probe == dict(status="no_independent_target"):
        return
    claim = probe["claim"]
    source = previous[claim["record"]]
    p = source["discovery"]["generator"]["proposal"]
    if (probe["status"] != "compared" or source["game"] != record["game"] or claim["status"] != "comparison"
            or p["status"] != "proposed" or p["id"] != claim["id"] or source["id"] != claim["window"]
            or not source["source_sequence"] < claim["sequence"] < record["source_sequence"]):
        raise ValueError("Stale or uncommitted modification")
    if p["parent"] != active["generator"]["definition"] or p.get("ancestors", []) != active["claims"]:
        raise ValueError("Probe compared a stale parent")
    blocked = {g for r in p["roots"] for g in r["groups"]} | set(active["groups"])
    incoming = [r[k] for r in record["interventions"] for k in ("event", "before")]
    incoming.extend(ref for src in d["sources"] for ref in [src["event"], *src["reads"]])
    if any(groups.get(ref) is None or groups[ref] in blocked for ref in incoming):
        raise ValueError("Target and revision share confirmation ancestors")
    task = next(t for t in [*record["preservation_problems"], *d["menu"]["problems"]]
                if t["status"] in ("new_requirement", "reuse_available"))
    if task["cohort"] != probe["cohort"]:
        raise ValueError("Changed held-out target")
    rule = p["child"]["body"]["rule"]
    knowledge = dict(version=1, programs=[dict(op="different", outer="all", inner="any")],
                     sources=sorted(digest(s) for s in d["sources"]))
    checked_controls(task, probe["controls"], rule, knowledge, parent=active["generator"]["body"])
