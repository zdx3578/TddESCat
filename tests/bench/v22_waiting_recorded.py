"""Check the monitor on earlier paid first arms without querying a new environment."""
from pathlib import Path
import argparse
from collections import Counter

from scripts.v22_forks import file_digest, read_arm, read
from scripts.v22_operational import require, digest
from tests.bench.v22_conditional_live import append
from tests.bench.v22_conditional_opening import next_menu
from tests.bench.v22_dispatch_probes import branch_key
from tests.bench.v22_dispatch_schedule import attest
from tests.bench.v22_generated_prefix import compact, raw_samples
from tests.bench.v22_handoff_arms import continuous
from tests.bench.v22_public_control_forks import sequence
from tests.bench.v22_waiting_check import opening, process, verify


def proof(folder, record, game, history, cmd):
    identity = branch_key(game, sequence(game, history), cmd)
    receipt = record["receipts"][identity]
    complete, reply = read_arm(game, history, cmd, folder/receipt["file"], receipt["stamp"])
    require(complete == receipt["proof"], "earlier wire changed")
    return complete, reply


def inspect(folder, target, expected, julia):
    record = attest(folder, expected)
    origin = read(folder/"commit.json")
    require(file_digest(folder/"commit.json") == record["stamp"] and not origin["formal_credit"], "crossed source")
    budget = origin["source"]["budget"]
    stats = Counter()
    if julia:
        target.mkdir()
    with process(target, julia) as native:
        for game, group in record["results"].items():
            history = []
            reset = [0, -1, -1]
            r, start = proof(folder, record, game, history, reset)
            event = append(game, history, reset, start, r)
            native(dict(event=event, initial=compact(start)), False)
            anchor = 0
            for row in group["visits"]:
                original = row["case"]
                menu = original["menu"]
                before = history[-1]["response"]
                samples = raw_samples(history[anchor:])
                print(game, original["step"], flush=True)
                held = native(dict(commands=menu["commands"], remaining=original["remaining"]))
                case = opening(game, history, samples, menu, held, budget)
                for k in ("before", "offer", "joins", "anchor", "reads", "rebind"):
                    require(case["original"][k] == original["original"][k], "different original route")
                require(case["first"] == original["labels"]["ballot"] and case["chosen"] == original["chosen"],
                        "changed original arbitration")
                stats["steps"] += 1
                if case["watch"]:
                    selected = case["first"]
                    stage, = [a for a in row["arms"] if a["grant"]["arm"] == selected]
                    wire, first = proof(folder, record, game, history, selected)
                    later = next_menu(menu, first["frame"][-1], first["available_actions"], budget) if continuous(
                        before, first) else None
                    event = digest([case["prefix"], selected, wire["sha256"], wire["receipt"]])
                    result = native(dict(response=compact(first), event=event, ticket=case["watch"]["ticket"],
                                         commands=later["commands"] if later else []))
                    verify(case, before, first, wire, result, samples, stage["grant"], later)
                    stats[case["watch"]["mode"]] += 1
                    stats["qualified"] += stage["grant"]["eligible"]
                neutral = menu["commands"][0]
                wire, paid = proof(folder, record, game, history, neutral)
                received = append(game, history, neutral, paid, wire)
                end = native(dict(response=compact(paid), event=received))
                if end["boundary"] != "continuous":
                    anchor = original["step"]
                require(end["before"] == received and end["anchor"] == history[anchor]["event"]
                        and row["boundary"] == end["boundary"], "different payment")
            native(dict(end=True), False)
    print(stats, file_digest(target/"native.jsonl"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--expected", required=True)
    parser.add_argument("--julia", type=Path)
    args = parser.parse_args()
    inspect(args.folder, args.target, args.expected, args.julia)
