"""Check role decisions across recorded commands. No online effect is credited."""
from collections import Counter
from pathlib import Path
import json
import sys

import numpy as np

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root/"python/src"), str(root/"scripts"), str(root)]

from scripts.v22_transfer_seal import archive_sources
from tests.bench.v22_transfer_audit import Evidence, continuous, digest, probe, require, transferred, verify_frozen


def questions(game, stream, table, out):
    h = Evidence()
    data = before = None
    for row in stream:
        cmd = tuple(row["action"])
        commands = []
        if cmd[0]:
            # The hypothetical tied route tests only legal simple commands
            # and the logged point when present. It carries no control credit.
            commands = [(i, -1, -1) for i in data["available_actions"] if 1 <= i <= 5]
            if cmd[0] == 6:
                commands.append(cmd)
            elif cmd[0] == 7:
                commands = [cmd]
            require(cmd in commands, "command missing from diagnostic route")
            route = dict(commands=commands, scores=[(0, 0)]*len(commands), changed=False, target=[])
            image = np.asarray(data["frame"][-1], np.uint8)

            def trials(c):
                return list(transferred(h, image, c, table, [], []))

            proposal = probe(h, dict(route=route, coverage=None), trials, cmd, "base")
            yield dict(before=before, cmd=cmd, proposal=proposal, trials=trials(cmd))
        out.write(json.dumps(dict(game=game, command=cmd, alternatives=commands))+"\n")
        current, event = row["response"], row["event"]
        valid = continuous(data, current, cmd)
        frame = current["frame"][-1]
        out.write(json.dumps(dict(event=event, frame=frame, continuous=valid), separators=(",", ":"))+"\n")
        if valid:
            h.observe(image, np.asarray(frame, np.uint8), before, event, cmd)
        else:
            h = Evidence()
        before, data = event, current


def prepare(sources, output):
    games, read = archive_sources()
    seal = json.loads((sources/"seal.json").read_bytes())
    verify_frozen(sources, seal, games, games, read=read)
    output.mkdir(exist_ok=False)
    expected = []
    with (output/"input.jsonl").open("x") as out:
        for game in games:
            packet = json.loads((sources/(game+"-sealed.json")).read_bytes())
            expected.extend(questions(game, read(game), packet["table"], out))
    (output/"expected.json").write_text(json.dumps(expected))
    return summary(expected)


def summary(expected):
    trials = [t for e in expected for t in e["trials"]]
    return dict(actions=len(expected), queries=len(trials), proposals=sum(e["proposal"] is not None for e in expected),
                statuses=Counter(t["game"]["status"] for t in trials), checksum=digest(expected))


def compare(output, native):
    expected = json.loads((output/"expected.json").read_bytes())
    received = json.loads(native.read_bytes())
    require(len(expected) == len(received), "wrong decision count")
    for i, (reference, actual) in enumerate(zip(expected, received)):
        require(reference == actual, f"different role decision {i}, predecessor {reference['before']}")
    return summary(received)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--sources", type=Path)
    group.add_argument("--native", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.sources, args.output) if args.sources else compare(args.output, args.native)))
