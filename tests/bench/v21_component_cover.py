"""Independent finite proof of inclusion, ordered prices and real source reconstruction."""

import argparse
import json
from pathlib import Path
from statistics import median

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v14_numeric_process import unpack_term
from tests.bench.v21_join_replay import source_table
from tests.bench.v21_member_live import live_report
from tests.bench.v21_member_terms import member_dictionary, parse_guard, tasks, verify_physical


def certificate(text, ops, definitions):
    """Propagate columns forwards. Retain exactness only for an unfiltered image."""
    grants = []

    def columns(node):
        if node["kind"] == "Param":
            return []
        operation = ops[node["operator"]]["descriptor"]
        kind, layout = operation["kind"], operation["layout"]
        inputs = [columns(c) for c in node["args"]]
        if kind == "Atom":
            require(layout["phase"] == "before", "Not a public pre-action atom")
            return [(layout["name"], i, True) for i in range(2)]
        if kind == "SelectEqual":
            return [(name, i, False) for name, i, _ in inputs[0]]
        if kind in ("Project", "Rename"):
            return [inputs[0][i] for i in layout["columns"]]
        if kind == "Join":
            joined = inputs[0]+inputs[1]
            return [(*joined[i][:2], False) for i in layout["output"]]
        if kind == "Union":
            return [("", -1, False)] * len(inputs[0])
        require(kind == "CountDistinct", "Unknown proof constructor")
        keys = [inputs[0][i] for i in layout["groups"]]
        require(len(keys) == len(inputs[1]), "Group arity mismatch")
        if len(keys) == 1:
            source, i, _ = keys[0]
            domain, col, exact = inputs[1][0]
            for d in (4, 8):
                if source == f"adjacent-{d}" and domain == f"color-{d}" and exact and col == 0 and i in (0, 1):
                    grants.append((d, i))
        return [("", -1, False)] * (len(keys)+1)

    columns(parse_guard(unpack_term(text, definitions)))
    require(len(grants) <= 1, "No nested count authorization in this audit")
    return next(iter(grants), None)


def originals(public, sample):
    ledger = live_report(public)
    with (public / "learning/execution.jsonl").open() as stream:
        rows = [r for line in stream if '"member_activity"' in line
                for r in json.loads(line)["member_activity"] if r["kind"] == "comparison"]
    require(rows and len(rows) == ledger["counts"]["paid_pairs"], "Unbound comparison")
    seen = tasks(public, sample, rows)
    texts = {row["input"]["term"] for row in rows}
    ops, defs = member_dictionary(public, sample, texts)
    authorized = {text: certificate(text, ops, defs) for text in texts}
    active, cached = set(), {}
    for label, row in zip(sample["bindings"], rows, strict=True):
        query = row["input"]
        grant = authorized[query["term"]]
        if grant is None:
            continue
        d, column = grant
        scope = tuple(query["scope"])
        if (scope, d) not in cached:
            event = json.loads((public / "events" / (scope[1]+".json")).read_bytes())
            frame = public_response(public, event)["frame"][-1]
            _, edges, colors = source_table(frame, list(scope), d)
            cached[scope, d] = (edges[0], {key for key, _ in colors[0]})
        edges, colors = cached[scope, d]
        require(all(edge[column] in colors for edge in edges), "Domain does not cover every group")
        active.add(label)
    return seen, active


CHARGES = ("gc_ns", "input_ns", "input_bytes", "input_gc_ns", "input_compile_ns")


def check_charges(data, stats):
    require(all(type(data.get(k)) is int and data[k] >= 0 for k in CHARGES), "Missing price boundary")
    for dimension in ("ns", "bytes"):
        paid = stats[f"terms_pair_{dimension}"] + stats[f"repeated_pair_{dimension}"]
        require(paid <= data[f"input_{dimension}"] <= data[dimension], "Inconsistent nested cost")
    require(data["input_gc_ns"] <= data["gc_ns"], "Invalid GC charge")
    stats.update({key: data[key] for key in CHARGES})
    stats["audit_ns"] = data["ns"]-data["input_ns"]


