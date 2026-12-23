"""Reconstruct binary path definitions and alternative witnesses from their original public pixels."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import argparse
import json
from pathlib import Path

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v14_construction_process import components
from tests.bench.v14_program_process import checked_join_operation, checked_join_maintenance, key, semantic_digest
from tests.bench.v16_relation_evidence import component_relations


def digest(value):
    return sha256(key(value).encode()).hexdigest()


def proof(scope, kind, parents=(), detail=None, events=()):
    return "witness-" + digest(dict(scope=scope, kind=kind, parents=sorted(set(parents)),
                                    detail=detail, event_reads=sorted(set(events))))


def atom(scope, name, rows, columns):
    events = [scope[1]]
    data = {r: proof(scope, "atom", detail=[name, r], events=events) for r in rows}
    closed = proof(scope, "finite_domain", detail=[name, columns, sorted(data, key=key)], events=events)
    return data, closed


def source_table(frame, scope, connectivity):
    def ordered(diagonal):
        _, parts, steps = components(frame, diagonal)
        parts.sort(key=lambda part: min((y, x) for x, y in part[1]))
        return {xy: i for i, (_, cells) in enumerate(parts) for xy in cells}, parts, steps

    views = {d: ordered(d == 8) for d in (4, 8)}
    supports = {tuple(sorted((x, y, color) for x, y in area))
                for _, parts, _ in views.values() for color, area in parts}
    support, = [s for s in supports if "color-support-" + semantic_digest(s) == scope[3]]
    subject, parts = component_relations(frame, views[connectivity], connectivity, dict(support=support), None)
    require(subject is not None, "The original component cannot be rebound")

    def role(i):
        return f"role-{i+1}"

    edge, color = f"adjacent-{connectivity}", f"color-{connectivity}"
    r = ["RoleBefore", "before"]
    edges = atom(scope, edge, {(role(a), role(b)) for a, b in parts[edge]}, [r, r])
    colors = atom(scope, color, {(role(a), c) for a, c in parts[color]}, [r, ["Color", "timeless"]])
    return role(subject), edges, colors


def as_table(table, scope):
    require(table["scope"] == scope and table["closed"] and table["witnesses_complete"]
            and table["role"] == "observation" and all(row["valid"] and row["sources"] == [scope[1]]
                                                        for row in table["rows"]), "Unread, unbound or predicted table")
    return {tuple(r["values"]): r["witness"] for r in table["rows"]}, table["completion_ref"]


def join(scope, left, right, layout):
    """Independent labelled row enumeration. Restrict the right input to an equal-key posting first."""
    mapping = defaultdict(list)
    shared, project, distinct = (layout[k] for k in ("shared", "output", "distinct"))
    for row, uid in right[0].items():
        mapping[tuple(row[b] for _, b in shared)].append((row, uid))
    groups, pairs = defaultdict(list), []
    for x, px in left[0].items():
        for y, py in mapping.get(tuple(x[a] for a, _ in shared), ()):
            pairs.append((x, y))
            row = x + y
            if any(row[a] == row[b] for a, b in distinct):
                continue
            ref = proof(scope, "and", (px, py), [shared, project, distinct, row])
            groups[tuple(row[i] for i in project)].append((x, y, ref))
    output = {}
    for value, paths in groups.items():
        parents = {ref for _, _, ref in paths}
        output[value] = next(iter(parents)) if len(parents) == 1 else proof(scope, "or", parents)
    closed = proof(scope, "join_complete", [left[1], right[1]], layout) if left[1] and right[1] else None
    return (output, closed), sorted(pairs, key=key), groups


def fingerprint(result, pairs):
    values, closed = result
    return dict(pairs=len(pairs), pairing=digest(pairs), rows=len(values), proof=digest(sorted(values.items(), key=key)),
                completion=closed)


def withdrawals(groups, terminal, subject):
    # A cut retires the row itself, wherever either operand reads it.
    choices = [pair for pair, paths in groups.items() if len(paths) > 1]
    first, last = min(choices, key=lambda p: ((p[1],) not in terminal, p[0] != subject, p))
    cuts = sorted({x for x, _, _ in groups[first, last]})
    require(len(cuts) >= 2, "Projection has no independent first-edge alternatives")
    final = sorted(set(cuts) | {x for (a, b), paths in groups.items() if a == first and (b,) in terminal
                                for x, _, _ in paths})
    own = sorted({x for (a, b), paths in groups.items() if a == subject and (b,) in terminal
                  for x, _, _ in paths})
    return (first, last), ([], cuts[:1], cuts, final, [], own[:1], own, [])


def replay(scope, subject, edges, selected, layouts):
    _, _, paths = join(scope, edges, edges, layouts[0])
    target, edits = withdrawals(paths, {(role,) for role, _ in selected[0]}, subject)
    stages = []
    stages_order = ("original", "one", "last", "reader", "restored", "subject_one", "subject_last", "reopened")
    for name, cut in zip(stages_order, edits, strict=True):
        retired = set(cut)
        live = ({k: v for k, v in edges[0].items() if k not in retired}, None) if cut else edges
        inner, pairs, _ = join(scope, live, live, layouts[0])
        outer, followed, _ = join(scope, inner, selected, layouts[1])
        row = (target[0],)
        stages.append(dict(stage=name, cut=cut, inner=fingerprint(inner, pairs), outer=fingerprint(outer, followed),
                           path=target in inner[0], read=row in outer[0], subject=(subject,) in outer[0]))
    require(stages[0]["path"] and stages[1]["path"] and not stages[2]["path"] and not stages[3]["read"]
            and not stages[3]["outer"]["completion"] and stages[4] == dict(stages[0], stage="restored")
            and stages[-1] == dict(stages[0], stage="reopened") and not stages[6]["subject"]
            and stages[0]["subject"] == bool(edits[6]) and stages[5]["subject"] == (len(edits[6]) > 1),
            "Wrong choice of contributing rows or restoration")
    return target, stages


def selector(pigment):
    t = "rel_" + semantic_digest(dict(kind="relation", version="relation-columns-v1",
                                       columns=[["RoleBefore", "before"], ["Color", "timeless"]]))
    return "op_" + semantic_digest(["operator-v1", [t], t, [0], "relation-operators-v1",
                                    dict(kind="SelectEqual", layout=dict(left=1, value=pigment))])


def originals(public):
    sequence, operations = {}, {}
    index = json.loads((public / "artifact-index.json").read_bytes())
    for item in index["files"]:
        name = Path(item["path"])
        if name.parent not in (Path("public/events"), Path("public/learning/operations")):
            continue
        raw = (public / name.relative_to("public")).read_bytes()
        require(len(raw) == item["bytes"] and sha256(raw).hexdigest() == item["sha256"], "Unbound original")
        record = json.loads(raw)
        if name.parent == Path("public/events"):
            require(name.stem == record["event_id"] and record["completion"] == "confirmed"
                    and name.stem not in sequence, "Mismatched confirmed event")
            sequence[name.stem] = record["sequence"]
        elif record["operation"] == "Join" and record.get("body"):
            require(name.stem == item["sha256"] and name.stem not in operations
                    and record["family"] == "relations", "Foreign join")
            operations[name.stem] = record
    return sequence, operations


def extract(public):
    sequence, records = originals(public)
    groups = defaultdict(lambda: ([], []))
    stats = Counter()

    def original(ref, *, kinds):
        r = records[ref]
        require(r["operation"] in kinds, "Wrong operation kind")
        return r["body"], r["cutoff"]

    @lru_cache(maxsize=2)
    def frame(ref):
        event = json.loads((public / "events" / (ref + ".json")).read_bytes())
        return public_response(public, event)["frame"][-1]

    colors = {selector(i): i for i in range(16)}
    for uid, item in sorted(records.items()):
        info, cutoff = original(uid, kinds=("Join",))
        checked_join_operation(info)
        require(sequence[info["scope"][1]] <= sequence[cutoff] and
                all(sequence[s] <= sequence[cutoff] for s in info["sources"]), "Future premise")
        stats["joins"] += 1
        stats[info["backend"]] += 1
        update = info["join"].get("maintenance")
        if not update:
            continue
        checked_join_maintenance(uid, original, sequence)
        stats["maintained"] += 1
        request = update["request"]
        scope = info["scope"]
        if (scope[0:3] != ["visible-frame", cutoff, "components-exact"] or not scope[3].startswith("color-support-")
                or scope[4] != "before" or request["purpose"] != "observation"):
            continue
        left, right = info["inputs"]
        inner, outer = groups[request["ref"]]
        if info["layout"] == dict(shared=[[1, 0]], output=[0, 3], distinct=[]) and left == right:
            inner.append(uid)
        elif info["layout"] == dict(shared=[[1, 0]], output=[0], distinct=[]) and update["term"] == request["program"]:
            outer.append(uid)

    samples = []
    for uid, (inner, outer) in sorted(groups.items()):
        if not inner or not outer:
            continue
        a, b = (records[k[0]]["body"] for k in (inner, outer))
        q = a["join"]["maintenance"]
        program = q["request"]["program"]
        names = {r["name"] for r in a["join"]["context"]["reads"]
                 if r["completion"] == a["inputs"][0]["completion_ref"] and r["name"] in ("adjacent-4", "adjacent-8")}
        chosen = [c for op, c in colors.items() if op in program]
        if len(names) != 1 or len(chosen) != 1 or program.count("op_") != 6:
            continue
        for refs, source in ((inner, a), (outer, b)):
            for ref in refs:
                item = records[ref]["body"]
                require(all(item[k] == source[k] for k in ("inputs", "output", "layout", "scope"))
                        and item["join"]["maintenance"]["request"] == q["request"]
                        and item["join"]["maintenance"]["term"] == source["join"]["maintenance"]["term"],
                        "Overlapping publications disagree on their input or result")
        scope, color = a["scope"], chosen[0]
        conn = int(next(iter(names))[-1])
        subject, edges, pigments = source_table(frame(scope[1]), scope, conn)
        selected = ({k: v for k, v in pigments[0].items() if k[1] == color},
                    proof(scope, "SelectEqual_complete", [pigments[1]], dict(left=1, value=color)))
        require(edges == as_table(a["inputs"][0], scope) and a["output"] == b["inputs"][0]
                and selected == as_table(b["inputs"][1], scope), "Original role, selection or first projection changed")
        intermediate, pairs, _ = join(scope, edges, edges, a["layout"])
        result, followed, _ = join(scope, intermediate, selected, b["layout"])
        for source, table, matched in ((a, intermediate, pairs), (b, result, followed)):
            paid = source["join"]
            wire = [(tuple(paid["left"][i-1]), tuple(paid["right"][j-1])) for i, j in paid["pairs"]]
            require(sorted(wire, key=key) == matched and table == as_table(source["output"], scope),
                    "Pair or proof differs from the two original tables")
        target, stages = replay(scope, subject, edges, selected, [a["layout"], b["layout"]])
        samples.append(dict(request=uid, inner=inner, outer=outer, event=scope[1], scope=scope,
                            subject=subject, connectivity=conn, pigment=color, target=target, stages=stages))
        stats["unique"] += 1
        stats["aliases"] += len(inner) + len(outer) - 2
        stats["empty"] += not selected[0]
        stats["reader_lost"] += stages[0]["read"] and not stages[3]["read"]
        stats["coupled_loss"] += stages[0]["subject"] and not stages[3]["subject"]
        stats["subject_lost"] += stages[0]["subject"] and not stages[6]["subject"]
        stats["subject_preserved"] += stages[5]["subject"]
        stats["distinct_cuts"] += len({tuple(stage["cut"]) for stage in stages})
    require(samples, "No reconstructible two-edge reading")
    return dict(stats=stats, cases=samples)


def checked_receipts(root, records, results):
    """Every revised primary proof must have an equal direct computation on the same raw survivors."""
    def read(path):
        raw = path.read_bytes()
        r = json.loads(raw)
        require(sha256(raw).hexdigest() == path.stem and r["family"] == "relations" and r["operation"] == "Join",
                "Invalid re-evaluation receipt")
        info = r["body"]
        require(info["scope"][1] == r["cutoff"], "The physical result came from another event")
        checked_join_operation(info)
        return info, r["cutoff"]

    @lru_cache(maxsize=10)
    def material(ref):
        require(isinstance(ref, str) and len(ref) == 64 and all(s in "0123456789abcdef" for s in ref),
                "Invalid operation address")
        return read(root / "maintain/learning/operations" / (ref + ".json"))

    def original(ref, *, kinds):
        require("Join" in kinds, "Wrong operation kind")
        return material(ref)

    def contract(info):
        return digest({k: info[k] for k in ("scope", "layout", "inputs", "output", "backend", "proof", "sources")})

    flat, matched, refs = set(), set(), set()
    for f in (root / "direct/learning/operations").glob("*.json"):
        info, _ = read(f)
        require("maintenance" not in info["join"], "Direct comparison used maintenance")
        flat.add(contract(info))
    charges = Counter()
    for case, trial in zip(records["cases"], results["cases"], strict=True):
        previous = [None, None]
        edges = colors = None
        for stage, observed in zip(case["stages"], trial["results"], strict=True):
            if stage["stage"] == "reopened":
                previous = [None, None]
            source = None
            for position, (ref, field, routes) in enumerate(zip(observed["refs"], ("inner", "outer"),
                                                                observed["routes"], strict=True)):
                info, cutoff = material(ref)
                actual, update = contract(info), info["join"]["maintenance"]
                require(actual in flat and cutoff == case["event"] and info["scope"] == case["scope"]
                        and update["request"]["ref"] == case["request"] and update["previous"] == previous[position],
                        "Lost direct result or substituted maintenance predecessor")
                previous[position] = ref
                refs.add(ref)
                matched.add(actual)
                a, b = info["inputs"]
                if position == 0:
                    if edges is None:
                        edges = a["rows"]
                    removed = {tuple(r) for r in stage["cut"]}
                    require(a == b and a["rows"] == [r for r in edges if tuple(r["values"]) not in removed]
                            and a["closed"] == (not removed), "Self-join did not retire the declared atoms")
                else:
                    if colors is None:
                        colors = b
                    require(a == source and b == colors, "The second join lost its actual predecessor or predicate")
                source = info["output"]
                rows = {tuple(e["values"]): e["witness"] for e in source["rows"]}
                join_data = info["join"]
                pairs = [(join_data["left"][i-1], join_data["right"][j-1]) for i, j in join_data["pairs"]]
                route = "empty_input" if not a["rows"] or not b["rows"] else (
                    "index" if len(a["rows"]) * len(b["rows"]) <= 4096 else "galley")
                require(routes[0] == info["backend"] == route and
                        fingerprint((rows, source["completion_ref"]), sorted(pairs, key=key)) == stage[field],
                        "A physical route, original pair or projected witness was lost")
                charges.update(checked_join_maintenance(ref, original, {cutoff: 0}))
    require(flat == matched and refs == {p.stem for p in (root / "maintain/learning/operations").glob("*.json")},
            "Detached physical receipt")
    charges.update(direct_contracts=len(flat), maintenance_receipts=len(refs))
    return charges


def verify(source, records, results):
    require(results["source"] == source and len(records["cases"]) == len(results["cases"]) > 0, "Wrong input or trial count")
    require(len({c["request"] for c in records["cases"]}) == len(records["cases"]), "Duplicate request")
    totals = Counter()
    for case, trial in zip(records["cases"], results["cases"], strict=True):
        require(case["request"] == trial["request"], "Reordered or substituted request")
        for expected, actual in zip(case["stages"], trial["results"], strict=True):
            require(all(key(actual[k]) == key(expected[k]) for k in ("stage", "inner", "outer", "subject", "read", "path")),
                    "Changed witnesses or projection")
            for table, paths in zip(("inner", "outer"), actual["routes"], strict=True):
                require(len(paths) == len(set(paths)) and paths in (["index", "scan"], ["index", "scan", "galley"],
                        ["galley", "index"], ["empty_input"]), "Missing or impossible backend check")
                require(paths != ["empty_input"] or not expected[table]["pairs"], "Skipped a nonempty pairing")
                totals.update(paths)
            for mode in ("flat", "maintained", "bound"):
                for metric in ("ns", "bytes"):
                    value = actual[mode][metric]
                    require(type(value) is int and value >= 0, "Invalid cost")
                    totals[f"{mode}_{metric}"] += value
            totals["stages"] += 1
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    records = extract(args.public)
    print(json.dumps(records["stats"], sort_keys=True))
    if args.verify:
        raw = args.inputs.read_bytes()
        require(key(json.loads(raw)) == key(records), "Changed input")
        results = json.loads(args.verify.read_bytes())
        print(json.dumps(verify(sha256(raw).hexdigest(), records, results), sort_keys=True))
        print(json.dumps(checked_receipts(Path(str(args.verify) + ".receipts"), records, results), sort_keys=True))
    else:
        with args.inputs.open("x") as output:
            json.dump(records, output)
