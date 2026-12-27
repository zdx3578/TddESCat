"""Cross-read an actual Julia/GAP signed commitment. No production response functions."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]
from scripts.v22_commitment import audit_commitment, checked_outcome, audit_unsent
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
    ordered = {r["event"]: (r["command"], image(r["prior"]), [image(f) for f in r.get("frames", [r["after"]])])
               for r in data["history"]}
    check_generation(ticket, image(frame), cmd, history=history, order_history=ordered)
    prior = dict(frame=[frame], game_id="public", guid="admission", levels_completed=0, state="NOT_FINISHED")
    response = dict(prior, frame=[data["confirmed"]])
    contract, = data["contracts"]
    actual = checked_outcome(contract, dict(adjacent_effect=ticket), dict(adjacent_effect=data["verdict"]),
                             event, prior, response)
    settled, = data["settled"]["questions"]
    require((settled["status"], settled["reason"]) == actual, "wrong settlement")
    return results


def verify_rejection(archive):
    slot = "c000000006"
    detail = archive/"learning/unsent/revisions"/slot/"c000000001.json"
    revision = json.loads(detail.read_bytes())
    roots = {i: [i, "action-object/"+i, p, "blob-"+i, "blob-"+p, "read-"+i] for i, p in (("a", "s"), ("b", "t"))}
    record = dict(unsent_revisions=[revision], operational_domain=dict(stamp=dict(trials=2), events=["a"]))
    event = dict(command_ref=slot, before_ref="u", dispatch=dict(decision_sha256="0"*64))
    require(audit_unsent(archive, record, event, roots) == 1, "missing unsent revision")
    variants = [(dict(record, unsent_revisions=[]), event, roots),
                (dict(record, unsent_revisions=[dict(revision, sent=True)]), event, roots),
                (dict(record, operational_domain=dict(stamp=dict(trials=2), events=["a", "b"])), event, roots),
                (record, dict(event, before_ref="w"), roots),
                (record, dict(event, dispatch=dict(decision_sha256=revision["decision"])), roots),
                (record, event, dict(roots, a=roots["a"][:-1]))]
    for attempt in variants:
        try:
            audit_unsent(archive, *attempt)
        except ValueError:
            continue
        raise AssertionError("unverified replacement")
    return len(variants)


def verify_mixed(original):
    from scripts.v22_receipts import make_pairs, prediction, edits
    from scripts.v22_commitment import failure_rows
    verified = verify(deepcopy(original))
    require(len(verified) == 1 and verified[0]["hit"], "unconfirmed joint obligation")
    ticket = original["adjacent"]
    claim, = ticket["operational"]["claims"]
    changed, steady = claim["targets"]
    require(changed[2] != changed[3] and steady[2] == steady[3], "missing role distinction")
    require(ticket["generation"]["operational"]["extra"] == [changed], "held site written")
    decision = dict(action=original["arb"]["choice"]["action"], before_ref="u",
                    task_arbitration=original["arb"], operational_domain=original["report"], adjacent_effect=ticket)
    prior = dict(frame=[original["frame"]], available_actions=original["report"]["stamp"]["menu"])
    pairs = make_pairs(decision, prior, 3, "prefix")
    require(pairs and all(item["goals"] == [changed] and steady[:3] in item["holds"] for item in pairs),
            "lost hold or credited identity as change")
    diff, counts = prediction(ticket, edits(image(original["frame"]), image(original["confirmed"])))
    require(counts["added_correct"] == len(diff["added_correct"]) == 1 and counts["hits"] == counts["actual"] == 1,
            "credited identity in prediction")
    require(not list(failure_rows([claim], [changed], [])), "spurious omission")
    for why, endpoint, blocked in (("protected", [changed], [steady[:2]]),
                                   ("overwritten", [changed, steady[:3]+[4]], [])):
        failure, = failure_rows([claim], endpoint, blocked)
        missing, = failure["missing"]
        require(missing["target"] == steady and missing["reason"] == why, "failed hold not retracted")
    for field in ("confirmed", "claim", "write", "source"):
        bad = deepcopy(original)
        if field == "confirmed":
            bad["confirmed"][steady[1]][steady[0]] = 4
        elif field == "claim":
            bad["adjacent"]["operational"]["claims"][0]["targets"].pop()
        elif field == "write":
            bad["adjacent"]["forecast"]["edits"].append([0]+steady[:3]+[4])
        else:
            bad["history"][0]["frames"][0][2][2] = 1
        try:
            verify(bad)
        except ValueError:
            continue
        raise AssertionError("accepted mixed obligation corruption "+field)
    return dict(changes=1, required_holds=1, pairs=len(pairs), rejected=4)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--withdrawal", type=Path)
    parser.add_argument("--mixed", type=Path)
    args = parser.parse_args()
    original = json.loads(args.file.read_bytes())
    results = verify(deepcopy(original))
    from scripts.v22_receipts import make_pairs, prediction, edits
    arb = original["arb"]
    report = original["report"]
    ticket = original["adjacent"]
    prior = dict(frame=[original["frame"]], available_actions=report["stamp"]["menu"])
    decision = dict(action=arb["choice"]["action"], before_ref="u", task_arbitration=arb,
                    operational_domain=report, adjacent_effect=ticket)
    pairs = make_pairs(decision, prior, 3, "prefix")
    require(len(pairs) == 2 and pairs[0]["reasons"] == ["witness"] and pairs[1]["reasons"] == ["early", "late"]
            and pairs[0]["goals"] == pairs[1]["goals"] and pairs[0]["alternative"] != pairs[1]["alternative"],
            "collapsed different commands or double credited identical commands")
    actual = edits(image(original["frame"]), image(original["confirmed"]))
    diff, counts = prediction(ticket, actual)
    require(counts["added_correct"] == len(diff["added_correct"]) == 2 and counts["previous_predicted"] == 0
            and counts["hits"] == 2 and counts["actual"] == 4, "incorrect same-input delta")
    p = "adjacent.operational."
    corrupt = {p+"claims.0.positive": [], p+"claims.0.opponent.1": 4, p+"claims.0.negative": [1],
               p+"claims.0.targets.0.3": 4, p+"claims.0.subject.2": 99, p+"primary": None,
               p+"stamp.trials": 300, p+"scope.events": ["a"], p+"scope.roots.0": "later",
               p+"changed_by_supplier": False, p+"attempts": [], p+"attempts.0.failures.0.missing": [],
               p+"attempts.0.failures.1.kind": "adjacent", p+"attempts.0.blocked": [[5, 2]],
               p+"attempts.0.endpoint": [], p+"attempts.0.decision.action.id": 1,
               "adjacent.reads": ["a"], "adjacent.forecast.edits": [], "adjacent.generation.operational.blocked": [[5, 2]],
               "adjacent.generation.operational.without": None,
               "adjacent.generation.operational.without.forecast.command.0": 2,
               "adjacent.generation.operational.without.forecast.reads": ["future"],
               "adjacent.generation.operational.without.forecast.edits": [[0, 5, 2, 2, 3]],
               "adjacent.generation.operational.without.forecast.predicted": 1,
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
    withdrawals = verify_rejection(args.withdrawal) if args.withdrawal else None
    mixed = verify_mixed(json.loads(args.mixed.read_bytes())) if args.mixed else None
    print(json.dumps(dict(results=results, rejected=len(corrupt), invalid_replacements=withdrawals, mixed=mixed)))


if __name__ == "__main__":
    main()
