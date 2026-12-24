"""Trace new cell commitments to their pre-action proof and actual receipt.

Different cuts of one receipt are not independent evidence. Keep both
physical call totals and exact input/output equivalences across runs.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.check_v13_process import public_response
from scripts.v21_effect_invention import digest
from scripts.v21_effect_tasks import require
from tests.bench.v21_effect_invention import review
from tests.bench.v21_transport_comparison import calls


def commitments(row, order, prior, latest, focus):
    judgment = row["judgment"]["judgment"]
    if not judgment:
        return {}
    decision = row["decision"]
    program, = [c["response"] for c in decision["menu"]["calls"] if c["command"] == decision["command"]]
    require(program["scope"]["before"] == prior["event_id"] and judgment["event"] == latest["event_id"],
            "Commitment outside its event")
    parts = {r["definition"]: r for r in program["trace"]["parts"]}
    results = {}
    for grade, relation in zip(judgment["verdicts"], program["relations"], strict=True):
        if grade["score"] is None:
            continue
        phase = grade["phase"]["index"]
        phase = len(judgment["observed"])-1 if phase is None else phase
        runs = {tuple(p["first"]): p["proof"] for p in relation["proofs"]}
        support = None
        for x, y, old, value in relation["writes"]:
            support = runs.pop((x, y), support)
            require(support, "Write has no supporting part")
            definitions = set()
            for label in support:
                key, slot = label.split("/")
                p = parts[key]
                require(p["phase"] == relation["phase"] and p["old"] == old and p["value"] == value
                        and [x, y, int(slot)] in p["cells"], "Disconnected write proof")
                definitions.add(key)
            active = definitions & focus
            if not active:
                stage = "other"
            elif active != definitions:
                stage = "joint"
            elif any(parts[k]["admission"] is not None for k in active):
                stage = "admitted"
            else:
                stage = "pending"
            k = (order, phase, x, y)
            require(k not in results, "Two claims on the same physical cell")
            results[k] = (stage, sorted(active))
        require(not runs, "Unused run of proofs")
    return results


def attribute(public, before, after, focus, equivalences):
    for image in (before, after):
        review(public, image)
    previous_commands, left = calls(before)
    commands, right = calls(after)
    require(previous_commands == commands, "Mismatched historical decisions")
    def index_keys(table):
        grouped = defaultdict(set)
        for k in table:
            grouped[k[0]].add(k)
        return grouped

    game = after["game"]
    earlier, later = map(index_keys, (left, right))
    found = set()
    stages, changes = Counter(), Counter()
    first = {}
    uses = set()
    prior = frame = None
    order = 0
    prefix = game
    for path in sorted((public / "events").glob("*.json"), key=lambda p: int(p.stem.split("-c")[-1])):
        e = json.loads(path.read_bytes())
        response = public_response(public, e)
        frames = response["frame"]
        prefix = digest([prefix, e["action"], frames])
        if e["action"]["id"]:
            order += 1
            row = after["rows"][order-1]
            scored = commitments(row, order, prior, e, found)
            current = later[order]
            input_id = digest([game, frame, commands[order-1]])
            episode = digest([input_id, frames])
            require(set(scored) == current, "Unaccounted graded cell")
            for k in sorted(current | earlier[order]):
                a, b = left.get(k), right.get(k)
                if a == b:
                    continue
                label = (a[0] if a else "unknown") + "_to_" + (b[0] if b else "unknown")
                changes[label] += 1
                if not b:
                    stages["withdrawn"] += 1
                    continue
                (_, i, x, y), (code, old, v) = k, b
                observation = frames[i][y][x]
                require(old == frame[y][x] and code == ("correct" if observation == v else
                        "extra" if observation == old else "wrong"), "Claim differs from physical receipt")
                stage, definitions = scored[k]
                stages[stage+"_"+label] += 1
                first.setdefault(stage, dict(at=k, command=commands[order-1], event=e["event_id"],
                                             definitions=definitions, old=old, forecast=v, received=observation))
                if definitions:
                    uses.add(order)
                    local = (i, x, y, label)
                    for name, root in (("prefix", prefix), ("receipt", episode), ("input", input_id)):
                        equivalences[name][(root, *local)].add(stage)
            found.update(r["definition"] for r in row["judgment"]["generation"]["accepted"]
                         if r["lowering"] == focus)
        prior, frame = e, frames[-1]
    require(order == len(commands), "Missing action")
    return dict(game=game, changes=changes, stages=stages, first=first, actions_with_changed_support=sorted(uses))


def measure(base, paths, focus):
    equiv = defaultdict(lambda: defaultdict(set))
    reports = []
    for j, p in enumerate(paths, 1):
        def get(name):
            return json.loads((base / f"{j}-repeat-{name}.json").read_bytes())["payload"]

        reports.append(attribute(p, get("baseline"), get("transport"), focus, equiv))
    distinct = {}
    for name, indexed in equiv.items():
        stages = Counter("+".join(sorted(group)) for group in indexed.values())
        distinct[name] = dict(cells=len(indexed), observations=len({r[0] for r in indexed}), stages=stages)
    return dict(reports=reports, distinct=distinct)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    parser.add_argument("public", type=Path, nargs="+")
    parser.add_argument("--focus", default="component_flow_1")
    options = parser.parse_args()
    print(json.dumps(measure(options.base, options.public, options.focus), sort_keys=True))
