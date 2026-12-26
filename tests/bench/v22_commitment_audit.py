"""Cross-read an actual Julia/GAP signed commitment. No production response functions."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]
from scripts.v22_commitment import audit_commitment, checked_outcome
from scripts.v22_operational import audit_domain, require
from tests.bench.v21_common_online import check_generation, image


def verify(data):
    report = data["report"]
    frame = data["frame"]
    event = dict(before_ref="u", event_id="v", action=data["arb"]["choice"]["action"])
    ticket = data["adjacent"]
    cmd = ticket["forecast"]["command"]
    roots = {i: [i, "action-object/"+i, p, "blob-"+i, "blob-"+p, "read-"+i] for i, p in (("a", "s"), ("b", "t"))}
    verified = audit_domain(report, data["history"], frame, data["candidates"],
                            before=event["before_ref"], menu=[1, 2, 5, 6, 7])
    results = audit_commitment(report, data["arb"], ticket, data["contracts"], verified, data["verdict"],
                               event, frame, data["confirmed"], True, roots)
    history = {r["event"]: (r["command"], image(r["prior"]), image(r["after"])) for r in data["history"]}
    ordered = {key: (a, b, [f]) for key, (a, b, f) in history.items()}
    check_generation(ticket, image(frame), cmd, history=history, order_history=ordered)
    prior = dict(frame=[frame], game_id="public", guid="admission", levels_completed=0, state="NOT_FINISHED")
    response = dict(prior, frame=[data["confirmed"]])
    contract, = data["contracts"]
    actual = checked_outcome(contract, dict(adjacent_effect=ticket), dict(adjacent_effect=data["verdict"]),
                             event, prior, response)
    settled, = data["settled"]["questions"]
    require((settled["status"], settled["reason"]) == actual, "wrong settlement")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    original = json.loads(parser.parse_args().file.read_bytes())
    results = verify(deepcopy(original))
    p = "adjacent.operational."
    corrupt = {p+"claims.0.positive": [], p+"claims.0.opponent.1": 4, p+"claims.0.negative": [1],
               p+"claims.0.targets.0.3": 4, p+"claims.0.subject.2": 99, p+"primary": None,
               p+"stamp.trials": 300, p+"scope.events": ["a"], p+"scope.roots.0": "later",
               p+"changed_by_supplier": False, p+"attempts": [], p+"attempts.0.failures.0.missing": [],
               p+"attempts.0.failures.1.kind": "adjacent", p+"attempts.0.blocked": [[5, 2]],
               p+"attempts.0.endpoint": [], p+"attempts.0.decision.action.id": 1,
               "adjacent.reads": ["a"], "adjacent.forecast.edits": [], "adjacent.generation.operational.blocked": [[5, 2]],
               "adjacent.generation.operational.extra.0.3": 2, "arb.candidates": [], "arb.served": [],
               "contracts.0.operational_probe.slot": 30, "contracts.0.queries": ["borrowed"], "contracts": [],
               "verdict.operational.0.primary": False, "verdict.operational.0.event": "unissued",
               "verdict.operational.0.observed": [3, 2], "confirmed.2.5": 4,
               "settled.questions.0.reason": "operational_refuted"}
    for path, value in corrupt.items():
        sample = deepcopy(original)
        keys = [int(k) if k.isdigit() else k for k in path.split(".")]
        target = sample
        for k in keys[:-1]:
            target = target[k]
        target[keys[-1]] = value
        try:
            verify(sample)
        except ValueError:
            continue
        raise AssertionError("accepted changed field "+path)
    print(json.dumps(dict(results=results, rejected=len(corrupt))))


if __name__ == "__main__":
    main()
