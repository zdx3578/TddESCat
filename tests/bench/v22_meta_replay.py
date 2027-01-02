"""Re-open only strict public captures. Freeze all policies before advancing the iterator."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import argparse
import json

from scripts.v22_failure_algebra import require
from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_native import native
from scripts.v22_meta_session import freeze
from tests.bench.v21_unseen_protocol import RESET, canonical
from tests.bench.v22_failure_teaching import records, games

SETTINGS = dict(learned={}, coupled={"coupled": True, "require_use": False},
                open_depth={"require_use": False}, without_recursion={"recursive": False}, without_search_learning={"learn": False},
                round_robin={"fixed": True}, explore={"seed": 220526},
                without_rebinding={"rebind": False}, without_lifting={"lift": False},
                explore_second={"seed": 220527}, explore_third={"seed": 220528},
                paired_without_lifting={"paired": True, "lift": False},
                paired_measured={"paired": True, "measured": True},
                attribution={"paired": True}, audit_only={"paired": True, "feedback": False})
DEFAULT_ARMS = tuple(name for name, opts in SETTINGS.items() if not opts.get("paired"))


def measure(ticket, receipt, recent):
    before, answer, actual = ticket.before, ticket.answer, receipt.image
    selected = None if ticket.selected is None else ticket.offers[ticket.selected]
    changed, correct = before != actual, answer == actual
    hits = [item for item in ticket.offers if item.endpoint == actual]
    level = 0 if selected is None else len(selected.program.rules)
    result = Counter(rows=1, changed=int(changed), correct=int(correct),
                     hold=int(not changed), lost=int(not changed and not correct),
                     added=int(changed and correct), attempted=int(selected is not None),
                     possible=int(bool(hits)), withheld_hit=int(bool(hits) and not correct),
                     method_selected=int(level > 1), method_right=int(level > 1 and correct),
                     recursive_only=int(bool(hits) and all(len(item.program.rules)>1 for item in hits)))
    if level > 1:
        result["selected/" + selected.program.producer] += 1
        result["right/" + selected.program.producer] += int(correct)
    if changed and correct:
        result["multiple"] += int(sum(a != b for a, b in zip(before, actual, strict=True)) > 1)
        if len(recent) == 3 and any(value not in row for value, row in zip(actual, zip(*recent), strict=True)):
            result["beyond_three"] += 1
    return result


def finish(bucket, kernel):
    span = max(bucket["source_span"], kernel.meter["source_span"])
    bucket.update(kernel.meter)
    if kernel.contributions:
        pending = len(kernel.contributions.pending)
        require(kernel.meter["trials_opened"] == pending + kernel.meter["trials_settled"] +
                kernel.meter["trials_isolated"], "unaccounted generation")
        bucket["trials_waiting"] += pending
    bucket["source_span"] = span


def run(catalog, root, gate, arms=DEFAULT_ARMS):
    totals, work = defaultdict(Counter), defaultdict(Counter)
    examples, seen = {}, set()
    traffic = Counter()
    stream_digest, payments = sha256(), sha256()
    for batch, game, name, stream in records(catalog, root, games(catalog)):
        active, recent = {}, []
        for issue in stream:
            command = tuple(issue.command)
            opened = command != RESET
            if opened:
                traffic["issued"] += 1
                traffic["command/" + str(command[0])] += 1
                key = recent[-1], command
                fresh = key not in seen
                seen.add(key)
                tickets = {arm: kernel.ask(command) for arm, kernel in active.items()}
                sealed = {arm: freeze(ticket) for arm, ticket in tickets.items()}
                stream_digest.update(canonical([batch, game, issue.step, sealed]))
            reply = next(stream)
            if opened:
                size = reply.width * reply.height
                windows = tuple(reply.pixels[i:i+size] for i in range(0, len(reply.pixels), size))
                outcomes = {arm: kernel.pay(tickets[arm], reply.image if reply.aligned else None,
                                           windows=windows if reply.aligned else ())
                            for arm, kernel in active.items()}
                payments.update(canonical(outcomes))
            if not reply.aligned:
                for arm, kernel in active.items():
                    finish(work[arm], kernel)
                active = {arm: Kernel((reply.height, reply.width), reply.image, gate.factor, **SETTINGS[arm])
                          for arm in arms}
                recent = [reply.image]
                continue
            traffic["aligned"] += 1
            if fresh:
                traffic["fresh"] += 1
                if len(recent) == 3:
                    traffic["three"] += 1
                for arm, ticket in tickets.items():
                    row = measure(ticket, reply, recent)
                    demand = outcomes[arm]["demand"]
                    if demand:
                        row["miss/" + demand["cause"]] += 1
                    for label in ("all", "game/" + game, "action/" + str(command[0]), "batch/" + batch):
                        totals[arm + "/" + label].update(row)
                    if arm == "learned":
                        for code in ("beyond_three", "method_right", "lost", "withheld_hit"):
                            if row[code] and code not in examples:
                                examples[code] = dict(batch=batch, file=name, step=issue.step,
                                                      prediction=sealed[arm], actual=outcomes[arm]["outcome"],
                                                      prior=[sha256(frame).hexdigest() for frame in recent])
                        continue
                    if arm == "paired_measured" and "attribution" in tickets:
                        standard = tickets["attribution"].answer
                        totals["measured_vs_attribution"].update(
                            different=int(standard != ticket.answer),
                            gained=int(standard != reply.image == ticket.answer),
                            lost=int(standard == reply.image != ticket.answer))
                    reference = tickets["learned"]
                    score = totals["paired/" + arm]
                    score["different"] += int(reference.answer != ticket.answer)
                    subgroup = totals["contrast/" + arm + "/" + game]
                    subgroup["gained"] += int(reference.answer == reply.image != ticket.answer)
                    subgroup["lost"] += int(reference.answer != reply.image == ticket.answer)
                    score["gained"] += int(reference.answer == reply.image != ticket.answer)
                    score["lost"] += int(reference.answer != reply.image == ticket.answer)
            recent = (recent + [reply.image])[-3:]
        for arm, kernel in active.items():
            finish(work[arm], kernel)
    for arm in arms:
        rows = totals[arm + "/all"]
        require(rows["rows"] == rows["correct"] + sum(value for key, value in rows.items()
                                                       if key.startswith("miss/")), "incomplete failure coverage")
        require(rows["rows"] == traffic["fresh"] and
                rows["correct"] == rows["hold"] + rows["added"] - rows["lost"], "inconsistent settlement")
    return dict(traffic=traffic, totals=totals, work=work, examples=examples, native=gate.report(),
                issues=stream_digest.hexdigest(), payments=payments.hexdigest(), arms=arms)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("--arms", choices=tuple(SETTINGS), nargs="+", default=DEFAULT_ARMS)
    args = parser.parse_args()
    require(args.arms[0] == "learned" and len(set(args.arms)) == len(args.arms), "unpaired comparison")
    with native(args.gap.resolve()) as gate:
        result = run(json.loads(args.index.read_bytes()), args.root, gate, args.arms)
        result["index"] = sha256(args.index.read_bytes()).hexdigest()
    print(json.dumps(result, sort_keys=True))
