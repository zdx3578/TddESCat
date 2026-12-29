"""Constructive squares, short-circuiting and partial sections on frozen evidence."""
from itertools import product
from pathlib import Path
import random
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT), str(ROOT/"scripts")]

from scripts.v21_collect import save  # noqa: E402
from scripts.v22_cap_extensions import overlay  # noqa: E402
from scripts.v22_operational import digest, require  # noqa: E402
from scripts.v22_reader_receipts import source_binding, verified  # noqa: E402
from tests.bench.v22_partition_audit import canonical, kernel  # noqa: E402


def constructions(talk):
    wire = iter(talk(24, 2, "constructions", []))
    elapsed = next(wire)
    fields = [bytes(next(wire) for _ in range(next(wire))).decode() for _ in range(6)]
    require(next(wire, None) is None and fields[:4] == ["2026.12-14", "2026.12-03", "2026.12-04", "2026.12-04"],
            "CAP construction versions")
    require("PreCompose" in fields[4] and "CreateCapCategoryMorphism" in fields[5]
            and "PreCompose" not in fields[5], "pure graph was not specialized")
    return dict(compilation_ns=elapsed, versions=fields[:4], source=fields[4], generated=fields[5])


def reference(left, right):
    require(len(left) == len(right) > 0 and min(*left, *right) >= 0, "partial domains")
    common, union, different, glued, mask = [], [], [], [], []
    for k, (a, b) in enumerate(zip(left, right, strict=True), 1):
        if a and b:
            common.append(k)
            if a != b:
                different.append(k)
        if a or b:
            union.append(k)
        mask.append(1+int(bool(a or b)))
        glued.append((a or b) if not (a and b and a != b) else 0)
    return dict(common=common, union=union, conflicts=different, mask=mask, values=glued,
                status="conflict" if different else "total" if all(glued) else "partial")


def glue(talk, left, right):
    truth = reference(left, right)
    raw = iter(talk(26, len(left), "glue", [left, right]))
    sizes = [next(raw) for _ in range(3)]+[len(left), len(left)]
    for n, key in zip(sizes, ("common", "union", "conflicts", "mask", "values"), strict=True):
        require([next(raw) for _ in range(n)] == truth[key], "incorrect subobject or local answer")
    require(next(raw, None) is None, "unknown gluing payload")
    return truth


def independent(squares):
    details, witness = [], []
    for k, (dims, f, u, v, g) in enumerate(squares, 1):
        a, b, c, d = dims
        for row, domain, codomain in ((f, a, b), (u, a, c), (v, b, d), (g, c, d)):
            require(len(row) == domain and 1 <= min(row) <= max(row) <= codomain, "invalid finite map")
        left, right = [v[i-1] for i in f], [g[j-1] for j in u]
        if not witness:
            details.extend([len(set(u)), len(set(v)), int(len(set(u)) == a == c),
                            int(len(set(v)) == b == d), a, *left, *right])
            for member, (x, y) in enumerate(zip(left, right, strict=True), 1):
                if x != y:
                    witness = [k, member, x, y]
                    break
    return witness, details


def compare(talk, squares, mode):
    witness, details = independent(squares)
    before = perf_counter_ns()
    wire = talk(25, len(squares), "squares", [[mode], *(row for graph in squares for row in graph)])
    elapsed = perf_counter_ns()-before
    used, calls, cached, evaluated, inner, count, *rest = wire
    n = witness[0] if witness else len(squares)
    require(used == n and calls == 2*(n if mode == 1 else len(squares)) and count == len(witness)
            and rest == witness+details, "changed commuting square or first witness")
    require((mode == 1 and 0 <= cached <= evaluated <= 2*len(squares) and evaluated >= calls)
            or (mode != 1 and cached == evaluated == 0), "invalid lazy evaluation record")
    return dict(total=len(squares), examined=n, first=witness, proof=digest(details), evaluated=evaluated,
                cached=cached, invoked=calls, inner_ns=inner, roundtrip_ns=elapsed)


