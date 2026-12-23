"""Read-only cross-backend comparison on two-hop queries reconstructed from public pixels."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import argparse
import json
import subprocess
import time

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v21_join_replay import extract, source_table


EFFEKT = ("cata", "para", "ana", "hylo")
CHUI = EFFEKT + ("histo", "futu", "apo", "zygo", "chrono", "cataM", "hyloM", "anaM")
UNFOLD = {"ana", "hylo", "futu", "chrono", "anaM", "hyloM", "solver"}
VERSIONS = ("original", "one", "last", "reader", "restored", "subject_one", "subject_last", "reopened")


def rebuild(public, cases):
    """Take only the source references, operation identity and withdrawal edits from the ledger."""
    verified = json.loads(json.dumps(extract(public)))
    require(verified == json.loads(cases.read_bytes()), "Original operation ledger changed")
    for c in verified["cases"]:
        event = json.loads((public / "events" / (c["event"] + ".json")).read_bytes())
        frame = public_response(public, event)["frame"][-1]
        target, edge, colors = source_table(frame, c["scope"], c["connectivity"])
        require(target == c["subject"] and edge[1] and colors[1], "Missing public subject or domain")
        # No unrestricted product. Bind the desired pigment before opening the second edge.
        ends = {role for role, value in colors[0] if value == c["pigment"]}
        suffix = defaultdict(list)
        for mid, end in edge[0]:
            if end in ends:
                suffix[mid].append(end)
        paths = sorted((x, y, z) for x, y in edge[0] for z in suffix.get(y, ()))
        basis = [dict(key=x, nodes=[x, y, z], parents=[edge[0][x, y], edge[0][y, z],
                                                      colors[0][z, c["pigment"]]]) for x, y, z in paths]
        for generation, (version, stage) in enumerate(zip(VERSIONS, c["stages"], strict=True)):
            require(stage["stage"] == version, "Missing continuation version")
            cut = {tuple(row) for row in stage["cut"]}
            keys = [x if (x, y) not in cut and (y, z) not in cut else "-" for x, y, z in paths]
            require(len(set(keys) - {"-"}) == stage["outer"]["rows"]
                    and bool(stage["outer"]["completion"]) == (not cut), "Conflicting source projection")
            for stop in ([len(keys), len(keys) // 2] if not generation else [len(keys)]):
                closed = not cut and stop == len(keys)
                record = dict(request=c["request"], scope=c["scope"], cutoff=event["sequence"] + 1,
                              stage=version, version=generation,
                              reads=basis[:stop], cut=stage["cut"], bound=stop, complete=closed)
                yield record, keys[:stop]


def export(public, cases, out):
    out.mkdir()
    ledger, forms = [], []
    for rec, keys in rebuild(public, cases):
        ledger.append(rec)
        forms.append(" ".join(["closed" if rec["complete"] else "open", *keys]))
    require(ledger, "There were no public inputs")
    (out / "layers").write_text("".join(x + "\n" for x in forms))
    (out / "contexts.json").write_text(json.dumps(
        [{k: rec[k] for k in ("request", "scope", "cutoff", "version")} for rec in ledger]))
    (out / "inputs.json").write_text(json.dumps(dict(source=sha256(cases.read_bytes()).hexdigest(),
                                                   cases=ledger), separators=(",", ":")))
    print(len(ledger), "frozen inputs")


def truth(rows, closed, scheme):
    keys = set(rows) - {"-"}
    answer = str(len(keys)) if closed else "?"
    steps = ["U" + s for s in [*rows, "."]] if scheme in UNFOLD else []
    steps.extend("F" + s for s in [".", *reversed(rows)])
    return answer, sorted(keys), steps


def native(exe, tokens):
    proc = subprocess.run([str(exe), *tokens], capture_output=True, check=True, text=True, timeout=10)
    require(not proc.stderr, "Unexpected native diagnostic")
    return list(proc.stdout.splitlines())


def decode(lines):
    records = {}
    for name in EFFEKT:
        require(lines and lines.pop(0) == name, "Missing native request")
        steps, keys = [], []
        while lines and lines[0].startswith(("U ", "F ")):
            steps.append(lines.pop(0).replace(" ", ""))
        while lines and lines[0].startswith("K "):
            keys.append(lines.pop(0)[2:])
        records[name] = (lines.pop(0), sorted(keys), steps)
    require(not lines, "Extra native request")
    return records


def load(file):
    records = defaultdict(dict)
    for line in file.read_text().splitlines():
        i, name, answer, keys, steps = line.split("|")
        group = records[int(i)]
        require(name not in group, "Duplicate delivery")
        group[name] = (answer, keys.split(",") if keys else [], steps.split(","))
    return records


def verify(public, cases, out, binaries):
    original = json.loads((out / "inputs.json").read_bytes())
    require(original["source"] == sha256(cases.read_bytes()).hexdigest(), "Unbound source")
    contexts = json.loads((out / "contexts.json").read_bytes())
    require(contexts == [{k: c[k] for k in ("request", "scope", "cutoff", "version")}
                         for c in original["cases"]], "Changed activation version")
    inputs = (out / "layers").read_text().splitlines()
    groups = [("chui", CHUI), ("ext", ("state",)), ("v21", ("solver",))]
    results = {k: load(out / k) for k, _ in groups}
    require(all(set(v) == set(range(1, len(inputs)+1)) for v in results.values()), "Incomplete deliveries")
    stats = Counter()
    frames, calls = set(), set()
    with (out / "native.jsonl").open("x") as log:
        for i, (args, rec, (before, keys)) in enumerate(
                zip(inputs, original["cases"], rebuild(public, cases), strict=True), 1):
            require(before == rec and args.split() == ["closed" if rec["complete"] else "open", *keys],
                    "Input not reconstructable")
            frames.add(rec["scope"][1])
            calls.add(rec["request"])
            stats["cases"] += 1
            stats["occurrences"] += len(keys)
            stats["unknown"] += not rec["complete"]
            stats["withdrawn_occurrences"] += keys.count("-")
            stats["repeated_live_keys"] += len(keys) - keys.count("-") - len(set(keys) - {"-"})
            for backend, schemes in groups + [("opt", EFFEKT), ("plain", EFFEKT)]:
                if backend in results:
                    actual = results[backend][i]
                else:
                    start = time.perf_counter_ns()
                    raw = native(binaries[backend], args.split())
                    elapsed = time.perf_counter_ns() - start
                    stats[backend + "_process_ns"] += elapsed
                    print(json.dumps([i, backend, raw, elapsed], separators=(",", ":")), file=log)
                    actual = decode(raw)
                require(set(actual) == set(schemes), "Wrong scheme coverage")
                for scheme, value in actual.items():
                    require(value == truth(keys, rec["complete"], scheme), f"Disagreement at {i}/{backend}/{scheme}")
                    stats[backend] += 1
                    stats[backend + "_observed_steps"] += len(value[2])
    stats.update(frames=len(frames), requests=len(calls))
    print(json.dumps(stats, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("cases", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", nargs=2, type=Path, metavar=("OPT", "PLAIN"))
    args = parser.parse_args()
    if args.verify:
        verify(args.public, args.cases, args.output, dict(zip(("opt", "plain"), args.verify, strict=True)))
    else:
        export(args.public, args.cases, args.output)
