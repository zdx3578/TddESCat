"""Read paid historical prefixes and frozen regression cases. No public-run writer or SDK."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from scripts.v14_public_prefix import (checked_payment_seal, ordered_event_paths, public_blob, read_public_check,
                                       read_public_file)
from scripts.v21_common_actions import binding
from scripts.v21_information_routes import check_routes
from scripts.v22_growth_effects import Effects, batch
from scripts.v22_growth_routes import route_replay
from scripts.v22_growth_terms import job_report
from scripts.v22_health import require
from tests.bench.v14_program_process import Fairness


def history(public, archive):
    review = Effects(public, 5)
    summary = json.loads((archive/"summary.json").read_bytes())
    steps = json.loads((archive/"steps.json").read_bytes())
    require(not summary["partial"] and len(steps) == summary["actions"], "truncated archive")
    previous, ledger = None, SimpleNamespace(rows=[])
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        data = json.loads(public_blob(public, event["response_blob"]))
        decision = check = None
        if event["action"]["id"]:
            name = event["command_ref"]+".json"
            raw = read_public_file(public, "decisions/"+name)[0]
            decision = json.loads(raw)
            payment = read_public_file(public, "checks/"+name)[0]
            checked_payment_seal(public, review.session, decision, event, sha256(raw).hexdigest(),
                                 sha256(payment).hexdigest())
            check = read_public_check(public, name, raw=payment)
            ledger.rows.append(steps[len(ledger.rows)])
        review.check(event, decision, check, previous, data, ledger)
        previous = data
    result = review.finish(summary)
    require(result == json.loads(json.dumps(result)), "growth round trip")
    return dict(game=summary["game"], receipts=summary, health=dict(growth_effects=result))


def fixed(directory):
    training = directory/"stitch-restart"
    jobs = {}
    for src, dst in (("positive", "positive-output"), ("reuse", "reuse-output"),
                     ("nested-origin", "nested-origin-output"), ("after-round", "after-round-output"),
                     ("during-write", "during-write-output"), ("positive", "restored-frontier")):
        jobs[dst] = job_report(training, src+"-input", dst)
    require(jobs["positive-output"]["calls"] == jobs["restored-frontier"]["calls"]
            and not jobs["after-round-output"]["complete"] and not jobs["during-write-output"]["verified"],
            "partial search passed as complete")
    try:
        job_report(training, "after-round-input", "damaged-checkpoint")
    except ValueError as exc:
        require("changed checkpoint" in str(exc), "unrelated checkpoint failure")
    else:
        raise ValueError("accepted corrupted checkpoint")
    variants = []
    for row in json.loads((directory/"information.json").read_bytes()):
        prior = Fairness()
        prior.remaining, prior.round_number = dict.fromkeys(row["previous"]), row["number"]
        arb = row["arb"]
        check_routes(arb, prior, set(), enabled=True)
        primary = arb["choice"]["action"]
        result = route_replay(arb, dict(action=primary, before_ref="fixed"), {p["action"]["id"] for p in arb["candidates"]})
        variants.append(dict(result, changed=binding(primary) != result["alternative"]))
    return dict(jobs=jobs, variants=variants, changed=sum(r["changed"] for r in variants))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("runtime", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify-receipts", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)

    def save(name, result):
        (args.out/name).write_text(json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(",", ":"))+"\n")

    for number in ("13", "14", "16"):
        root = args.runtime/("integrated-pilot"+number)
        build = json.loads((root/"subset.json").read_bytes())["launch"]["commit"]
        rows = []
        for public in sorted((root/"captures").glob("*/*/public")):
            row = history(public, root/"checks"/public.parent.name/"receipts")
            rows.append(row)
            result = row["health"]["growth_effects"]
            name = number+"-"+row["game"]
            if args.verify_receipts:
                from scripts.v22_receipts import inspect
                from scripts.v22_phase_contract import public_reader_contracts
                strict, projected, available = public_reader_contracts(public, build)
                review = Effects(public, 5)
                summary = inspect(public, args.out/"receipts"/name, require_projections=True,
                                  require_native=False, health_review=review, strict_regions=strict,
                                  strict_projection=projected, strict_availability=available)
                require(result == review.finish(summary), "raw and archived receipts differ " + name)
            save(name+".json", result)
            print(number, build, row["game"], result["actions"], result["last_prefix"], flush=True)
            for k, t in result["tasks"].items():
                print(k, t["counts"], t["signed"], flush=True)
        require(rows, "missing capture")
        save("batch-"+number+".json", dict(build=build, **batch(rows)))
    data = fixed(args.runtime/"validation45/regression")
    save("fixed.json", data)
    print("fixed", len(data["variants"]), data["changed"], flush=True)


if __name__ == "__main__":
    main()
