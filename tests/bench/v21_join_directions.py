"""Rebuild both operands and every ordered row-pair witness before the public action."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import argparse

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v20_target_audit import require
from tests.bench.v21_join_replay import digest, source_table
from tests.bench.v21_member_transfer import decision_inputs


def reference(stage, left, right, version, seen):
    key = digest(dict(stage=stage, left=left, right=right))
    if key in seen:
        return key, seen[key]["pairs"]
    positions = defaultdict(list)
    for j, v in enumerate(right, 1):
        positions[v].append(j)
    matches = [(i, j) for i, item in enumerate(left, 1) for j in positions.get(item, ())]
    rectangle = len(left)*len(right)
    if not rectangle:
        names = ("empty_input",)
    elif rectangle <= 4096:
        names = ("index", "scan")
    elif version == 2:
        names = ("galley", "index")
    else:
        names = ("left_index", "index")
    alternate = sorted(matches, key=lambda x: (x[1], x[0]))
    signatures = {False: digest(matches), True: digest(alternate)}
    payments = []
    for label, sequence in (("first", names), ("repeat", reversed(names))):
        for backend in sequence:
            ordered = max(len(left), len(right)) > 32 and (
                version == 3 or rectangle <= 4096 or backend == "galley")
            payments.append(dict(pass_name=label, backend=backend, count=len(matches), ordering=signatures[ordered]))
    seen[key] = dict(stage=stage, payments=payments, pairs=matches, rectangle=rectangle)
    return key, matches


def examine(public, report, version):
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    require(game == report["game"], "Wrong join input stream")
    prior = None
    seen, tasks = {}, []
    for path in sorted((public / "events").glob("*.json")):
        event = json.loads(path.read_bytes())
        check_command_binding(public, event, game, previous=prior)
        if event["action"]["id"]:
            parent, before = prior
            ref = parent["event_id"]
            frame = before["frame"][-1]
            scope, pigment = decision_inputs(frame, ref)
            _, edges, colors = source_table(frame, scope, 4)
            links = sorted(edges[0])
            ends = sorted((a,) for a, c in colors[0] if c == pigment)
            inner, pairs = reference("path", [(b,) for _, b in links], [(a,) for a, _ in links], version, seen)
            paths = sorted({(links[i-1][0], links[j-1][1]) for i, j in pairs})
            outer, _ = reference("terminal", [(b,) for _, b in paths], ends, version, seen)
            tasks.append(dict(ref=ref, sequence=event["sequence"], pigment=pigment, inner=inner, outer=outer))
        prior = event, public_response(public, event)
    require(tasks == report["tasks"] and [r["id"] for r in report["problems"]] == sorted(seen),
            "Lost or invented occurrence, input order or complete frame")
    counters = Counter()
    for packet in report["problems"]:
        expected = seen[packet["id"]]
        require(expected["stage"] == packet["stage"], "Changed projection stage")
        counters["pairs"] += len(expected["pairs"])
        counters["rectangle"] += expected["rectangle"]
        counters["large"] += int(expected["rectangle"] > 4096)
        for reading, payment in zip(packet["receipts"], expected["payments"], strict=True):
            label = payment["pass_name"]
            require(reading["pass"] == label and all(payment[k] == reading[k] for k in ("backend", "count", "ordering")),
                    f"Wrong physical backend, count or row order in {packet['id']}")
            for k in ("ns", "bytes", "compile_ns"):
                require(type(reading[k]) is int and reading[k] >= 0, "Missing physical charge")
                counters[label + "_" + k] += reading[k]
                counters[reading["backend"] + "_" + label + "_" + k] += reading[k]
    return dict(game=game, commands=len(tasks), distinct=len(seen), **counters)


def verify(artifact, paths):
    version = artifact["version"]
    require(type(version) is int and version in (2, 3), "Unexpected binary algorithm version")
    return [examine(root, case, version) for root, case in zip(paths, artifact["results"], strict=True)]


def compare_sessions(previous, current, paths):
    """Actual calls may take different routes but must deliver the same proofs."""
    from tests.bench.v21_member_session import audit_session

    require(previous["version"] == current["version"] == 1 and
            previous.get("pair_version", "exact-row-pairs/v2") == "exact-row-pairs/v2" and
            current["pair_version"] == "exact-row-pairs/v3", "Not the specified before/after comparison")
    results = []
    for path, old, new in zip(paths, previous["results"], current["results"], strict=True):
        report = {"game": old["game"]}
        for label, case in (("base", old), ("candidate", new)):
            audited = audit_session(path, case)
            require(case["review"] == case["revision"] == 1, "Changed review or observer protocol")
            report[label] = dict(ns=case["ns"], compile_ns=case["compile_ns"], allocated=case["bytes"],
                                 execution_ns=case["totals"]["execution_ns"], paid_check_ns=audited["paid_check_ns"])
        counts = Counter()
        for a, b in zip(old["results"], new["results"], strict=True):
            require(all(a[k] == b[k] for k in ("before", "sequence", "group"))
                    and all(a["query"][k] == b["query"][k] for k in ("target", "pigment", "scope")),
                    "Changed command or pre-action projection")
            for c, d in zip(a["query"]["offers"], b["query"]["offers"], strict=True):
                x, y = c["result"], d["result"]
                require(c["hot"] is d["hot"] and all(x[k] == y[k] for k in ("verdict", "result", "roots")),
                        "A different verdict, consumer result, or proof was delivered")
                counts["calls"] += 1
                counts["changed_routes"] += int(x["route"] != y["route"])
        results.append(dict(report, **counts))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument("public", nargs="+", type=Path)
    parser.add_argument("--prior-session", type=Path)
    args = parser.parse_args()
    data = json.loads(args.report.read_bytes())
    if args.prior_session:
        results = compare_sessions(json.loads(args.prior_session.read_bytes()), data, args.public)
    else:
        results = verify(data, args.public)
    print(json.dumps(dict(version=data["version"], results=results), sort_keys=True))
