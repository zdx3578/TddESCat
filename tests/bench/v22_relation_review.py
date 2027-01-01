"""Score the locked public replies. No scoring module is loaded by the learner."""
import argparse
import ast
from collections import Counter, defaultdict
from functools import lru_cache
import gzip
from itertools import combinations
import json
from pathlib import Path

import numpy as np
from scripts.v22_answer_balance import Balance
from tests.bench.v22_relation_certificates import checked
from tests.bench.v22_relation_induction import subtract, add, follow
from tests.bench.v22_relation_replay import BATCHES, ROOT, archive, digest, pack, raw_frame, require, supports


def isolate(path, functions):
    # Fixed, trusted project functions only. Do not import the game driver.
    syntax = ast.parse((ROOT / path).read_bytes())
    definitions = [item for item in syntax.body if isinstance(item, ast.FunctionDef) and item.name in functions]
    require(sorted(node.name for node in definitions) == sorted(functions), "missing reference definition")
    namespace = dict(combinations=combinations, Counter=Counter, require=require)
    exec(compile(ast.Module(body=definitions, type_ignores=[]), path, "exec"), namespace)
    return namespace


projection = isolate("scripts/v22_motion_revisions.py", ["partition", "project"])["project"]
reference = isolate("tests/bench/v22_finite_transports.py", ["intervals", "move", "advance"])


def read_edges(edges):
    return tuple((tuple(start), tuple(end)) for start, end in edges)


def forced(data, query):
    """Exact one-hole test on partial observed maps, prior to graph completion.

    One symbol suffices for any fresh point because the equations only test
    equality. Undefined paths give no negative evidence. No injection premise.
    """
    edges = read_edges(data["edges"])
    require(query not in dict(edges), "query must be withdrawn")
    peers = [(read_edges(item["edges"]), item["laws"]) for item in data["comparison"]["witnesses"]]
    points = {point for table in [edges, *(other for other, _ in peers)] for edge in table for point in edge}
    points.add(query)
    def valid(value):
        current = dict(edges)
        current[query] = value
        for history, laws in peers:
            maps = current, dict(history)
            for left, right, _ in laws:
                for start in points:
                    one, two = follow(maps, left, start), follow(maps, right, start)
                    if one is not None and two is not None and one != two:
                        return False
        return True
    allowed = [point for point in sorted(points) if valid(point)]
    fresh = valid("distinct")
    return dict(possible=allowed, fresh=fresh, answer=allowed[0] if not fresh and len(allowed) == 1 else None)


def shapes(folder, batch, inputs):
    # The scorer reconstructs normalized shapes from public pre-frames;
    # it rejects any mismatch with the shape committed by the learner.
    needed = {}
    with (folder / (batch + ".jsonl")).open() as records:
        for row in map(json.loads, records):
            if row.get("multiple"):
                needed.setdefault(row["form"], (row["game"], row["event"], row["color"], row["frame"]))
    jobs = defaultdict(lambda: defaultdict(list))
    for shape, (game, step, color, before) in needed.items():
        jobs[game][step].append((shape, color, before))
    result = {}
    from tests.bench.v22_relation_replay import BOOK
    for name in BOOK[batch]["files"]:
        targets = jobs[name[:4]]
        if not targets:
            continue
        path, _ = archive(batch, name, inputs)
        with gzip.open(path, "rt") as stream:
            for row in map(json.loads, stream):
                if row["kind"] == "receipt":
                    last = row["value"]["frame"][-1]
                elif row["kind"] == "dispatch" and row["number"] in targets:
                    before = raw_frame(last)
                    for key, color, commitment in targets.pop(row["number"]):
                        form, _ = supports(before)[color]
                        require(digest(form) == key and digest(before) == commitment, "role changed")
                        result[key] = tuple(map(tuple, np.frombuffer(form, dtype="i1").reshape(-1, 2).tolist()))
                    if not targets:
                        break
    require(result.keys() == needed.keys(), "unrecovered shape")
    return result


@lru_cache(maxsize=None)
def specialized(edges, query, form):
    def body(origin):
        return frozenset(add(origin, offset) for offset in form)
    pairs = [(body(start), body(end)) for start, end in edges]
    rules = [r for axis in range(2) for r in reference["intervals"](pairs, 64, axis)]
    if not rules:
        return None
    status, answer = reference["advance"](body(query), rules)
    if status != "defined":
        return None
    origin = min(answer, key=lambda point: (point[1], point[0]))
    return origin if body(origin) == answer else "nontranslated"


