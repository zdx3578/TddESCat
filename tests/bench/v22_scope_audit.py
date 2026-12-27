"""Check scope synthesis by independent concrete enumeration on finite samples."""
from itertools import chain, product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT), str(ROOT/"scripts")]
from math import prod

from scripts.v22_operational import digest, require
from tests.bench.v22_derived import derive, union_size
from tests.bench.v22_partition_audit import canonical, verify_minima
from tests.bench.v22_reader_audit import words, table
from tests.bench.v22_task_cut import observations


def parts(rows, frames, shape, *, training):
    origins, examples = {}, []
    for index, q in rows:
        require(set(q) == {"members", "before", "click"} | ({"answer"} if training else set()), "wrong visibility")
        frame = frames[index]
        u, v = q["members"][0]
        require([list((x-u, y-v, c)) for (x, y), c in zip(q["members"], q["before"], strict=True)] == shape,
                "mixed bound member pattern")
        require([frame[y][x] for x, y in q["members"]] == q["before"], "unbound preimage")
        examples.append([origins.setdefault((index+1, u, v), len(origins)+1), *q["click"]])
    body = []
    for image in frames:
        body.extend([[len(image[0]), len(image)], list(chain.from_iterable(image))])
    return (len(frames), len(origins)), [*body, *origins, *examples]


def value(rows, frames, definition, keys):
    kind, dx, dy = definition
    if kind == 0:
        return words([r for _, r in rows], keys[dx-1])
    result = []
    for index, row in rows:
        u, v = row["members"][0]
        image = frames[index]
        x, y = u+dx, v+dy
        result.append(image[y][x] if 0 <= y < len(image) and 0 <= x < len(image[y]) else -1)
    return tuple(result)


def boundary(shape, level):
    sites = [(x, y) for x, y, _ in shape]
    return sorted({(x+i, y+j) for x, y in sites for i in range(-level, level+1)
                   for j in {level-abs(i), abs(i)-level}
                   if min(abs(x+i-u)+abs(y+j-v) for u, v in sites) == level})


def check_conflict(pair, columns, labels):
    rows = list(zip(*columns, strict=True))
    left, right = (i-1 for i in pair)
    if pair == (0, 0):
        require(table(rows, labels) is not None, "hidden contradiction")
    else:
        require(0 <= left < right < len(labels) and labels[left] != labels[right] and rows[left] == rows[right],
                "invalid obstruction")


def training(source):
    cut = source["cut"]
    _, frame, _ = next(observations())
    require(digest(frame) == cut["train"]["frame"], "changed original preimage")
    frames = [frame, source["prefix"][-1]["response"]["frame"][-1]]
    rows = [(0, q) for q in cut["train"]["rows"]]
    rows.extend((1, dict(q, answer=a)) for q, a in zip(source["questions"], source["answers"], strict=True))
    return frames, rows