def diagrams(source):
    labels = list(dict.fromkeys(tuple(x) for x in source["answers"] +
                                [x for r in source["forecasts"] for x in r["guesses"]]))
    index = {x: i for i, x in enumerate(labels, 1)}
    values = [index[tuple(x)] for x in source["answers"]]
    graphs = []
    for model in source["forecasts"]:
        u = canonical(model["column"])
        g = {}
        for pos, outcome in zip(u, model["guesses"], strict=True):
            value = index[tuple(outcome)]
            require(g.setdefault(pos, value) == value, "prediction does not factor through reading")
        graphs.append([[len(values), len(index), len(g), len(index)], values, u,
                       list(range(1, len(index)+1)), list(g.values())])
    return graphs


def exercise(talk, source, exhaustive):
    compiler = constructions(talk)
    family = diagrams(source)
    left = family[0][1]
    right = [family[0][4][x-1] for x in family[0][2]]
    # Both maps on precisely the same precommitted population. Repeat
    # with all disputed values removed and a separate covering section.
    signed = glue(talk, left, right)
    local = glue(talk, signed["values"], [0]*len(left))
    restored = glue(talk, signed["values"], [a if a != b else 0 for a, b in zip(left, right, strict=True)])
    require(restored["values"] == left, "original labels lost")
    cases = {"observed": family}
    exact = [[dims, [g[k-1] for k in u], u, v, g] for dims, _, u, v, g in family]
    cases["prediction_only"] = exact
    cases["late"] = exact[:-1]+family[-1:]
    rng = random.Random(220426)
    for n in range(1, 9):
        dims = [rng.randint(1, 8) for _ in range(4)]
        cases[f"small-{n}"] = [[dims]+[[rng.randint(1, dims[j]) for _ in range(dims[i])]
                                         for i, j in ((0, 1), (0, 2), (1, 3), (2, 3))] for _ in range(n)]
    cases["invertible"] = [[[3]*4, [1, 3, 2], [2, 3, 1], [3, 2, 1], [2, 3, 1]]]
    results = {name: [compare(talk, graphs, mode) for mode in range(3)] for name, graphs in cases.items()}
    count = 0
    if exhaustive:
        for cells in product(range(3), repeat=6):
            glue(talk, cells[:3], cells[3:])
            count += 1
    return dict(compiler=compiler, result=results, local=local, signed=signed, restored=restored, exhaustive=count)


def run(ctx, source):
    origin, out = source, ctx.output
    source = verified(origin, consumer=out, stage="constructions")
    path = out/"overlay.toml"
    launch = overlay(ctx.settings, path)
    save(out/"maps.json", dict(source={k: source[k] for k in ("commit", "source", "seal", "arms", "binding")},
                               squares=diagrams(source), launch=launch))
    trials = []
    for run in range(2):
        with kernel(path) as (ask, metrics):
            actual = exercise(ask, source, run == 0)
        save(out/f"run-{run+1}.json", dict(metrics=metrics, **actual))
        trials.append(actual)
    a, b = trials
    require(all(a["compiler"][k] == b["compiler"][k] for k in ("source", "generated", "versions"))
            and all(a[k] == b[k] for k in ("local", "signed", "restored"))
            and all([(x["first"], x["proof"]) for x in a["result"][k]] ==
                    [(x["first"], x["proof"]) for x in b["result"][k]] for k in a["result"]), "restart drift")
    require(source_binding(origin, out, "constructions") == source["binding"], "changed construction source")
    summary = a["result"]["observed"]
    return dict(restarts=1, source=source["source"], binding=source["binding"], exhaustive=a["exhaustive"],
                questions=len(a["signed"]["values"]),
                conflicts=len(a["signed"]["conflicts"]), supported=len(a["local"]["union"]),
                restored=a["restored"]["status"], cases=len(a["result"]),
                compositions=[r["invoked"] for r in summary], first=summary[0]["first"],
                compiled=digest(a["compiler"]["generated"]), authorized=False)
