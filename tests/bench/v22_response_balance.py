"""Read the sealed member-response comparison, including every unanswered site."""
import argparse
from collections import Counter
from pathlib import Path

from scripts.v21_capture_identity import ROOT
from scripts.v21_collect import save
from scripts.v22_answer_balance import Balance
from scripts.v22_operational import require
from tests.bench import v22_inverse_reads as inv
from tests.bench import v22_response_trials as trial
from tests.bench import v22_transport_lessons as lessons


def evaluate(root, seal, *, write_role=None):
    paid, _, schedule, captures = lessons.order(root, seal)
    require(tuple(schedule["methods"]) == tuple(trial.METHODS), "different forecast columns")
    balance, coverage = Balance(), Counter()
    first = {}
    for i, (e, proof) in enumerate(zip(schedule["entries"], paid["reports"], strict=True)):
        pair = lessons.bound_reply(root, captures, i, e, proof)
        coverage[proof["proof"]["status"]] += 1
        if not pair:
            continue
        before, after = (inv.Picture(x["frame"][-1]) for x in pair)
        require(before.seal == e["frame"] and before.shape == after.shape, "wrong exposure")
        for j, role in enumerate(e["roles"]):
            positions = role["predictions"]
            require([row[0] for row in positions] == lessons.cells(before, role["prior"]), "lost support")
            if write_role is not None:
                write_role(i, j, e, proof, role, after.pixels)
            for n, *values in positions:
                require(all(type(v) is int and -1 <= v <= 255 for v in values), "invalid answer")
                forecasts = dict(zip(trial.METHODS, values, strict=True))
                a, b = forecasts["relative"], forecasts["composed"]
                actual = after.pixels[n-1]
                balance.record(e["game"], None if a == -1 else a, None if b == -1 else b, actual)
                if a != b and a == actual:
                    first.setdefault("withdrawn_correct" if b == -1 else "wrong_edit",
                                     dict(order=i, game=e["game"], role=j, site=n, old=a, new=b,
                                          actual=actual, receipt=proof["proof"]["receipt"]))
    result = balance.summarize()
    previous = paid["totals"]
    for name, key in (("relative", "original"), ("composed", "candidate")):
        require(all(previous.get(name+"_"+k, 0) == v for k, v in result["all"][key].items()),
                "different position denominator")
    require(lessons.order(root, seal)[0] == paid, "changed after reading")
    return dict(result, seal=seal, orders=coverage, first=first, unit="order_role_site",
                authority=False, control=False, formal_acceptance=False)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("seal")
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    out = args.out.resolve()
    require(not out.exists() and not out.is_relative_to(ROOT) and not out.is_relative_to(args.root.resolve()),
            "new external balance required")
    result = evaluate(args.root, args.seal)
    save(out, result)
    print(result["all"], result["largest"], result["without_largest"]["net_correct"])


if __name__ == "__main__":
    main()
