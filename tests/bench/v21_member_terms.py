"""Rebuild already paid Boolean comparisons from public supports and typed dictionaries."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v14_numeric_process import term_text
from tests.bench.v16_relation_evidence import guard_operand_rows, guard_registry
from tests.bench.v21_join_replay import digest, source_table
from tests.bench.v21_member_live import live_report
from tests.bench.v21_paid_conditions import PaidConditions


def parse_guard(text):
    tokens = iter(re.findall(r"[^()\s]+|[()]", text))

    def visit(token):
        if token == "$0":
            return dict(kind="Param", index=0)
        require(token == "(", "Unexpected relation slot")
        name = next(tokens, "")
        require(re.fullmatch(r"(?:op|lib)_[a-f0-9]{64}", name), "Unsealed primitive")
        args = []
        for child in tokens:
            if child == ")":
                return dict(kind="Call", operator=name, args=args)
            args.append(visit(child))
        raise ValueError("Unclosed term")

    root = visit(next(tokens, ""))
    require(next(tokens, None) is None and term_text(root, ["$0"]) == text, "Changed ordered program")
    return root


def member_dictionary(public, artifact, texts):
    name = artifact["job"]
    require(re.fullmatch(r"job-[0-9]{6,}", name), "Invalid dictionary path")
    job = public / "learning" / name / "input"

    def read(file, field):
        payload = (job / file).read_bytes()
        require(sha256(payload).hexdigest() == artifact[field], "Different binding dictionary")
        return json.loads(payload)

    signature = read("signature.json", "signature_hash")
    libraries = read("initial_library.json", "library_hash")
    index = {row["stable_id"]: row for row in libraries}
    require(len(index) == len(libraries), "Repeated program definition")
    used = set()
    pending = [s for t in texts for s in re.findall(r"lib_[a-f0-9]{64}", t)]
    while pending:
        name = pending.pop()
        if name in used:
            continue
        require(name in index, "Missing issued library method")
        used.add(name)
        pending.extend(index[name]["definition"]["dependencies"])
    if used:
        entries = [index[k] for k in sorted(used)]
        ops, definitions = guard_registry(dict(signature=signature, definition_library=entries[:-1]), entries[-1])
    else:
        ops, definitions = {op["symbol"]: op for op in signature["operators"]}, {}
    require(len(ops) == len(signature["operators"]), "Repeated operator")
    for text in texts:
        for ref in re.findall(r"op_[a-f0-9]{64}", text):
            op = ops[ref]
            payload = [op[k] for k in ("inputs", "output", "read_rule", "semantic_version", "descriptor")]
            require(ref == "op_" + digest(["operator-v1", *payload]), "Changed primitive semantics")
    return ops, definitions


def tasks(public, artifact, rows, *, conditions=None):
    texts = {row["input"]["term"] for row in rows}
    programs = {t: parse_guard(t) for t in texts}
    ops, definitions = member_dictionary(public, artifact, texts)
    if conditions is not None:
        conditions.bind(texts, ops, definitions, parse_guard)
    bindings, seen, scopes, atoms, supports = [], {}, set(), {}, {}
    for row in rows:
        src = row["input"]
        scope = tuple(src["scope"])
        scopes.add(scope)
        require(row["price"]["handler"] == artifact["definition"] and
                src["event"] == scope[1] and scope[0] == "visible-frame" and scope[2] == "components-exact"
                and scope[-1] == "before", "Unbound handler or support")
        code = digest([src[k] for k in ("term", "scope", "target", "rights")])
        bindings.append(code)
        if code not in seen:
            names = src["rights"]
            choices = [d for d in (4, 8) if names and set(names) <= {f"adjacent-{d}", f"color-{d}"}]
            require(len(choices) == 1, "Unverified source class")
            d = choices[0]
            if (scope, d) not in atoms:
                original = json.loads((public / "events" / (scope[1]+".json")).read_bytes())
                require(original["event_id"] == scope[1] and original["completion"] == "confirmed", "Unbound event")
                frame = public_response(public, original)["frame"][-1]
                subject, edges, colors = source_table(frame, list(scope), d)
                atoms[scope, d] = (subject, {f"adjacent-{d}": set(edges[0]), f"color-{d}": set(colors[0])})
            subject, available = atoms[scope, d]
            tables = {k: available[k] for k in names}
            if conditions is not None:
                supports[code] = (subject, tables)
            query = guard_operand_rows(programs[src["term"]], [None], ops, definitions, tables)
            verdict = "proven" if (src["target"],) in query else "disproven"
            seen[code] = (verdict, sum(map(len, tables.values())), row["demand_first"])
        verdict, amount, _ = seen[code]
        require(all(row[k]["result"]["verdict"] == verdict for k in ("direct", "pull"))
                and src["input_size"] == amount, "Paid membership cost concerns another query")
        if conditions is not None:
            subject, tables = supports[code]
            conditions.observe(src, subject, tables, verdict, row["order"])
    require(len(scopes) == artifact["contexts"] and len(texts) == artifact["programs"]
            and bindings == artifact["bindings"], "Lost a binding, call or issued term")
    return seen


def verify_physical(artifact, seen):
    require(set(seen) == artifact["terms"].keys() == artifact["repeated"].keys(), "Missing physical input")
    require(all(type(artifact[f]) is int and artifact[f] >= 0 for f in ("ns", "bytes", "compile_ns")),
            "Missing aggregate measurements")
    totals = Counter()
    for k, (verdict, size, first) in seen.items():
        for leg in ("terms", "repeated"):
            data = artifact[leg][k]
            require(type(first) is bool and data["first"] is (first if leg == "terms" else not first)
                    and type(data["input_size"]) is int and data["input_size"] == size,
                    "Order, source or volume mismatch")
            for obj, part in ((data, "pair"), (data["pull"], "pull"), (data["direct"], "direct")):
                for field in ("ns", "bytes", "compile_ns"):
                    value = obj[field]
                    require(type(value) is int and value >= 0, "Missing physical charge")
                    totals[f"{leg}_{part}_{field}"] += value
                if part == "pair":
                    continue
                proof = obj["result"]["witness"]
                require(obj["result"]["verdict"] == verdict and isinstance(proof, str)
                        and re.fullmatch("witness-[a-f0-9]{64}", proof)
                        and obj["result"] == artifact["terms"][k][part]["result"], "Truth or proof changed")
            expense = data["pull"]["work"]["handler"]
            require(type(expense["deliveries"]) is int and expense["deliveries"] == 1
                    and type(expense["waits"]) is int and expense["waits"] == 0
                    and expense == artifact["terms"][k]["pull"]["work"]["handler"],
                    "Pull did not deliver the same work exactly once")
            for key in ("positions", "probes", "examined", "lookups", "pairs", "grouped"):
                require(type(expense[key]) is int and expense[key] >= 0, "Invalid physical reach")
                totals[f"{leg}_{key}"] += expense[key]
            if "counts" in expense:
                totals[f"{leg}_count_guards"] += 1
                for key, amount in expense["counts"].items():
                    require(type(amount) is int and amount >= 0, "Invalid count scan")
                    totals[f"{leg}_count_{key}"] += amount
    return dict(totals)


def verify(public, artifact):
    report = live_report(public)
    session = json.loads((public / "learning/session.json").read_bytes())
    version = session.get("join_pair_version") or 2
    proof = artifact.get("component_key_version", 0)
    require(type(proof) is int and proof == session.get("component_key_version", 0), "Changed count protocol")
    require(type(artifact["version"]) is int and artifact["version"] == version, "Changed physical protocol")
    with (public / "learning/execution.jsonl").open() as stream:
        rows = [r for line in stream if '"member_activity"' in line
                for r in json.loads(line)["member_activity"] if r["kind"] == "comparison"]
    require(rows and len(rows) == report["counts"]["paid_pairs"], "Detached from paid requests")
    conditions = PaidConditions()
    seen = tasks(public, artifact, rows, conditions=conditions)
    return dict(calls=len(rows), distinct=len(seen), programs=artifact["programs"], contexts=artifact["contexts"],
                conditions=conditions.summary(), **verify_physical(artifact, seen))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.public, json.loads(args.report.read_bytes())), sort_keys=True))
