"""Independently re-read an exact paid-action prefix, without writing to a live attempt."""
import argparse
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root/"python/src"), str(root), str(root/"scripts")]

from scripts.v14_public_prefix import ordered_event_paths, read_public_file
from scripts.v22_authority import AuthorityAudit
from scripts.v22_health import identity, require
from scripts.v22_health_catalog import coverage
from scripts.v22_health_review import Review
from scripts.v22_live_health import root_for
from scripts.v22_phase_contract import producer_availability, producer_contract, producer_projection, supervision
from scripts.v22_projection import ProjectionLedger
from scripts.v22_receipts import Receipts
from scripts.v22_settled_effects import checked_sections
from tests.bench.v21_common_online import audit


def boundary(public, through):
    """Pin the last paid receipt. A missing interior record must never shorten a successful audit."""
    require(type(through) is int and through > 0, "expected a positive action count")
    require((public/"events").is_dir(), "missing public event directory")
    paths = ordered_event_paths(public)
    paid = 0
    for i, path in enumerate(paths, 1):
        row = json.loads(read_public_file(public, path.relative_to(public))[0])
        ref, command, code = row["event_id"], row["command_ref"], row["action"]["id"]
        require(path.stem == ref and Path(command).name == command and type(code) is int and 0 <= code <= 7,
                "invalid prefix receipt")
        needed = {"checkpoint": public/"learning"/"cognitive-journal"/(ref+"-settled.json")}
        if code:
            needed.update(check=public/"checks"/(command+".json"),
                          reading=root_for(public)/f"step-{paid+1:06d}.json")
        missing = [k for k, file in needed.items() if not file.is_file()]
        if missing:
            require(i == len(paths), "missing interior prefix evidence "+ref+" "+",".join(missing))
            latest = root_for(public)/"latest.json"
            if latest.is_file():
                tail = json.loads(latest.read_bytes())
                require(tail["status"] == "observing", "missing evidence on a closed or failed attempt "+ref)
                require("reading" not in missing or tail["steps"] <= paid, "lost published reading "+ref)
            return None, dict(available=paid, event=ref, missing=missing)
        paid += int(code != 0)
        if paid == through:
            return (i, ref), None
    return None, dict(available=paid, event=None, missing=["receipt"])


def review_prefix(public, through, *, strict_regions=None, strict_projection=None, strict_availability=None):
    cut, waiting = boundary(public, through)
    report = dict(partial=True, formal=False, requested=through)
    if waiting:
        return dict(report, status="unavailable", waiting=waiting)
    limit, last = cut
    producer = supervision(public)
    original = producer_contract(producer)
    projected = producer_projection(producer)
    available = producer_availability(producer)
    require(strict_availability is None or strict_availability is available,
            "prefix availability does not match the build")
    require(strict_projection is None or strict_projection is projected, "prefix projection does not match the build")
    require(strict_regions is None or strict_regions is original, "prefix reader contract does not match the build")
    pinned = identity(producer["learning_build"])
    ledger = Receipts(ProjectionLedger(public, True), native=True, authority=AuthorityAudit(public),
                      strict_regions=original, strict_projection=projected, strict_availability=available)
    from scripts.v22_fibre_contract import public_protocol
    ledger.method_protocol = public_protocol(public,pin=producer,ledger=ledger)
    review = Review(public, 5)
    require(review.evidence.enabled, "missing native evidence contract")
    alerts = []

    def step(event, decision, check, prior, data):
        ledger(event, decision, check, prior, data)
        review.check(event, decision, check, prior, data, ledger)
        if decision is not None:
            observed = review.observer.last_check
            if observed["foundation_alerts"]:
                alerts.append(dict(step=ledger.step, event=event["event_id"], readings=observed["foundation_alerts"]))

    result = audit(public, partial=True, on_receipt=step, event_limit=limit)
    live = review.observer.reading()
    evidence = review.evidence
    require(result["version"] >= 56 and result["game"] == live["game"] == evidence.game
            and limit == result["through"] == len(evidence.events) == through+len(ledger.reset)
            and through == ledger.step == ledger.authority.ordinary == evidence.count == live["steps"]
            and last == evidence.events[-1]["event"] == live["last_receipt"]
            and ledger.prefix == evidence.prefix and ledger.authority.summary() == evidence.authority.summary(),
            "different prefix for independent readers")
    builds = {e["build"] for e in evidence.events}
    final = supervision(public)
    require(builds == {pinned} and pinned == identity(final["learning_build"]) and
            producer_contract(final, producer["implementation_commit"]) is original and
            producer_projection(final, producer["implementation_commit"]) is projected, "different or multiple builds within prefix")
    pending = evidence.verify_payments()
    report.update(game=live["game"], actions=through, resets=len(ledger.reset), last_prefix=evidence.prefix,
                  commitments=result["commitment_sha256"], checkpoint=evidence.last_checkpoint, build=builds.pop(),
                  status="prefix_checked", pending=pending, alerts=alerts,
                  evidence=dict(width=5, events=evidence.events, last_prefix=evidence.prefix))
    # Batch-only consumers need the library head, the full native traffic or independent arms.
    # Never read those as if they had been available at the requested checkpoint.
    readers = dict(goal_effects=review.goals, reading_effects=review.readings,
                   special_effects=review.specialists["special_effects"], self_effects=review.specialists["self_effects"])
    for name, reader in readers.items():
        report[name] = reader.finish(report)
    scores, _, _ = checked_sections(report, readers)
    live.update(status="prefix_checked", effects=scores,
                capabilities=coverage(live["rates"], live["requests"], reviewed=scores))
    report["health"] = live
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path, help="某一次实发的 public 目录")
    parser.add_argument("--through", type=int, required=True, help="截至第几次普通动作，不含 RESET")
    parser.add_argument("--detail", action="store_true", help="输出含逐项依据的完整 JSON")
    args = parser.parse_args()
    report = review_prefix(args.public, args.through)
    if not args.detail and "health" in report:
        snap = report["health"]
        report = {k: v for k, v in report.items() if k not in ("health", "evidence") and not k.endswith("_effects")}
        report.update({k: snap[k] for k in ("chain", "capabilities", "rates", "effects", "foundation")})
        report["observations"] = identity(snap)
    print(json.dumps(report, sort_keys=True, ensure_ascii=False, allow_nan=False))
    return 0 if report["status"] == "prefix_checked" else 2


if __name__ == "__main__":
    raise SystemExit(main())
