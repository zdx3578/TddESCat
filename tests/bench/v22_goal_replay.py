"""Recheck old public receipts, reading no current-run outcomes during production."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import resource
from time import monotonic

from scripts.v22_goal_effects import GoalEffects
from scripts.v22_health import identity, require
from scripts.v22_receipts import Receipts, audit
from tests.bench.v22_object_closure import reference


def replay(public):
    start = monotonic()
    from scripts.v22_phase_contract import public_reader_contracts
    strict, projected, available = public_reader_contracts(public)
    ledger = Receipts(strict_regions=strict, strict_projection=projected, strict_availability=available)
    from scripts.v22_fibre_contract import public_protocol
    ledger.method_protocol = public_protocol(public,ledger=ledger)
    monitor = GoalEffects(public, 5)

    def collect(*args):
        ledger(*args)
        monitor.check(*args, ledger)

    result = audit(public, on_receipt=collect)
    game = result["game"]
    report = monitor.finish(dict(game=game, actions=result["totals"]["actions"], last_prefix=ledger.prefix))
    require(json.loads(json.dumps(report)) == report, "lossy goal record")
    run = next(p for p in public.parents if (p/"result.json").is_file())
    row, = (r for r in json.loads((run/"result.json").read_bytes())["rows"] if r["game"] == game)
    require((Path(row["capture"])/game/"public").resolve() == public.resolve(), "different capture")
    chain = (run/"checks"/game/"receipts"/"steps.json").read_bytes()
    require([reference(r) for r in json.loads(chain)] == [reference(r) for r in report["receipts"]],
            "identity, prefix, action or command differs from the historical audit")
    for item in report["tasks"].values():
        require([r["event"] for r in item["events"]] == [r["event"] for r in report["receipts"]],
                "task did not examine every action")
    return dict(public=str(public.resolve()), game=game, actions=report["actions"], last_prefix=ledger.prefix,
                historical_commit=row["original"]["origin"]["commit"], steps_sha256=sha256(chain).hexdigest(),
                report_sha256=identity(report), seconds=round(monotonic()-start, 3),
                tasks={t: {k: a[k] for k in ("counts", "rates", "first_error")}
                       for t, a in report["tasks"].items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path, nargs="+")
    runs = [replay(p) for p in parser.parse_args().public]
    print(json.dumps(dict(runs=runs, peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss), indent=2))