def train(ask, recipes, frames, rows, shape):
    keys = [r["key"] for r in recipes]
    codes = [r["code"] for r in recipes]
    generation, templates = derive(ask, codes, [[1, 2] for _ in codes])
    sizes, body = parts(rows, frames, shape, training=True)
    labels = [tuple(q["answer"]) for _, q in rows]
    palette = list(dict.fromkeys(labels))
    y = canonical(labels)
    wire = [[generation, len(keys), *sizes], list(range(1, len(keys)+1)), [len(shape)],
            list(chain.from_iterable(shape)), *body, y]
    raw = iter(ask(27, len(rows), "scope_train", wire))
    revision, depth, count, distinct, proofs, unique, executed, pixels = (next(raw) for _ in range(8))
    previous, current = [tuple(next(raw) for _ in range(2)) for _ in range(2)]
    definitions = [tuple(next(raw) for _ in range(4)) for _ in range(count)]
    positions = {(r["click"][0]-r["members"][0][0], r["click"][1]-r["members"][0][1]) for _, r in rows}
    require(unique == len(positions) and executed == union_size(codes)*unique and
            pixels == (count-len(keys))*sizes[1], "wrong work ledger")
    require(depth >= 0 and (not depth or previous != (0, 0)), "unmotivated context")
    expected = [(0, i, 0) for i in range(1, len(keys)+1)]
    for level in range(1, depth+1):
        lower = [value(rows, frames, d, keys) for d in expected]
        require(table(zip(*lower, strict=True), y) is None, "unnecessary deeper search")
        expected.extend((1, x, y) for x, y in boundary(shape, level))
    require([r[1:] for r in definitions] == expected, "hidden or lost feature")
    groups = {}
    aliases = []
    for row in definitions:
        v = value(rows, frames, row[1:], keys)
        key = canonical(v)
        if key not in groups:
            groups[key] = len(groups)+1
            aliases.append([])
        require(row[0] == groups[key], "wrong partition owner")
        aliases[row[0]-1].append((row[1:], dict(zip(v, key, strict=True))))
    require(distinct == len(groups), "missing alias")
    columns = list(groups)
    check_conflict(previous, [columns[x[0]-1] for x in definitions[:len(keys)]], y)
    check_conflict(current, columns, y)
    ledger = [next(raw) for _ in range(7)]
    recipes_found = []
    for _ in range(ledger[0]):
        n = next(raw)
        key = tuple(next(raw)-1 for _ in range(n))
        pairs = [next(raw) for _ in range(2*n)]
        recipes_found.append(key)
        ledger.extend([n, *(j+1 for j in key), *pairs])
    require(len(columns) <= 16, "outside finite exhaustive reference")
    audit = verify_minima(ledger, columns, y)
    proof_rows = [tuple(next(raw) for _ in range(next(raw))) for _ in range(proofs)]
    slots, explains, origins = {}, [], []
    for key in recipes_found:
        tuples = [tuple(columns[j][i] for j in key) for i in range(len(rows))]
        classes = canonical(tuples)
        index = next(raw)
        response = table(tuples, y)
        require(slots.setdefault(classes, len(slots)+1) == index and
                proof_rows[index-1] == (max(classes), 0, 0, *classes, *response.values()), "invalid CAP action")
        sources = {}
        for row, pattern in enumerate(tuples, 1):
            sources.setdefault(pattern, []).append(row)
        origins.append(sources)
        explains.append((key, response))
    require(len(slots) == proofs and next(raw, None) is None, "unexplained proof")
    summary = dict(revision=revision, generation=generation, templates=templates, answers=palette,
                   bindings=sizes[1], rows=len(rows), concrete_readings=count, distinct=distinct, depth=depth,
                   definitions=definitions, previous=previous, current=current, executed=executed, pixels=pixels,
                   positions=unique, minimal=[s[0] for s in explains], proof_hash=digest(proof_rows), proofs=proofs,
                   concrete_explanations=sum(prod(len(aliases[j]) for j in key) for key, _ in explains),
                   ledger=ledger, work=audit)
    return dict(summary=summary, keys=keys, codes=codes, aliases=aliases, explains=explains, origins=origins, shape=shape)


def section_reference(possibilities):
    """Concrete expansion for the finite audit. GAP visits observed tuples only."""
    rows, gaps, pair = [], [], []
    for index, (answer, sources) in enumerate(possibilities, 1):
        if answer is None:
            require(not sources, "unknown answer with borrowed roots")
            if not gaps or gaps[-1][1] != index-1:
                gaps.append([index, index])
            else:
                gaps[-1][1] = index
        else:
            require(answer > 0 and sources and sorted(set(sources)) == sources, "unbound source")
            rows.append([index, answer, sources])
            if not pair and answer != rows[0][1]:
                pair = [1, len(rows)]
    values = sorted({r[1] for r in rows})
    if pair:
        code = -2 if gaps else -1
    else:
        code = 0 if gaps or not values else values[0]
    return dict(size=len(possibilities), values=values, gaps=gaps, conflict=pair, code=code, rows=rows)


def checked_section(raw, possibilities, verdict, *, joined=False):
    expected = section_reference(possibilities)
    wire = [expected["size"]]
    for k in ("values", "gaps", "conflict"):
        data = expected[k]
        wire.append(len(data))
        wire.extend(chain.from_iterable(data) if k == "gaps" else data)
    rows = expected["rows"]
    if joined:
        del expected["rows"]  # ordered concatenation of each preceding proof
    else:
        wire.append(len(rows))
        for position, answer, sources in rows:
            wire.extend([position, answer, len(sources), *sources])
    require(verdict == expected["code"] and [next(raw, None) for _ in wire] == wire,
            "changed scope conflict, coverage or origins")
    return expected


