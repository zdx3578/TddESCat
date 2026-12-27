"""Reconstruct the inferred restriction and all three cost receipts."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.v22_operational import digest, require
from tests.bench.v22_pair_audit import (
    PACKAGE, PARENT, PHASES, ROOT, check_work, expected, panels, question_text,
)

# The full parent has its own independent replay in v22_publish_gain.
GAIN = "e42baea2e84217aa6483d29c124d93f05164ce114c6aadf463ea0341012e63d0"
QUESTIONS = "745a5a1569f59ebb2250e77576f10c663d201e0f2338ba3fa7122336b28292de"


def derive(parent):
    require(sha256(parent).hexdigest() == GAIN, "different gain parent")
    code = list(map(int, parent.splitlines()[-1].split()))
    # Original histogram expansion in (group, read, answer) coordinates.
    masks, coefficients = [], []
    for subset in range(4):
        masks.append(1 | (subset << 1))
        coefficients.append((-1)**subset.bit_count())
    truth = [sum(c for c, m in zip(coefficients, masks) if x & m == m) for x in range(8)]
    require(all(v == int(x == 1) for x, v in enumerate(truth)), "wrong pair support")
    image = sorted(set(truth))
    return code + [len(coefficients), *coefficients, *masks, *truth, *[image.index(v)+1 for v in truth]]


def verify(groups, record, mode="trial"):
    phases = PHASES[:3]
    require(mode in ("trial", "installed", "withdrawn") and record["mode"] == mode
            and record["parent"] == PARENT and record["questions"] == QUESTIONS
            and set(record["phases"]) == set(phases), "unbound gain stages")
    return cost_receipts(groups[:3], record, phases, 10, check_work, 4, [PARENT, QUESTIONS])


def cost_receipts(groups, record, phases, rounds, evaluate, width, identity):
    """Check every original consumer against a literal answer and work model."""
    mode = record["mode"]
    require(set(record["phases"]) == set(phases), "incomplete cost phases")
    receipts = []
    seen, inputs = set(), set()
    for phase, batch in zip(phases, groups, strict=True):
        data = record["phases"][phase]
        require(batch and len(batch) == len(data["cases"]), "omitted consumer")
        games = {row[0] for row in batch}
        require(not seen.intersection(games), "overlapping tasks")
        seen.update(games)
        questions = {digest(row[3]) for row in batch}
        require(not inputs.intersection(questions), "relabelled copy of an earlier question")
        inputs.update(questions)
        counts = Counter()
        for (game, step, n, body, reply), case in zip(batch, data["cases"], strict=True):
            require(case[:4] == [game, step, digest(body), digest(reply)] and len(case) == 5
                    and reply == expected(n, body)[0], "unverified answer")
            require(len(case[4]) == width and all(type(x) is int for x in case[4]), "invalid work record")
            counts.update(evaluate(n, body, reply[:3]+case[4]+reply[3:], mode))
            counts["mutations"] += 2 + (n if n > 1 else 0)
        require(dict(counts) == data["work"], "unverified visits or withdrawals")
        samples = data["samples"]
        require(len(samples) == 2 and all(len(t) == rounds and all(type(x) is int and x > 0 for x in t)
                                         for t in samples), "missing full service comparison")
        times = list(map(median, samples))
        require(times == data["median_ns"], "different service times")
        if mode in ("withdrawn", "ancestor"):
            require(not counts["uses"] and counts["parent"] == counts["actual"], "revoked work")
        else:
            require(counts["uses"] > 0 and counts["parent"] > counts["actual"]
                    and int(times[0]) > int(times[1]), "insufficient savings in "+phase)
        receipts.append([len(batch), counts["parent"], counts["actual"], *map(int, times),
                         counts["uses"], int(digest([phase, mode, *identity, data]), 16)])
    return receipts


def proof(folder, parent=None):
    questions = folder/"production.tsv.gz"
    require(digest(question_text(questions)) == QUESTIONS, "different captured requests")
    if parent is None:
        parent = (ROOT/PACKAGE/"gap/gain.proof").read_bytes()
    rows = [derive(parent), *verify(panels(questions), json.loads((folder/"trial.json").read_bytes()))]
    return "".join(" ".join(map(str, r))+"\n" for r in rows).encode("ascii")


if __name__ == "__main__":
    sys.stdout.buffer.write(proof(Path(sys.argv[1])))
