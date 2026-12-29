"""Feed the native reader only the *prefix* before each signed phase request.

The pre-registered Python observer remains the independent comparator. No
future frame is sent to Julia until that request has produced its full answer.
"""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_forks import file_digest, read  # noqa: E402
from scripts.v22_operational import digest, require  # noqa: E402
from tests.bench.v22_phase_projection import RULE, verify, settle  # noqa: E402
from tests.bench.v22_reversible_opportunities import authenticate  # noqa: E402
from scripts.v22_receipts import observation  # noqa: E402

OBSERVER = "a46ace4242d429550b17d2dcff81270874b9abe601be4384a6f9f98f60a2ca31"


def stream(history, reports):
    """Reuse only a contiguous active suffix of the real trajectory."""
    anchored = []
    for report in reports:
        if "plan" not in report:
            anchored = []
            continue
        plan, n = report["plan"], report["step"]
        verify(plan)
        refs = plan["reads"] or [history[n-1]["event"]]
        prefix = history[n-len(refs):n]
        require(0 < n < len(history) and prefix and [r["event"] for r in prefix] == refs
                and list(history[n]["action"]) == plan["command"], "different trial prefix")
        if not anchored or refs[:len(anchored)] != anchored:
            grid = np.asarray(prefix[0]["response"]["frame"][-1], dtype=np.uint8)
            anchored = refs[:1]
            yield dict(op="begin", before=refs[0], extent=list(grid.shape), frame=grid.tobytes().hex()), None
        for i in range(len(anchored), len(prefix)):
            paid = prefix[i]
            frames = [np.asarray(f, dtype=np.uint8).tobytes().hex() for f in paid["response"]["frame"]]
            yield dict(op="observe", before=refs[i-1], event=refs[i], command=list(paid["action"]), frames=frames), None
        anchored = refs
        yield dict(op="prepare", before=refs[-1], command=plan["command"]), plan


def confirm(ticket, before, native):
    verify(ticket)
    expected = dict(before=before, reads=ticket["reads"] or [before], rule=RULE,
                    command=ticket["command"], rows=ticket["rows"])
    require(digest(expected) == digest(native), "different native program, witness, withdrawal or reading")
    return len(ticket["rows"])


def records(source, report):
    """Tie the frozen report back to each complete command, source and payment."""
    require(file_digest(Path(__file__).with_name("v22_phase_projection.py")) == OBSERVER, "changed observer")
    require(report["rule"] == RULE and file_digest(source) == report["source"], "unsealed source")
    seen = set()
    current = previous = None
    history, expected = [], []
    with gzip.open(source) as rows:
        for raw in rows:
            body = json.loads(raw)
            game, n = body["game"], body["step"]
            cmd, actual, decision = authenticate(body, previous)
            if n == 0:
                if current:
                    require(len(expected)+1 == len(history), "truncated trajectory")
                    yield history, expected
                require(game not in seen, "duplicate game")
                current, history, expected = game, [], report["games"][game]["rows"]
                seen.add(game)
            else:
                require(current == game and len(history) == n, "crossed public histories")
                issued = decision.get("generated_reads")
                row = expected[n-1]
                require(row["step"] == n and bool(issued) == ("plan" in row), "unbound request")
                if issued:
                    plan = row["plan"]
                    require((plan["reads"] or [body["event"]["before_ref"]]) == issued["reads"]
                            and row["event"] == body["event"]["event_id"]
                            and plan["command"] == issued["command"] == list(cmd), "different event or command")
                    keys = ("id", "phase", "members", "sources")
                    old = [dict({k: p[k] for k in keys}, prior=p["hold"][0], value=p["old"][0])
                           for p in plan["rows"]]
                    require(old == issued["phases"], "missing original phase")
                    aligned = body["check"]["generated_reads"]["status"] == "settled"
                    paid = settle(plan, actual["frame"], continuous=aligned)
                    require(all(paid[k] == row[k] for k in paid), "changed phase receipt")
            previous = body["event"]
            history.append(dict(event=previous["event_id"], action=cmd, response=observation(actual)))
    require(seen and seen == set(report["games"]) and len(expected)+1 == len(history), "missing game or decision")
    yield history, expected


def compare(source, claims, folder, julia=None):
    report = read(claims)
    stats, identities = Counter(), []
    proc = None
    if julia:
        folder.mkdir()
        stderr = (folder/"native.log").open("xb")
        args = [str(julia), "--startup-file=no", "--project="+str(ROOT/"julia/TddESCat"),
                "-O0", "--compiled-modules=existing", str(Path(__file__).with_name("v22_phase_projection.jl"))]
        proc = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr)
    try:
        with gzip.open(folder/"stream.jsonl.gz", "xb" if proc else "rb", compresslevel=2) as log:
            for history, complete in records(source, report):
                for message, ticket in stream(history, complete):
                    stats[message["op"]] += 1
                    line = json.dumps(message, separators=(",", ":")).encode()+b"\n"
                    if proc:
                        log.write(line)
                        proc.stdin.write(line)
                        proc.stdin.flush()
                    else:
                        require(log.readline() == line, "changed input order")
                    if ticket:
                        if proc:
                            line = proc.stdout.readline()
                            log.write(line)
                            log.flush()
                        else:
                            line = log.readline()
                        require(line, "missing signed answer")
                        answer = json.loads(line)
                        stats["programs"] += confirm(ticket, message["before"], answer)
                        identities.append(digest(answer))
            if not proc:
                require(not log.read(1), "unpaired trial")
    finally:
        if proc:
            proc.stdin.close()
            result = proc.wait()
            stderr.close()
            require(result == 0 and not proc.stdout.read(1), "native reproduction failed")
    return dict(source=file_digest(source), report=file_digest(claims), transcript=file_digest(folder/"stream.jsonl.gz"),
                reader=file_digest(Path(__file__).with_name("v22_phase_projection.jl")),
                issues=digest(identities), counts=stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("source", "claims", "folder"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--julia", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.source, args.claims, args.folder, args.julia), sort_keys=True))
