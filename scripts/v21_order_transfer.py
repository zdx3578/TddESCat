"""Reconstruct pre-action role orders, held-out comparisons and use-specific refutations."""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from itertools import combinations
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import ordered_event_paths, receipt_boundary
from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_computation_process import frame_identity
from tests.bench.v14_numeric_process import components


def require(ok, message):
    if not ok:
        raise ValueError("Held-out order " + message)


def family(game):
    return game.split("-")[0]


def canon(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class Role:
    site: tuple
    key: str
    axes: tuple
    cells: frozenset
    history: tuple = ()
    reads: tuple = ()


@dataclass(frozen=True)
class Sample:
    game: str
    root: str
    event: str
    role: Role
    value: str | None


def role_inputs(prior, action, history, readings):
    code = action["id"]
    require(code in prior["available_actions"] and code in range(1, 7), "illegal intervention")
    frame = prior["frame"][-1]
    regions = components(frame)
    labels = {cell: i for i, (_, points) in enumerate(regions) for cell in points}
    bases = []
    shapes = []
    peers = defaultdict(list)
    point = code == 6
    for color, cells in regions:
        u, v = min(x for x, _ in cells), min(y for _, y in cells)
        key = semantic_digest(sorted((x-u, y-v) for x, y in cells))
        bases.append((u, v))
        shapes.append(key)
        peers[key, color].append((u, v))
    port = "point" if point else "button"
    domain = frozenset(canon("point" if i == 6 else "isolated" if i == 7 else "button")
                       for i in prior["available_actions"])
    symbols = tuple(canon("same_port" if i == code else "point" if i == 6 else "other_button")
                    for i in reversed(history))
    result = {}
    for n, (color, cells) in enumerate(regions):
        if point and (action["x"], action["y"]) not in cells:
            continue
        u, v = bases[n]
        click = [action["x"]-u, action["y"]-v] if point else None
        key = semantic_digest([port, shapes[n], click])
        same = frozenset(canon((x-u, y-v)) for x, y in peers[shapes[n], color] if (x, y) != (u, v))
        adjacent = set()
        sides = defaultdict(list)
        for x, y in cells:
            for i, j in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
                k = labels.get((i, j))
                if k is not None and k != n:
                    adjacent.add(canon((i-u, j-v)))
                    sides[k].append((x-u, y-v, i-x, j-y))
        edges = set()
        for neighbor, contacts in sides.items():
            size = len(regions[neighbor][1])
            edges.add(canon(["focus", "touch", (size > len(cells)) - (size < len(cells)), sorted(contacts)]))
        previous = readings.get((key, code), set())
        memory = frozenset(canon([port, "focus", label]) for label in previous) or None
        axes = frozenset(adjacent), same, domain, frozenset(edges), memory, symbols
        result[min(cells)] = Role(min(cells), key, axes, cells)
    require(bool(result), "missing public component")
    return result


def order_prefix(public, limit, *, confirmed=None):
    """Yield each pre-action input before reading this receipt's response."""
    source = json.loads((public / "arc-source.json").read_bytes())
    game = source["game_id"]
    pins = json.loads((Path(__file__).parents[1] / "config/official-public25-sources.json").read_bytes())
    pin = pins["games"][game]
    require(source["environment"] == "official_offline_http" and source["game_source_sha256"] == pin["source_sha256"]
            and source["metadata_sha256"] == pin["metadata_sha256"] and source["catalog_sha256"] == pins["catalog_sha256"],
            "unrecognized game source")
    previous = None
    prefix = ""
    readings = defaultdict(set)
    supports = defaultdict(set)
    events = []
    history = []
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        if event["sequence"] > limit:
            break
        action = event["action"]
        code = action["id"]
        pending = bool(previous and code in range(1, 7))
        if previous:
            prior = previous[1]
            prefix = semantic_digest(dict(prefix=prefix, game=family(game), levels_completed=prior["levels_completed"],
                                          state=prior["state"], frames=[frame_identity(f) for f in prior["frame"]],
                                          available_actions=prior["available_actions"], action=action))
            if pending:
                roles = role_inputs(prior, action, history, readings)
                if confirmed:
                    clock = tuple(events)
                    roles = {site: replace(r, history=clock, reads=tuple(sorted(supports.get((r.key, code), ()))))
                             for site, r in roles.items()}
                yield dict(game=game, before=previous[0]["event_id"], action=action, root=prefix), roles
        else:
            require(code == 0, "missing initialization")
        check_command_binding(public, event, game, previous=previous)
        current = public_response(public, event)
        require(current["game_id"] == game, "game changed inside prefix")
        if pending:
            first = prior["frame"][-1]
            valid = (receipt_boundary(event, prior, current) == "continuous" and current["state"] == "NOT_FINISHED"
                     and all(len(f) == len(first) and all(len(r) == len(first[0]) for r in f) for f in current["frame"]))
            samples = {}
            accepted = valid and (confirmed is None or confirmed(public, event))
            for site, role in roles.items():
                outcome = None
                if valid:
                    changed = sum(first[y][x] != current["frame"][-1][y][x] for x, y in role.cells)
                    outcome = "retained" if not changed else "replaced" if changed == len(role.cells) else "partial"
                    if accepted:
                        readings[role.key, code].add(outcome)
                        if confirmed:
                            supports[role.key, code].add(event["event_id"])
                samples[site] = Sample(game, prefix, event["event_id"], role, outcome)
            yield None, samples
        if pending and valid:
            history.append(code)
            if confirmed:
                events.append(event["event_id"])
        else:
            supports.clear()
            events.clear()
            history.clear()
            readings.clear()
        previous = event, current


def relation(left, right):
    if left is None or right is None:
        return "unknown"
    if left == right:
        return "equivalent"
    if isinstance(left, tuple):
        lower, upper = left == right[:len(left)], right == left[:len(right)]
    else:
        lower, upper = left < right, right < left
    return "strictly_finer" if lower else "strictly_coarser" if upper else "incomparable"


def minimal_keys(rows):
    if not rows:
        return "missing_output", []
    # Exhaust the 64 sublanguages on the training equivalence classes.
    # Unknown cells are wildcards, including for contradiction checks.
    cells = defaultdict(set)
    for r in rows:
        cells[r.value].add(r.role.axes)
    missing = any(None in r.role.axes for r in rows)
    clauses = set()
    for first, second in combinations(cells.values(), 2):
        for a in first:
            for b in second:
                clauses.add(frozenset(i for i, (x, y) in enumerate(zip(a, b), 1)
                                      if x is not None and y is not None and x != y))
    if frozenset() in clauses:
        return "missing_read" if missing else "inseparable", []
    minima = []
    for n in range(7):
        for key in combinations(range(1, 7), n):
            if any(m.issubset(key) for m in minima):
                continue
            if all(not c.isdisjoint(key) for c in clauses):
                minima.append(frozenset(key))
    status = "missing_read" if missing and clauses else "complete"
    return status, sorted(sorted(key) for key in minima)


def training_set(paths, limit):
    data = {}
    for p in paths:
        for before, samples in order_prefix(p, limit):
            if before is not None:
                continue
            for s in samples.values():
                identity = s.root, s.role.site
                old = data.setdefault(identity, s)
                require((old.role, old.value) == (s.role, s.value), "contradiction in repeated receipt")
    catalog = defaultdict(list)
    for identity in sorted(data):
        s = data[identity]
        catalog[s.role.key].append(s)
    return catalog


def evaluate_vote(target, role, source, keys, revoked, code):
    status, minima = keys
    comparisons = Counter()
    exact, compatible = [], []
    axis_values = {}
    for i, r in source.items():
        require(family(r.game) != family(target), "target rows in training data")
        relations = tuple(relation(x, y) for x, y in zip(r.role.axes, role.axes))
        comparisons[relations] += 1
        if all(x == "equivalent" for x in relations):
            exact.append(i)
        if not ({"incomparable", "strictly_coarser"} & set(relations)):
            compatible.append(i)
            axis_values[i] = {k for k, rel in enumerate(relations, 1) if rel == "equivalent"}
    hypotheses = []
    for key in minima:
        hits = [i for i in compatible if axis_values[i].issuperset(key)]
        if not hits:
            continue
        outcomes = {source[i].value for i in hits}
        require(len(outcomes) == 1, "projection failed to separate observed answers")
        value = next(iter(outcomes))
        inputs = [list(role.axes[k-1]) if k == 6 else sorted(role.axes[k-1]) for k in key]
        addr = semantic_digest([target, code, role.key, key, inputs, value])
        hypotheses.append(dict(key=key, hits=hits, roots=sorted({source[i].root for i in hits}),
                               games=sorted({family(source[i].game) for i in hits}),
                               address=addr, value=value, withdrawn=sorted(revoked.get(addr, ()))))
    values = {h["value"] for h in hypotheses if not h["withdrawn"]}
    state = ("no_source" if not source else "no_joint_match" if not compatible else
             "unresolved" if not minima else "missing_binding" if not hypotheses else
             "withdrawn" if not values else "conflict" if len(values) > 1 else "probe")
    expected = next(iter(values)) if state == "probe" else None
    return dict(key=role.key, site=list(role.site), observed=len(source),
                counts=[dict(axes=list(k), n=v) for k, v in sorted(comparisons.items())],
                comparisons=[len({s.role.axes[i] for s in source.values()}) for i in range(6)],
                exact=exact, compatible=compatible, minimal=minima, separation=status,
                hypotheses=hypotheses, expected=expected, status=state)


def check_vote(p, target, role, source, keys, revoked, code):
    reference = evaluate_vote(target, role, source, keys, revoked, code)
    for fields, reason in (
        (("key", "site", "observed"), "wrong intervention binding"),
        (("counts",), "different six-dimensional comparison"),
        (("comparisons",), "wrong comparison multiplicity"),
        (("exact", "compatible"), "lost or spliced a role"),
        (("minimal", "separation"), "changed joint projection"),
        (("hypotheses", "expected", "status"), "changed hypothesis, source groups or local withdrawals"),
    ):
        require(all(p[key] == reference[key] for key in fields), reason)


def next_record(stream, kind):
    raw = next(stream, None)
    require(raw is not None, "truncated replay")
    record = json.loads(raw)
    require(record["kind"] == kind, "out-of-order settlement")
    return record


def verify_fold(public, limit, catalog, stream):
    plans, revoked = {}, defaultdict(set)
    counts = Counter()
    opportunities, judgments = Counter(), Counter()
    projections, actions = Counter(), Counter()
    for before, inputs in order_prefix(public, limit):
        if before is not None:
            game = before["game"]
            counts["actions"] += 1
            frozen = next_record(stream, "forecast")["frozen"]
            proposals = frozen.pop("proposals")
            require(frozen == before and len(proposals) == len(inputs) and
                    {tuple(p["site"]) for p in proposals} == inputs.keys(), "wrong command, prefix or roles")
            for p in proposals:
                role = inputs[tuple(p["site"])]
                if role.key not in plans:
                    rows = [r for r in catalog.get(role.key, ()) if family(r.game) != family(game)]
                    source = {i: r for i, r in enumerate(rows, 1) if r.value is not None}
                    plans[role.key] = source, minimal_keys(list(source.values())), len(rows)
                source, keys, total = plans[role.key]
                require(p["n"] == total, "dropped a withheld or unread binding")
                check_vote(p, game, role, source, keys, revoked, before["action"]["id"])
                opportunities[p["status"]] += 1
                counts.update(dict(roles=1, candidates=total, compared=len(source), exact=len(p["exact"]),
                                   axis_comparisons=sum(p["comparisons"]),
                                   compatible=len(p["compatible"]), with_exact=int(bool(p["exact"])),
                                   with_compatible=int(bool(p["compatible"]))))
            continue
        record = next_record(stream, "settlement")
        require(record["root"] == frozen["root"] and len(record["outcomes"]) == len(proposals), "lost outcomes")
        results = Counter()
        for p, o in zip(proposals, record["outcomes"]):
            r = inputs[tuple(p["site"])]
            result = ("unread" if r.value is None else "abstain" if p["expected"] is None else
                      "agreement" if p["expected"] == r.value else "conflict")
            withdraw = [h["address"] for h in p["hypotheses"] if not h["withdrawn"] and
                        r.value is not None and h["value"] != r.value]
            require(o == dict(event=r.event, value=r.value, result=result, withdraw=withdraw), "altered endpoint or review")
            for address in withdraw:
                revoked[address].add(r.event)
            results[result] += 1
            judgments[f"{result}/{r.value}"] += 1
            if result in ("agreement", "conflict"):
                active = [h for h in p["hypotheses"] if not h["withdrawn"]]
                counts["same_input_retained"] += r.value == "retained"
                counts["multiple_source_games"] += len(set.union(*(set(h["games"]) for h in active))) > 1
                counts["nonconstant"] += any(h["key"] for h in active)
                counts["joint"] += any(len(h["key"]) > 1 for h in active)
                counts["changed_proposed"] += p["expected"] != "retained"
                counts["distinct_source_games"] += len(set.union(*(set(h["games"]) for h in active)))
                for h in active:
                    projections[",".join(map(str, h["key"])) or "constant"] += 1
        # All roles from one original action share a single outcome group.
        actions["any_conflict" if results["conflict"] else
                "answered_no_conflict" if results["agreement"] else "no_readable_answer"] += 1
    counts["withdrawn_bindings"] = len(revoked)
    return dict(game=game, counts=counts, opportunities=opportunities, judgments=judgments,
                projections=projections, actions=actions)


def verify_transfer(paths, limit, stream):
    catalog = training_set(paths, limit)
    reports = [verify_fold(path, limit, catalog, stream) for path in paths]
    require(next(stream, None) is None, "extra target input")
    totals = {}
    for name in ("counts", "opportunities", "judgments", "projections", "actions"):
        totals[name] = sum((r[name] for r in reports), Counter())
    return dict(reports=reports, totals=totals)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("limit", type=int)
    parser.add_argument("public", nargs="+", type=Path)
    args = parser.parse_args()
    with args.record.open() as stream:
        print(json.dumps(verify_transfer(args.public, args.limit, stream), sort_keys=True))
