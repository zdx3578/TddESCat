"""Reconstruct exact profile operands and all detached challenges from original public frames."""

import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v21_join_replay import digest, source_table
from tests.bench.v21_member_live import live_report


def expected(public):
    receipts = live_report(public)
    with (public / "learning/execution.jsonl").open() as stream:
        calls = [r["input"] for line in stream if '"member_activity"' in line
                 for r in json.loads(line)["member_activity"] if r["kind"] == "comparison"]
    require(calls and len(calls) == receipts["counts"]["paid_pairs"], "Missing live query")

    @lru_cache(maxsize=64)
    def tables(scope, d):
        require(scope[0] == "visible-frame" and scope[2] == "components-exact" and scope[4] == "before",
                "Not a public component scope")
        event = json.loads((public / "events" / (scope[1] + ".json")).read_bytes())
        require(event["completion"] == "confirmed" and event["event_id"] == scope[1], "Missing source")
        return source_table(public_response(public, event)["frame"][-1], list(scope), d)

    bindings, records, seen = [], [], {}
    for index, x in enumerate(calls, 1):
        rights = x["rights"]
        d, = [d for d in (4, 8) if sorted(rights) == [f"adjacent-{d}", f"color-{d}"]]
        scope, who = tuple(x["scope"]), x["target"]
        require(scope[1] == x["event"], "Detached frame")
        key = (scope, d, who)
        if key not in seen:
            target, (edges, edge_end), (colors, color_end) = tables(scope, d)
            require(target == who, "Wrong subject")
            neighbors = {v for (u, v) in edges if u == who}
            histogram = Counter(c for v, c in colors if v in neighbors)
            counts = [histogram[i] for i in range(16)]
            answer = dict(roles=len(neighbors), counts=counts)
            edge = firstcolor = None
            if neighbors:
                v = min(neighbors)
                edge = dict(ref=edges[who, v], answer=None)
                firstcolor = dict(ref=colors[min(row for row in colors if row[0] == v)], answer=None)
            opposite = tables(scope, 8 if d == 4 else 4)[2][1]
            cuts = dict(edge=edge, firstcolor=firstcolor, event=dict(ref=scope[1], answer=None),
                        adjacency=dict(ref=edge_end, answer=None), palette=dict(ref=color_end, answer=None),
                        independent=dict(ref=opposite, answer=answer))
            for cut in cuts.values():
                if cut is not None:
                    cut["reopened"] = digest(answer)
            records.append(dict(scope=list(scope), d=d, target=who, index=index, initial=answer, cuts=cuts,
                                restored=answer))
            seen[key] = len(records)
        bindings.append(seen[key])
    return dict(bindings=bindings, records=records)


def check(want, got, *, diagnostic=False):
    require(digest(want["bindings"]) == digest(got["bindings"]), "Changed call or duplicate")
    totals = Counter()
    first = {}
    for ref, row in zip(want["records"], got["records"], strict=True):
        require(digest({k: v for k, v in row.items() if k != "cuts"}) ==
                digest({k: v for k, v in ref.items() if k != "cuts"}), "Wrong profile or restored state")
        require(row["cuts"].keys() == ref["cuts"].keys(), "Incomplete withdrawal list")
        for key, cut in ref["cuts"].items():
            actual = row["cuts"][key]
            if cut is None:
                require(actual is None, "An empty neighborhood has no row to withdraw")
                continue
            require(actual["ref"] == cut["ref"], "Different evidence was removed")
            require(actual.keys() == cut.keys() and actual["reopened"] == cut["reopened"],
                    "Failed to restore the original proof")
            totals[key] += 1
            if digest(actual) != digest(cut):
                require(diagnostic and cut["answer"] is None and digest(actual["answer"]) == digest(ref["initial"]),
                        "Changed answer after withdrawal")
                totals["stale_" + key] += 1
                first.setdefault(key, ref["index"])
    if not diagnostic:
        require(digest(want) == digest(got), "Unexpected material")
    return dict(calls=len(want["bindings"]), distinct=len(want["records"]), cuts=dict(totals),
                first_stale=first, diagnostic=diagnostic)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--diagnose-previous", type=Path)
    args = parser.parse_args()
    want = expected(args.public)
    if args.diagnose_previous:
        print(json.dumps(check(want, json.loads(args.diagnose_previous.read_bytes()), diagnostic=True)))
    print(json.dumps(check(want, json.loads(args.reference.read_bytes()))))
