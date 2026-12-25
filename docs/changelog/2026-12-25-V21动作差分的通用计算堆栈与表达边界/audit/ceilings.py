"""Reconcile the endpoint ceilings and the formal adjacent-phase counter.

Use the matching observability.json output and the pinned implementation tree.
"""
import json
import sys
from collections import Counter
from pathlib import Path

def check(value, message):
    if not value:
        raise ValueError(message)

def main(root):
    checks=json.loads(Path(__file__).with_name("observability.json").read_bytes())
    base=root/"docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/gated-generated"
    report={}
    for name,measure in checks["counts"].items():
        review=json.loads((base/name/"review.json").read_bytes())
        counts=review["methods"]["generated"]
        pairs=review["pairs"]
        check((measure["nonempty"],measure["changed_cells"])==(counts["nonempty"],counts["changed"]),name)
        select=pairs["any_whole"]-counts["exact"]
        combine=pairs["all_true_edits_available"]-pairs["any_whole"]
        generate=pairs["at_least_one_missing"]
        check(min(select,combine,generate)>=0 and select+combine+generate==counts["nonempty"]-counts["exact"],"partition")
        check(pairs["both"]+pairs["fixed"]==counts["exact"],"paired receipts")
        available=counts["changed"]-pairs["unavailable_true_edits"]
        check(counts["hits"]<=available<=counts["changed"],"availability")
        targets={}
        for percent in (90,95,99):
            whole=(percent*counts["nonempty"]+99)//100
            hits=(percent*counts["changed"]+99)//100
            targets[percent]=dict(need_net_whole=max(0,whole-counts["exact"]),
                need_net_hits=max(0,hits-counts["hits"]),
                need_unavailable_whole=max(0,whole-pairs["all_true_edits_available"]),
                need_unavailable_hits=max(0,hits-available),
                precision_pass=counts["written"]>0 and counts["hits"]*100>=percent*counts["written"])
        report[name]=dict(select=select,recombine=combine,generate=generate,available_hits=available,targets=targets)
    rows=[json.loads(line) for line in (base/"receipts.jsonl").read_text().splitlines()]
    check(len(rows)==26 and len({row["game"] for row in rows[:-1]})==25,"receipt list")
    sums=Counter()
    for row in rows[:-1]:
        sums.update(row["totals"])
    check(dict(sums)==rows[-1]["totals"],"totals")
    third=json.loads((base/"third/review.json").read_bytes())["methods"]["generated"]
    for field in ("hits","nonempty","continuous","changed","wrong","missed"):
        check(sums[field]==third[field],field)
    check(sums["exact_nonempty"]==third["exact"],"nonempty score")
    observed=checks["counts"]["third"]["adjacent_edits"]
    report["third_adjacent_view"]=dict(observed=observed,claims=sums["phase_claims"],hits=sums["phase_hits"],
         hits_over_claims=sums["phase_hits"]/sums["phase_claims"],hits_over_observed=sums["phase_hits"]/observed)
    print(json.dumps(report,indent=2))

if __name__=="__main__":
    main(Path(sys.argv[1]))
