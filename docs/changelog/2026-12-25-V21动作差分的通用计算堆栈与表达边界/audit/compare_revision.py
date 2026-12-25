"""Compare both checked source revisions on the same public captures."""
import json
import sys
from collections import Counter
from pathlib import Path

def check(value, reason):
    if not value:
        raise ValueError(reason)

def read(path):
    return json.loads(path.read_bytes())

def main(original, updated):
    relative = Path("docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence")
    earlier = original / relative / "gated-generated"
    recent = updated / relative / "blocks-generated"
    audit = read(Path(__file__).with_name("observability.json"))
    result = dict(before=audit["implementation"], after="1bf02f8e484951c67748c7b063f4ff8cdaefccfe", groups={})
    for name, public in audit["counts"].items():
        old_manifest = read(earlier/name/"manifest.json")
        manifest = read(recent/name/"manifest.json")
        check(old_manifest["captures"] == manifest["captures"], "input change")
        check(manifest["code"]["v21_cap_stream.py"] == audit["protocol_sha256"], "validator change")
        prior = read(earlier/name/"review.json")
        review = read(recent/name/"review.json")
        check(review["coverage"] == prior["coverage"], "different coverage")
        for arm, method in prior["methods"].items():
            if arm!="generated":
                check(method == review["methods"][arm], (name,arm))
        counts = review["methods"]["generated"]
        pairs = review["pairs"]
        check((counts["nonempty"],counts["continuous"],counts["changed"]) ==
              (public["nonempty"],public["continuous"],public["changed_cells"]), "input mismatch")
        category = dict(other_whole=pairs["any_whole"]-counts["exact"],
                    per_site=pairs["all_true_edits_available"]-pairs["any_whole"],
                    need_new=pairs["at_least_one_missing"])
        check(min(category.values())>=0 and sum(category.values()) == counts["nonempty"]-counts["exact"], "partition")
        available = counts["changed"]-pairs["unavailable_true_edits"]
        thresholds = {}
        for percent in (90,95,99):
            min_hit=(counts["changed"]*percent+99)//100
            min_exact=(counts["nonempty"]*percent+99)//100
            thresholds[percent]=dict(need_hits=max(0,min_hit-counts["hits"]),
                     need_exact=max(0,min_exact-counts["exact"]),
                     missing_after_oracle_hits=max(0,min_hit-available),
                     missing_after_oracle_exact=max(0,min_exact-pairs["all_true_edits_available"]),
                     precision_ok=counts["written"]>0 and counts["hits"]*100>=percent*counts["written"])
        result["groups"][name]=dict(counts=counts,errors=category,missing_sites=pairs["unavailable_true_edits"],
            gain=counts["exact"]-prior["methods"]["generated"]["exact"],thresholds=thresholds)
    rows=[json.loads(row) for row in (recent/"receipts.jsonl").read_bytes().splitlines()]
    check(len(rows)==26 and len({row["game"] for row in rows[:-1]})==25,"third cohort receipts")
    totals=Counter()
    for row in rows[:-1]:
        totals.update(row["totals"])
    check(dict(totals)==rows[-1]["totals"], "receipt sums")
    third=result["groups"]["third"]["counts"]
    for field in ("hits","missed","wrong","continuous","changed","nonempty"):
        check(totals[field]==third[field],field)
    check(totals["exact_nonempty"]==third["exact"] and totals["predicted"]==third["written"],"formal totals")
    result["third_formal_phase_counts"]=dict(claims=totals["phase_claims"],hits=totals["phase_hits"],
                                observed=audit["counts"]["third"]["adjacent_edits"])
    print(json.dumps(result,indent=2))
if __name__=="__main__":
    main(*map(Path,sys.argv[1:]))