def apply(ask, model, frame, questions):
    rows = [(0, q) for q in questions]
    sizes, body = parts(rows, [frame], model["shape"], training=False)
    summary = model["summary"]
    revision, generation = summary["revision"], summary["generation"]
    raw = iter(ask(28, len(questions), "scope_apply", [[generation, revision, *sizes], *body]))
    current, winners, unique, nodes, pixels, groups = (next(raw) for _ in range(6))
    classes = tuple(next(raw) for _ in rows)
    choices = [[next(raw) for _ in range(winners)] for _ in range(groups)]
    needed = sorted(set(chain.from_iterable(k for k, _ in model["explains"])))
    candidates = {}
    cells = 0
    for slot in needed:
        options = []
        for definition, labels in model["aliases"][slot]:
            cells += definition[0]
            options.append([labels.get(x, 0) for x in value(rows, [frame], definition, model["keys"])])
        candidates[slot] = [tuple(sorted(set(states))) for states in zip(*options, strict=True)]
    patterns = [tuple(candidates[j][i] for j in needed) for i in range(len(rows))]
    require(classes == canonical(patterns) and max(classes) == groups and next(raw, None) == 1 and
            current == revision and winners == len(model["explains"]), "unbound action result")
    positions = {(q["click"][0]-q["members"][0][0], q["click"][1]-q["members"][0][1]) for q in questions}
    require(pixels == cells*sizes[1] and len(positions) == unique and nodes == unique*union_size(model["codes"]),
            "unmatched activation")
    proofs = []
    for i, group in enumerate(classes):
        if group <= len(proofs):
            continue
        all_rows, sections = [], []
        for slot, (key, action) in enumerate(model["explains"]):
            sources = model["origins"][slot]
            possible = [(action.get(v), sources.get(v, [])) for v in product(*(candidates[j][i] for j in key))]
            sections.append(checked_section(raw, possible, choices[group-1][slot]))
            all_rows.extend(possible)
        joined = checked_section(raw, all_rows, next(raw, None), joined=True)
        proofs.append(dict(choices=patterns[i], sections=sections, combined=joined))
    require(next(raw, None) is None, "unexplained scope evidence")
    codes = [proofs[k-1]["combined"]["code"] for k in classes]
    forecasts = [list(summary["answers"][code-1]) if code > 0 else None for code in codes]
    return dict(forecasts=forecasts, classes=classes, answers=choices, nodes=nodes, pixels=pixels,
                positions=unique, groups=groups, requests=len(rows), proof_version=1, evidence=proofs,
                conflicts=[i+1 for i, code in enumerate(codes) if code < 0],
                uncovered=[i+1 for i, code in enumerate(codes) if code in (0, -2)])


def fixture(ask):
    from tests.bench.v22_derived import retire
    code = [(1, 0, 0), (2, 0, 0), (3, 2, 1), (4, 3, 0), (8, 4, 0), (9, 3, 5), (14, 6, 0)]
    recipes = [dict(key=(4, 14), code=code)]
    shape = [[0, 0, 1]]
    def case(x, dx):
        return dict(members=[[x, 0]], click=[x+dx, 0], before=[1])
    def examples(xs):
        return [(0, dict(case(x, dx), answer=[int(x == xs[0] and dx != 0)]))
                for x in xs for dx in [0, 1]]
    first = [[0, 1, 0, 2, 1, 2]]
    initial = train(ask, recipes, [first], examples([1]), shape)
    require(initial["summary"]["depth"] == 0, "sufficient action continued searching")
    m = train(ask, recipes, [first], examples([1, 4]), shape)
    a = apply(ask, m, [first[0]+[0, 1, 2, 3, 1, 3]], [case(x, 1) for x in (1, 4, 7, 10)])
    require(a["answers"] == [[2], [1], [-1], [0]], "ambiguous and unseen values mixed")
    # Four aliases agreed during training. A new binding produces two
    # known answers and an unseen label. A repeated source stays traceable.
    interior = [[0, 0, 0, 2, 2, 2], first[0], [0, 0, 0, 2, 2, 2]]
    shifted = [(i, dict(q, members=[[q["members"][0][0], 1]], click=[q["click"][0], 1]))
               for i, q in examples([1, 4])]
    mixed = train(ask, recipes, [interior], shifted + [shifted[1]], shape)
    both = apply(ask, mixed, [[3, 3, 3], [0, 1, 2], [2, 2, 2]], [
        dict(members=[[1, 1]], click=[2, 1], before=[1])])
    certificate = both["evidence"][0]["sections"][0]
    require(both["answers"] == [[-2]] and both["conflicts"] == both["uncovered"] == [1]
            and both["forecasts"] == [None] and certificate["gaps"] == [[1, 1]]
            and certificate["rows"] == [[2, 2, [2, 5]], [3, 1, [4]]], "missing mixed witness or backup")
    second = [[0, 0, 1, 0, 0, 2, 0, 1, 0, 2]]
    deep = train(ask, recipes, [second], examples([2, 7]), shape)
    require(deep["summary"]["depth"] == 2, "missed higher-order boundary")
    constant = train(ask, recipes, [first], [examples([1])[0]], shape)
    c = apply(ask, constant, first, [case(1, 1)])
    require(c["forecasts"] == [[0]], "empty observation set")
    repeated = examples([1])+[(0, dict(case(1, 1), answer=[0]))]
    unresolvable = train(ask, recipes, [first], repeated, shape)
    require(not unresolvable["summary"]["minimal"] and unresolvable["summary"]["current"] != (0, 0),
            "invented hidden distinction")
    require(retire(ask, unresolvable["summary"]["generation"], [2]) == [1], "lost evidence dependency")
    return dict(depths=[r["summary"]["depth"] for r in (initial, m, deep, constant, unresolvable)],
                unknown=a, mixed=both, unresolved=unresolvable["summary"]["current"])


if __name__ == "__main__":
    from tests.bench.v22_partition_audit import kernel
    with kernel(Path(sys.argv[1])) as (talk, stats):
        result = fixture(talk)
    print(json.dumps(dict(result=result, metrics=stats), indent=2))
