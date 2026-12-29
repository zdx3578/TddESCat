"""Pre-action upper bound on terminal service, independent of any later probe.

A candidate may create an observation even if its terminal benefit is
impossible. This certificate has no authority to turn an observation into
a task goal or to overrule a control consumer.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_forks import file_digest  # noqa: E402
from scripts.v22_operational import digest, require  # noqa: E402
from tests.bench.v22_generated_utility import emission, inputs  # noqa: E402
from tests.bench.v22_handoff_arms import continuous  # noqa: E402
from tests.bench.v22_handoff_use import replay  # noqa: E402


def potential(history, item, reads, supports):
    """Only this frozen input can restrict the original terminal gain."""
    now = history[-1]["response"]["frame"][-1]
    present = {row["event"] for row in history}
    supports = set(supports)
    require(len(present) == len(history) and supports <= set(reads) <= present,
            "obsolete or unavailable prior source")

    def clauses(name):
        cells = item[name]
        data = {(x, y): c for x, y, c in cells}
        require(len(data) == len(cells) and all(0 <= y < len(now) and 0 <= x < len(now[y]) for x, y in data),
                "duplicate or missing port")
        return data

    wanted, holds, goal = map(clauses, ("goals", "holds", "output"))
    require(wanted and goal and not wanted.keys() & holds.keys()
            and wanted.keys() <= goal.keys() <= (wanted.keys() | holds.keys())
            and all(now[y][x] == v for (x, y), v in holds.items())
            and all(now[y][x] != v for (x, y), v in wanted.items()), "changed binding")
    inputs = wanted | holds
    unmet = [[x, y, v] for (x, y), v in goal.items() if now[y][x] != v]

    def met(frame, values):
        return all(frame[y][x] == v for (x, y), v in values.items())

    # A prior unpriced occurrence is a witness to an observed cycle only.
    # No supporter or service is manufactured retrospectively.
    earlier = []
    for i in range(2, len(history)):
        a, b, c = history[i-2:i+1]
        if (list(b["action"]) != item["command"] or list(c["action"]) != item["consumer"]
                or a["event"] not in reads or not {b["event"], c["event"]} <= supports):
            continue
        start, first, last = [r["response"] for r in (a, b, c)]
        if (continuous(start, first) and continuous(first, last)
                and met(start["frame"][-1], goal) and met(start["frame"][-1], holds)
                and all(met(f, holds) for f in first["frame"])
                and met(first["frame"][-1], inputs) and met(last["frame"][-1], goal)):
            earlier.append([a["event"], b["event"], c["event"]])
    return dict(scope=item["scope"], binding=digest([item["command"], item["consumer"], item["output"], item["holds"]]),
                lower=len(unmet)-len(goal), upper=len(unmet), unmet=unmet, earlier=earlier, room=bool(unmet),
                control=False)


def measure(seed, target):
    history = seed["history"]
    cases = []
    with target.open() as stream:
        for i in range(1, len(history)):
            preview = json.loads(next(stream))
            require(preview["before"] == history[i-1]["event"], "different prefix")
            branch = preview["branch"]
            if branch and branch["with"]["generated_route"]["reconsidered"]:
                before = history[:i]

                def proof(side):
                    issue = branch[side]["generated_route"]
                    offer = issue["offer"]
                    e, plan = offer["effect"], offer["plan"]
                    item = dict(emission(offer), consumer=plan["caller"],
                                output=[[*p, e["value"]] for p in e["members"]])
                    return potential(before, item, set(issue["reads"]), plan["sources"])

                previous, revised = proof("without"), proof("with")
                moved = previous["scope"] != revised["scope"]
                cases.append(dict(step=i, before=preview["before"], original=previous,
                                  candidate=revised, proposed=moved, increased=moved and revised["upper"] > 0))
            next(stream)  # The payment never enters this proposal.
        require(not stream.read(1), "extra outcomes")
    return cases


def inspect(source, decisions, target):
    seed, archive = inputs(source, decisions)
    proofs = measure(seed, target)
    # Verify claims separately with all original payments after freezing
    # every bound and its historical identities.
    original = replay(seed, archive, target)
    for p, item in zip(proofs, original["opportunities"], strict=True):
        require(p["step"] == item["step"] and p["proposed"] == item["changed"]
                and p["original"]["scope"] == item["previous"]["scope"]
                and p["candidate"]["scope"] == item["revised"]["scope"]
                and p["original"]["upper"] == 0, "different old offer or benefit")
    return dict(source=file_digest(source), decisions=file_digest(decisions), native=file_digest(target),
                total=len(proofs), proposed=sum(r["proposed"] for r in proofs),
                room=sum(r["increased"] for r in proofs), proofs=proofs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("source", "decisions", "target"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    print(json.dumps(inspect(args.source, args.decisions, args.target), sort_keys=True))
