"""Run one immutable corpus through Julia, Lean, GAP CAP and a separate Python oracle."""
import argparse
import hashlib
from itertools import product
import json
import os
import shutil
from pathlib import Path
import subprocess
from time import monotonic_ns
import tomllib

from scripts.v22_factor_uses import evaluate_mask
from scripts.v22_operational import require

LANGUAGE = "before/member-1/bool-pair/lexicographic/v1"
ROOT = Path(__file__).resolve().parents[2]


def check(raw):
    fields = raw.split("|")
    if len(fields) != 10:
        return "shape"
    version, *shape, a, b, wire = fields
    if version != LANGUAGE:
        return "version"
    if shape != ["before", "1", "1", "11", "12", "1"]:
        return "shape"
    if not a or len(a) != len(b) or not set(a + b) <= set("01"):
        return "domain"
    graph = []
    for op in wire.split(";"):
        name, p, *args = op.split(",")
        graph.append(dict(symbol=name, port=int(p), args=list(map(int, args))))

    def run(columns):
        return "".join(str(int(x)) for x in evaluate_mask(columns, graph))

    try:
        answer = run([[x == "1" for x in col] for col in (a, b)])
        visited = []

        def visit(i):
            if i not in visited:
                for j in graph[i-1]["args"]:
                    visit(j)
                visited.append(i)

        visit(len(graph))
        if visited != list(range(1, len(graph)+1)):
            return "graph"
        labels = list(product([False, True], repeat=2))
        tables = [[r for r, use in zip(labels, mask, strict=True) if use]
                  for mask in product([False, True], repeat=4) if any(mask)]
        signature = "".join(run(list(zip(*table, strict=True))) for table in tables)
        return f"ok|{answer}|{signature}"
    except ValueError:
        return "graph"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cross(runtime, folder, lean, extra):
    folder.mkdir(parents=True, exist_ok=False)
    cfg = tomllib.loads((runtime/"runtime.local.toml").read_text())
    native = tomllib.loads((runtime/"action-category.toml").read_text())
    inputs = folder/"programs.txt"
    results = {}
    env = {**os.environ, "LEAN_PATH": str(folder),
           "JULIA_DEPOT_PATH": os.pathsep.join([cfg["julia_cache"]["depot"], *cfg["julia_cache"]["read_depots"]])}

    def invoke(name, command, *, stream=False):
        target = folder/(name+".log")
        start = monotonic_ns()
        with target.open("wb") as out, (folder/(name+".err")).open("wb") as err:
            subprocess.run(command, check=True, cwd=ROOT, env=env, stdout=out, stderr=err,
                           input=inputs.read_bytes() if stream else b"")
        results[name] = dict(argv=[str(v) for v in command], elapsed_ns=monotonic_ns()-start, sha256=digest(target))
        return target.read_text().splitlines()

    invoke("version", [lean, "--version"])
    invoke("proof", [lean, "-o", folder/"Binding.olean", "lean/Binding.lean"])
    trust = invoke("axioms", [lean, "tests/lean/Binding.lean"])
    require(len(trust) == 8 and all(s.endswith(("does not depend on any axioms", "[propext, Quot.sound]"))
                                     for s in trust), "unexpected axiom")
    invoke("build", [cfg["julia"]["executable"], "--startup-file=no", "-O0", "--project=julia/TddESCat",
                     "tests/bench/v22_binding_cross.jl", inputs, folder/"julia.log", *extra])
    corpus = inputs.read_text().splitlines()
    expected = list(map(check, corpus))
    (folder/"python.log").write_text("\n".join(expected)+"\n")
    outputs = dict(julia=(folder/"julia.log").read_text().splitlines(),
                   lean=invoke("lean", [lean, "--run", "lean/BindingCheck.lean"], stream=True),
                   gap=invoke("gap", [native["executable"], "-A", "-q", "--quitonbreak",
                                      "-l", ";".join(native["package_roots"]), "tests/gap/v22_binding.g"], stream=True))
    for name, received in outputs.items():
        for i, (value, wanted) in enumerate(zip(received, expected, strict=True)):
            require(value == wanted, f"{name} case {i} differs {value} {wanted}")
    accepted = [s for s in expected if s.startswith("ok|")]
    require(accepted[4:6] == accepted[6:8] and len(set(x[-32:] for x in accepted)) >= 32,
            "incomplete equivalent/atom coverage")
    # Four witnesses exercise every interpreter, including the rejection
    # path. A signature alone cannot detect a swap in the actual arguments.
    require(expected[0].startswith("ok|101|"), "wrong seed")
    k = expected.index("version")-5
    mutations = [(0, k), (0, k+1), (k+2, k+3), (0, k+4)]
    require(all(expected[i] != expected[j] for i, j in mutations)
            and expected[k+2].startswith("ok|") and expected[k+3].startswith("ok|")
            and expected[k+4] == "shape", "undetected mutation")
    sources = ["lean/Binding.lean", "lean/BindingCheck.lean", "tests/lean/Binding.lean",
               "tests/gap/v22_binding.g", "tests/bench/v22_binding_cross.jl", "tests/bench/v22_binding_cross.py",
               "julia/TddESCat/src/BindingSemantics.jl", "julia/TddESCat/src/RelationEditors.jl",
               "scripts/v22_factor_uses.py"]
    report = dict(language=LANGUAGE, corpus=digest(inputs), accepted=len(accepted),
                  rejected=len(expected)-len(accepted), distinct=len(set(x[-32:] for x in accepted)),
                  mutations=len(mutations), cases=len(corpus), canonical_tables_per_case=15,
                  sources={p: digest(ROOT/p) for p in sources}, commands=results, control=False,
                  binary_sha256={str(p): digest(Path(p)) for p in
                                 (lean, cfg["julia"]["executable"], native["executable"])},
                  proof_artifact=digest(folder/"Binding.olean"),
                  outputs={name: digest(folder/(name+".log")) for name in (*outputs, "python")})
    (folder/"result.json").write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runtime", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--lean", default="lean")
    parser.add_argument("--wire", type=Path, action="append", default=[])
    args = parser.parse_args()
    binary = shutil.which(args.lean)
    require(binary is not None, "missing Lean")
    cross(args.runtime.resolve(), args.folder.resolve(), binary, [p.resolve() for p in args.wire])
