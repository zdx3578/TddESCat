"""Re-evaluate the measured consumer with and without the latest observation.

The comparison uses the same final screen. Only the full observed branch
is passed to the native learner. A prefix with one fewer training sample
has no command authority and cannot be paid.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_forks import file_digest, read, read_arm  # noqa: E402
from scripts.v22_generated_outcomes import preparations  # noqa: E402
from scripts.v22_generated_reads import Prefix  # noqa: E402
from scripts.v22_generated_routes import (RouteReview, frozen_effects, inverse_image, probe_for,  # noqa: E402
                                          verify_subgoal)
from scripts.v22_operational import require  # noqa: E402
from tests.bench.v22_generated_prefix import compact, raw_samples  # noqa: E402
from tests.bench.v22_generated_utility import inputs  # noqa: E402
from tests.bench.v22_handoff_dispute import branches, inspect  # noqa: E402


def contrast(without, current, event):
    def index(rows):
        unique = {r["scope"]: r for r in rows}
        require(len(unique) == len(rows), "duplicate preparation")
        return unique

    previous, revised = index(without), index(current)
    require(all(event not in p["sources"] for p in without), "answer reached ablated view")
    retained = sorted(previous.keys() & revised.keys())
    for k in retained:
        require(all(previous[k][v] == revised[k][v] for v in ("program", "command", "holds")),
                "same use with another action, meaning or guard")
    return dict(removed=sorted(previous.keys() - revised.keys()), added=sorted(revised.keys() - previous.keys()),
                retained=retained, confirmed=sorted(k for k, p in revised.items() if event in p["sources"]))


def windows(source, decisions, target, base, native, folder):
    result = inspect(source, decisions, target, base, native, folder, "review")
    seed, _ = inputs(source, decisions)
    issued = read(folder/"commit.json")["requests"]
    paid = list(branches(seed, base, read(base/"summary.json")))
    for i, (data, item, outcome) in enumerate(zip(paid, issued, result["results"], strict=True)):
        line, initial, first, _, _ = data
        stage = [*initial, dict(response=first, action=tuple(line["first"]["command"]), event=line["event"])]
        command = item["probe"]["command"]
        receipt, response = read_arm(seed["game"], stage, command, folder/f"question-{i}.jsonl.gz", result["schedule"])
        require(outcome["result"] and not outcome["result"]["legacy_payment"] and receipt == outcome["evidence"]
                and command == outcome["command"], "unmeasured or altered question")
        history = [*stage, dict(action=tuple(command), response=response, event=outcome["event"])]
        old = item["goal"]["old"]
        request = dict(history=[dict(event=h["event"], observation=compact(h["response"])) for h in history],
                       members=old["members"], caller=command, prior=old["prior"], producer=line["first"]["command"])
        yield history, request


def views(history, request):
    last = history[-1]
    data = last["response"]
    frame = np.array(data["frame"][-1], dtype=np.uint8)
    menu = data["available_actions"]
    require(all(k in range(1, 6) for k in menu), "incomplete intervention domain")
    commands = [(k, -1, -1) for k in menu]
    decision = dict(generated_route=dict(answered=[]), candidates=[dict(action=dict(id=k)) for k in menu])
    samples = raw_samples(history)

    def read_roles(evidence):
        prefix = Prefix(evidence, frame, request["caller"])
        active = preparations(RouteReview(), decision, frame, menu, evidence, {}, prefix)
        matching = []
        for p in active:
            e = p["effect"]
            if (p["plan"]["caller"] != request["caller"] or e["members"] != request["members"]
                    or e["prior"] != request["prior"] or e["phase"]):
                continue
            matching.append(dict(command=p["command"], scope=p["scope"], sources=e["sources"], program=e["id"],
                                 value=e["value"], holds=p["plan"]["holds"], safety=p["safety"],
                                 upper=sum(int(frame[y, x] != e["value"]) for x, y in e["members"])))
        return sorted(matching, key=lambda p: p["scope"])

    without, current = [read_roles(evidence) for evidence in (samples[:-1], samples)]
    moves = contrast(without, current, last["event"])

    def verify(native):
        reported = native["current"]
        require(native["commands"] == list(map(list, commands)) and native["before"] == last["event"]
                and native["reads"] == sorted(r["event"] for r in history)
                and sorted(p["scope"] for p in reported) == [r["scope"] for r in current],
                "late source, lost or invented role")
        by_scope = {p["scope"]: p for p in current}
        for p in reported:
            probe_for(native["before"], dict(p, fresh=True))
            original = by_scope[p["scope"]]
            e, plan, c = p["effect"], p["plan"], p["command"]
            require(p["kind"] == "prepare" and p["opened"] is None and p["trial"] is None and c == original["command"]
                    and e["id"] == original["program"] and plan["holds"] == original["holds"]
                    and plan["caller"] == request["caller"] and e["sources"] == original["sources"],
                    "altered current preparation")
            prefix = Prefix(samples, frame, c)
            table = frozen_effects(samples, frame, c, prefix=prefix)
            verify_subgoal(plan, e, c, frame, samples, table)
            inverse_image(plan, e, frame, samples, commands, {tuple(c): table}, prefix)

    delta = np.argwhere(frame != np.array(history[-3]["response"]["frame"][-1], dtype=np.uint8))
    report = dict(event=last["event"], caller=request["caller"], producer=request["producer"], without=without,
                  current=current, moves=moves, outside=[[int(x), int(y)] for y, x in delta
                                                      if [int(x), int(y)] not in request["members"]])
    return verify, report


def reject_changes(verify, row):
    variants = [dict(row, before="unobserved"), dict(row, reads=row["reads"][:-1]), dict(row, commands=[])]
    if row["current"]:
        variants.append(dict(row, current=[]))
        for key, value in (("command", [7, -1, -1]), ("scope", "fiction")):
            subset = deepcopy(row)
            subset["current"][0][key] = value
            variants.append(subset)
        for key in ("sources", "guard_witnesses"):
            subset = deepcopy(row)
            subset["current"][0]["effect"][key] = ["unauthorized"]
            variants.append(subset)
    for other in variants:
        try:
            verify(other)
        except ValueError:
            continue
        raise ValueError("accepted forged receipt or revised role")
    return len(variants)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("input", "review", "attack"))
    for key in ("source", "decisions", "target", "base", "native", "folder"):
        parser.add_argument(key, type=Path)
    parser.add_argument("proof", type=Path, nargs="?")
    args = parser.parse_args()
    require((args.mode == "input") == (args.proof is None), "wrong proof arguments")
    cases = windows(args.source, args.decisions, args.target, args.base, args.native, args.folder)
    if args.mode == "input":
        for _, request in cases:
            print(json.dumps(request, separators=(",", ":")))
    else:
        reports = []
        denied = 0
        with args.proof.open() as stream:
            for history, request in cases:
                verify, report = views(history, request)
                line = stream.readline()
                require(line, "missing native refinement")
                row = json.loads(line)
                verify(row)
                if args.mode == "attack":
                    denied += reject_changes(verify, row)
                reports.append(report)
            require(not stream.read(1), "unknown extra refinement")
        print(json.dumps(dict(native=file_digest(args.proof), denied=denied, reports=reports), sort_keys=True))