def check_packet(data, original, seen, active, enabled):
    fields = ("version", "job", "signature_hash", "library_hash", "definition", "bindings", "contexts", "programs")
    require(data["enabled"] is enabled and all(data[k] == original[k] for k in fields),
            "Different price input or dictionary")
    stats = verify_physical(data, seen)
    for label, item in data["terms"].items():
        expected = original["terms"][label]
        require(all(item[arm]["result"] == expected[arm]["result"] for arm in ("direct", "pull")),
                "Reply or proof differs from the original interpreter")
        witness = item["pull"]["work"]["handler"]
        baseline = expected["pull"]["work"]["handler"]
        status = witness.get("counts", {})
        permitted = enabled and label in active
        require(status.get("inclusions", 0) == int(permitted), "Changed source of inclusion")
        if not permitted:
            require(witness == baseline, "Changed physical reach without a proof")
        else:
            require(status["domain_rows"] == status["key_rows"] == status["rechecks"] == 0,
                    "Still scanning both relations after the proof")
            require(all(status[f] == baseline["counts"][f] for f in
                        ("domains", "inputs", "distinct", "exceeded", "outputs", "open")),
                    "Unlicensed deletion of essential count work")
    check_charges(data, stats)
    eligible = [data["repeated"][label] for label in active]
    stats.update(ns=data["ns"], compile_ns=data["compile_ns"], allocated=data["bytes"],
                 count_ns=sum(row["pull"]["ns"] for row in eligible),
                 count_bytes=sum(row["pull"]["bytes"] for row in eligible))
    return stats


def compare(public, paths):
    result = []
    original = None
    version = json.loads((public / "learning/session.json").read_bytes()).get("join_pair_version") or 2
    first = []
    for path in paths:
        index = json.loads((path / "index.json").read_bytes())
        start = index["start"]
        first.append(start)
        require(type(start) is bool and len(index["costs"]) == 12, "Incomplete paired schedule")
        entries = iter(index["costs"])
        pairs = []
        for i in range(1, 7):
            pair = {}
            front = start if i % 2 else not start
            for enabled in (front, not front):
                entry = next(entries)
                method = "proof" if enabled else "reference"
                file = f"{i}-{method}.json"
                require((entry["i"], entry["file"]) == (i, file) and entry["first"] is front
                        and entry["enabled"] is enabled, "Trial was reordered")
                data = json.loads((path / file).read_bytes())
                require(data["version"] == version and type(entry["storage_ns"]) is int and entry["storage_ns"] >= 0
                        and all(data[k] == entry[k] for k in ("ns", "bytes", "compile_ns", *CHARGES)),
                        "Changed protocol or cost receipt")
                if original is None:
                    require(not enabled, "Supply the unoptimized reference first")
                    original = data
                    seen, active = originals(public, original)
                pair[method] = check_packet(data, original, seen, active, enabled)
                pair[method]["storage_ns"] = entry["storage_ns"]
            pairs.append(pair)
        hot = pairs[1:]
        fields = ("ns", "allocated", "repeated_pull_ns", "repeated_pull_bytes", "count_ns", "count_bytes",
                  "storage_ns", "audit_ns", *CHARGES)
        change = {}
        for field in fields:
            diffs = [r["reference"][field] - r["proof"][field] for r in hot]
            change[field] = dict(median=median(diffs), better=sum(d > 0 for d in diffs), total=sum(diffs))
        result.append(dict(first_proof=start, differences=change, pairs=pairs))
    require(first == [False, True], "Missing counterbalanced sessions")
    return dict(distinct=len(seen), eligible=len(active), result=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    parser.add_argument("paths", type=Path, nargs=2)
    args = parser.parse_args()
    print(json.dumps(compare(args.public, args.paths), sort_keys=True, indent=2))
