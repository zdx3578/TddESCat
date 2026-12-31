"""Replay source DAGs, generated closure tables and their Lean checks."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess

from scripts.v22_operational import digest, require
from scripts.v22_pure_programs import audit_edit, demand, evaluate, machine, verify

ROOT = Path(__file__).resolve().parents[2]


def revision_source(nodes, width):
    objects = list(reversed(range(1, len(nodes)+1)))
    code = [dict(n, args=[objects[i-1] for i in n["args"]], effect="pure") for n in reversed(nodes)]
    paths = []

    def extend(prefix):
        node = code[prefix[-1]-1]
        for port, target in enumerate(node["args"], 1):
            path = [*prefix, port, target]
            paths.append(path)
            extend(path)

    for index in objects:
        extend([index])
    return dict(nodes=nodes, start=len(nodes), width=width, objects=objects, code=code,
                units=list(enumerate(objects, 1)), arrows=paths)


def replay(row):
    if row["kind"] == "contract":
        request = demand(row["view"], "agreement", **row["bind"], scope=row["scope"], build="current")
        audit = audit_edit(row["before"], row["after"], row["view"], request, row["editor"])
        require(digest(row["audit"]) == digest(audit), "scope or editor evidence changed")
        return
    projection = row["kind"] == "projection"
    source = row["stage"] if projection else row
    proof = source["proof"]
    original = verify(proof)
    body = proof["body"]
    if row["kind"] == "revision":
        require(digest(revision_source(original, len(row["inputs"]))) == digest(row["source"]),
                "changed functor, sharing, port order or operand path")
    elif projection:
        require(source["graph"] == original, "unproved graph")
        report = source["report"]
        require(digest(machine(proof, report["consumer"])) == digest(report), "unproved transitions")
    else:
        require(row["kind"] == "binary" and original == row["wire"], "changed relation")
    result = evaluate(proof, row["inputs"], row["origin"], roots=["support"], build="test",
                      roles=[p["role"] for p in body["ports"]], phase=body["phase"], domain=row.get("domain"))
    require(digest(result) == digest(row["evaluation"]), "wrong application or value")


def encode(stage):
    proof, report, graph = stage["proof"], stage["report"], stage["graph"]
    nodes = [",".join(map(str, [n["symbol"], n["port"], *n["args"]])) for n in graph]
    states = ["".join(str(int(bit)) for bit in row["q"]) for row in report["rows"]]
    return "|".join([proof["body"]["version"], proof["body"]["phase"], "complete",
                     report["consumer"], ";".join(nodes), ",".join(states)])


def corpus(rows):
    stages = [r["stage"] for r in rows if r["kind"] == "projection"]
    lines = [(encode(s), s["report"]["status"] == "closed") for s in stages]
    example = next(s for s in stages if s["report"]["status"] == "closed" and
                   s["report"]["consumer"] == "agreement")
    for i in range(6):
        modified = deepcopy(example)
        report = modified["report"]
        if i == 0:
            report["rows"].pop()
        elif i == 1:
            graph = modified["graph"]
            graph.pop(next(j for j, n in enumerate(graph) if n["symbol"].startswith("complement/")))
            for j in range(1, len(graph)):
                graph[j]["args"] = [j]
        elif i == 2:
            report["consumer"] = "changed"
        elif i == 3:
            report["rows"].append(report["rows"][0])
        elif i == 4:
            modified["graph"][-1]["args"] = [1]
        else:
            modified["proof"]["body"]["phase"] = "before"
        lines.append((encode(modified), False))
    for r in rows:
        if r["kind"] != "contract":
            continue
        for part in ("before", "after"):
            claim, proof = r["audit"][part], r[part]
            stage = dict(proof=proof, graph=verify(proof), report=claim["report"])
            line = encode(stage)
            if r["scope"] == "one":
                line += "|one"
            lines.append((line, claim["status"] == "proved"))
    return lines


def kernel(exe, out, records):
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, LEAN_PATH=str(out.resolve()))

    def run(*args, stdin=None):
        return subprocess.run([exe, *args], input=stdin, text=True, cwd=ROOT, capture_output=True,
                              env=env, check=True).stdout

    build = run("--version").strip()
    sources = ["lean/FinitePrograms.lean", "tests/lean/FinitePrograms.lean", "lean/FiniteProgramCheck.lean"]
    obj = out.resolve() / "FinitePrograms.olean"
    run("-o", str(obj), sources[0])
    axioms = run(sources[1])
    require(len(axioms.splitlines()) == 8 and "sorry" not in axioms, "unverified theorem")
    tests = corpus(records)
    inputs = "".join(line+"\n" for line, _ in tests)
    answers = run("--run", sources[2], stdin=inputs)
    require(answers.splitlines() == ["closed" if yes else "rejected" for _, yes in tests],
            "kernel runner and independent verifier disagree")
    (out/"queries.txt").write_text(inputs)
    (out/"results.txt").write_text(answers)
    (out/"axioms.txt").write_text(axioms)
    files = {name: ROOT/name for name in sources}
    files.update({p.name: p for p in out.iterdir() if p.name in
                  ("queries.txt", "results.txt", "axioms.txt", obj.name)})
    summary = dict(build=build, checked=len(tests), closed=sum(yes for _, yes in tests),
                   hashes={name: sha256(p.read_bytes()).hexdigest() for name, p in files.items()})
    (out/"evidence.json").write_text(json.dumps(summary, sort_keys=True) + "\n")
    return dict(build=build, checked=summary["checked"], closed=summary["closed"], identity=digest(summary))


def audit(rows):
    for r in rows:
        replay(r)
    revision = next(r for r in rows if r["kind"] == "revision")
    agree = next(r for r in rows if r["kind"] == "projection" and
                 r["stage"]["report"]["consumer"] == "agreement" and
                 r["stage"]["report"]["status"] == "closed")
    for i in range(10):
        row = deepcopy(revision if i < 5 else agree)
        if i == 0:
            row["source"]["arrows"].pop()
        elif i == 1:
            row["source"]["code"][0]["effect"] = "dispatch"
        elif i == 2:
            row["proof"]["uses"][2].pop()
        elif i == 3:
            row["inputs"][1] += 1
        elif i == 4:
            row["proof"]["body"]["ports"][0]["role"] += 1
        elif i == 5:
            row["stage"]["report"]["rows"].pop()
        elif i == 6:
            row["stage"]["graph"].pop()
        elif i == 7:
            row["stage"]["report"]["consumer"] = "changed"
        elif i == 8:
            row["evaluation"]["authority"] = True
        else:
            row["origin"] += "!"
        try:
            replay(row)
        except ValueError:
            continue
        raise ValueError(f"accepted forged producer {i}")
    contracts = [r for r in rows if r["kind"] == "contract"]
    if contracts:
        require([r["audit"]["after"]["status"] for r in contracts] == ["proved", "proved", "refuted"],
                "lost scope rejection")
        for i in range(5):
            row = deepcopy(contracts[0])
            if i == 0:
                row["scope"] = "nonempty"
            elif i == 1:
                row["bind"]["at"] += 1
            elif i == 2:
                row["audit"]["after"]["report"]["rows"].pop()
            elif i == 3:
                row["view"]["roles"][0] += 1
            else:
                row["editor"] += "!"
            try:
                replay(row)
            except ValueError:
                continue
            raise ValueError(f"accepted forged use {i}")
    return dict(issued=Counter(r["kind"] for r in rows), rejected=15 if contracts else 10, corpus=digest(rows))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--issued", required=True, type=Path)
    parser.add_argument("--lean", type=Path)
    parser.add_argument("--proof", type=Path)
    args = parser.parse_args()
    records = [json.loads(line) for line in args.issued.read_text().splitlines()]
    results = audit(records)
    if args.lean:
        require(args.proof, "missing kernel output directory")
        results["kernel"] = kernel(args.lean.resolve(), args.proof, records)
    print(json.dumps(results, sort_keys=True))