def score_case(data, query, form):
    edges = read_edges(data["edges"])
    original = projection([(src,) for src, dst in edges], [subtract(dst, src) for src, dst in edges], (query,))
    old = None if original["answer"] is None else add(query, original["answer"])
    hole = forced(data, query) if query not in dict(edges) else None
    law = data["comparison"]["value"]
    peer = None if hole is None else hole["answer"]
    scores = dict(original=old, special=specialized(edges, query, form), last=data["previous"],
                  nearest=data.get("nearest"), local=data["local"], one_pass=data["once"],
                  pooled=data["mixed"], closed=data["answer"], law=law, forced=peer,
                  agreed=law if peer is not None and list(peer) == law else None)
    return {key: list(val) if isinstance(val, tuple) else val for key, val in scores.items()}, original["status"], hole


class Ledger:
    def __init__(self):
        self.tables = defaultdict(lambda: defaultdict(Balance))
        self.comparisons = defaultdict(lambda: defaultdict(Counter))
        self.kinds = defaultdict(Counter)

    def record(self, label, game, scores, actual, status):
        self.kinds[label][status] += 1
        for name, value in scores.items():
            self.tables[label][name].record(game, scores["original"], value, actual)
            if scores["law"] is not None:
                cells = self.comparisons[label][name]
                cells["asked"] += 1
                cells["answered"] += value is not None
                cells["right"] += value == actual
                cells["gain"] += value != actual and scores["law"] == actual
                cells["loss"] += value == actual and scores["law"] != actual

    def results(self):
        return {label: dict(original_states=self.kinds[label], compared_on_law=self.comparisons[label],
                            methods={name: table.summarize() for name, table in methods.items()})
                for label, methods in self.tables.items()}


def review(folder, inputs):
    ledger, seen, roles, info, attempts = Ledger(), set(), set(), {}, {}
    with (folder / "challenges.jsonl").open("x") as challenges:
        for batch in BATCHES:
            info[batch] = checked(folder, batch)
            forms = shapes(folder, batch, inputs)
            fresh, counts = set(), Counter()
            for game, step, frame, command, side in json.loads((folder / (batch + ".calls")).read_bytes()):
                key = game, frame, tuple(command)
                counts["side" if side else "main"] += 1
                if key not in seen:
                    counts["new_side" if side else "new_main"] += 1
                    fresh.add((game, step, side))
                seen.add(key)
            attempts[batch] = counts
            with (folder / (batch + ".jsonl")).open() as stream:
                for row in map(json.loads, stream):
                    if not row.get("multiple"):
                        continue
                    game, query, actual = row["game"], tuple(row["point"]), row["actual"]
                    new = (game, row["event"], row["fork"]) in fresh
                    tag = "fork" if row["fork"] else batch
                    role = game, row["color"], row["form"], tuple(row["command"]), query
                    new_role = role not in roles
                    roles.add(role)
                    phase = "development" if batch in BATCHES[:2] else "held"
                    for data, erased in [(row, False)] + ([(row["masked"], True)] if "masked" in row else []):
                        scores, origin, options = score_case(data, query, forms[row["form"]])
                        labels = [tag + ("/masked" if erased else "/all")]
                        if not erased and not row["seen"]:
                            labels.append(tag + "/unseen")
                            if new:
                                labels += [tag + "/fresh", phase + "/fresh", "all/fresh"]
                                if new_role:
                                    labels.append(phase + "/first_role")
                                result = {key: row[key] for key in ("game","event","command","color","mass","point",
                                                                     "frame","form","edges","sources","actual","fork")}
                                result.update(batch=batch, classification=origin, options=options,
                                              status=data["status"], scores=scores,
                                              peer=data["comparison"]["reason"], first_role=new_role)
                                challenges.write(pack(result) + "\n")
                        for label in labels:
                            ledger.record(label, game, scores, actual, origin)
    summary = dict(batches=info, distinct_attempts=attempts, captured=ledger.results())
    with (folder / "review.json").open("x") as output:
        print(pack(summary), file=output)
    for label, data in summary["captured"].items():
        entries = {key:(r["all"]["candidate"]["right"],r["all"]["candidate"]["wrong"])
                   for key,r in data["methods"].items()}
        print(label, data["original_states"], entries)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--inputs", type=Path)
    args = parser.parse_args()
    review(args.folder, args.inputs)
