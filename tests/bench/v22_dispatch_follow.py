"""Use one frozen caller on each branch of every directly changed preparation.

These isolated diagnostics never authorize a voter. A legal follow-up of an
unprepared alternative measures its outcome but cannot complete the plan.
"""
import argparse
from collections import Counter
from contextlib import nullcontext
from pathlib import Path

from scripts.v21_collect import plan, save
from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import verify_bundle
from tests.bench.v22_dispatch_comparisons import bind
from tests.bench.v22_dispatch_probes import branch_key, receipts, run
from tests.bench.v22_dispatch_sources import preview_cases
from tests.bench.v22_reversible_arms import caller_claim, forecast_before, prior_wires, report_arm
from tests.bench.v22_reversible_opportunities import item


def eligible_case(request):
    return bool(request and request["kind"] == "prepare" and request["changed"]
                and request["direct"] and request["served"])


def permission(binding, lost, legal, remaining):
    """Permission of the measuring instance and applicability of the plan are separate."""
    require(legal is (binding not in ("boundary", "unavailable", "divergent")),
            "not an eligible diagnostic")
    reason = "budget" if remaining <= 1 else "protected_loss" if lost and legal else binding
    probe = legal and remaining > 1
    return dict(probe=probe, applicable=probe and reason == "natural", reason=reason)


def exercise(result, approval, original):
    if not result or not result["goal"]:
        return None
    effect = result["goal"]
    bound = bool(approval["applicable"] and effect["compatible"])
    return dict(bound=bound, actual_use=original == "executed", achieved=effect["achieved"],
                complete=effect["complete"], net=effect["net"], outside=effect["net_outside"],
                restored=effect["restored"], avoided=result["reading"]["all"]["avoided"],
                errors=result["reading"]["all"]["updated"], progress=result["progress"])


def paired(a, b):
    if a is None or b is None:
        return None
    return {k: a[k]-b[k] for k in ("bound", "net", "avoided", "errors", "outside", "progress")}


def cases(root, game, job, scopes, first, previous):
    data, history, plans = job
    issued = {p["id"]: p for p in plans}
    index = {h["command"]: i for i, h in enumerate(history)}
    for row in data["rows"]:
        q = row.get("request")
        if not eligible_case(q):
            continue
        n = index[row["command"]]
        path = root/"captures"/game/game/"public"/"decisions"/(row["command"]+".json")
        require(file_digest(path) == row["decision"], "changed original preparation")
        decision = read(path)
        offer = decision["generated_route"]["offer"]
        caller = offer["plan"]["caller"]
        pair = q["pair_id"]
        request = issued[pair]
        scope, question = scopes[pair]
        require(question is q and caller == q["caller"] and not q["companion"] and q["pair"] is not None
                and q["contract"] == digest(scope) and q["proof"] == offer["proof"]
                and history[n]["prefix"] == row["prefix"], "changed original consumer")
        case = dict(game=game, step=n, ordinary=row["step"], prefix=row["prefix"], before=row["before"], caller=caller,
                    selected=request["selected"], alternative=request["without"], plan=request, scope=scope,
                    proof=dict(use=item(offer)), reads=sorted(decision["generated_reads"]["reads"]))
        samples, predictions = forecast_before(case, history[:n])
        prior = history[n-1]["response"]
        remaining = decision["task_arbitration"]["remaining_actions"]
        for label in ("selected", "alternative"):
            command = case[label]
            key = branch_key(game, row["prefix"], command)
            proof, actual = first[key]
            ref = "separate/"+digest([command, proof["sha256"]])
            if not q["pair"]["reproduced"] or not actual:
                certificate, forecast = dict(status="divergent"), None
            else:
                certificate, forecast = caller_claim(case, samples, prior, actual, command, ref)
            lost = (sum(actual["frame"][-1][y][x] != v for x, y, v in scope["endpoint"])
                    if actual and proof["status"] == "aligned" else 0)
            allow = permission(certificate["status"], lost, forecast is not None, remaining)
            old = previous.get((game, row["prefix"], tuple(command), tuple(caller))) if allow["probe"] else None
            payment = (q.get("next") or {}).get("status") if label == "selected" else None
            original = dict(game=game, prefix=row["prefix"], step=row["step"], event=row["event"],
                            plan=pair, evidence=proof, decision=row["decision"], preparation=item(offer),
                            arm=label, command=command, caller=caller, remaining=remaining, scope=digest(scope),
                            eligibility=allow, certificate=certificate, lost=lost, original=payment,
                            prior=old[2]["sha256"] if old else None)
            key = digest(original)
            yield dict(key=key, **original), (case, history, predictions[tuple(command)], actual, forecast, old)


def freeze(root, build, probes, reuse, older):
    stamp, jobs, scopes = preview_cases(root, build)
    first, source = run(stamp, jobs, probes, reuse, collect=False)
    previous, seals = prior_wires(older)
    pending, series, counts, accessed = {}, [], Counter(), set()
    for game, job in jobs.items():
        accessed.update(bind(job, scopes[game], first))
        for row in job[0]["rows"]:
            q = row.get("request")
            counts.update(actions=1, changed=int(bool(q and q["changed"])),
                          direct=int(bool(q and q["direct"])), eligible=int(eligible_case(q)))
        for record, payload in cases(root, game, job, scopes[game], first, previous):
            require(record["key"] not in pending, "duplicate follow-up")
            series.append(record)
            pending[record["key"]] = payload
    require(accessed == first.keys() and len(series) == 2*counts["eligible"], "omitted branch")
    schedule = dict(schema=1, authority="diagnostic_only", rule="all_direct_preparations_same_caller_if_legal",
                    source=stamp, contrasts=source, previous=seals, counts=dict(counts), series=series)
    seen = {(field, receipt[field]) for receipt, _ in first.values() for field in ("guid", "card")}
    require(len(seen) == 2*len(first), "duplicated original measurements")
    return schedule, pending, seen


def settle(task, payload, base, folder, seal, seen):
    case, history, predicted, first, forecasts, old = payload
    allow, cmd = task["eligibility"], task["caller"]
    n, label, key = case["step"], task["arm"], task["key"]
    result = dict(key=key, pair=task["plan"], label=label, reason=allow["reason"],
                  second=None, outcome=None, receipt=None, progress=None)
    if not allow["probe"]:
        return result
    wire, prior, stored = old or (folder/(key+".jsonl.gz"), seal, None)
    commands = [*history[:n], dict(action=tuple(task["command"]), response=first)]
    if base and not stored:
        capture_arm(base, task["game"], commands, cmd, wire, prior)
    proof, last = read_arm(task["game"], commands, cmd, wire, prior)
    require(not stored or proof == stored, "changed archived caller")
    receipts(seen, proof, len(commands))
    result["second"] = proof
    if last is not None:
        outcome = report_arm(case, history, label, predicted, first, task["certificate"], forecasts, last)
        result.update(outcome=outcome, receipt=exercise(outcome, allow, task["original"]),
                      progress=last["levels_completed"]-history[n-1]["response"]["levels_completed"])
    return result


def summary(rows):
    outcomes = {"selected": Counter(), "alternative": Counter()}
    compared = Counter()
    require(len(rows) % 2 == 0, "missing follow-up")
    for a, b in zip(rows[::2], rows[1::2], strict=True):
        require(a["pair"] == b["pair"] and a["label"] == "selected" and b["label"] == "alternative",
                "crossed original preparation")
        for arm in (a, b):
            totals = outcomes[arm["label"]]
            totals.update(["reason_"+arm["reason"]])
            totals.update(planned=1, paid=int(arm["second"] is not None))
            if arm["receipt"]:
                totals["comparable"] += 1
                totals.update(arm["receipt"])
        difference = paired(a["receipt"], b["receipt"])
        if difference is not None:
            compared["comparable"] += 1
            compared.update(difference)
        if a["progress"] is not None and b["progress"] is not None:
            compared.update(paid_progress=1, level_delta=a["progress"]-b["progress"])
    return dict(arms=outcomes, differences=compared)


def inspect(root, build, probes, folder, reuse, older, *, collect=False):
    schedule, pending, seen = freeze(root, build, probes, reuse, older)
    path = folder/"commit.json"
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(set(schedule["source"]["games"]) <= set(games), "unknown game")
        folder.mkdir()
        save(path, schedule)
    require(read(path) == schedule, "different precommitted follow-ups")
    seal = file_digest(path)
    names = {t["key"]+".jsonl.gz" for t in schedule["series"] if t["eligibility"]["probe"] and not t["prior"]}
    server = official(bundle, folder) if collect and names else nullcontext(None)
    rows = []
    with server as base:
        for task in schedule["series"]:
            require(seal == file_digest(path), "changed scope or follow-up")
            rows.append(settle(task, pending[task["key"]], base, folder, seal, seen))
            if collect:
                save(folder/"progress.json", rows)
    require(seal == file_digest(path) and names == {w.name for w in folder.glob("*.jsonl.gz")}
            and (not rows or rows == read(folder/"progress.json")), "unexpected or missing follow-up")
    result = dict(seal=seal, measured=len(names), evidence=rows, **summary(rows))
    if collect:
        save(folder/"summary.json", result)
    require(result == read(folder/"summary.json"), "mismatched caller outcome")
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("probes", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--build", required=True)
    p.add_argument("--reuse", type=Path, action="append", default=[])
    p.add_argument("--earlier-caller", type=Path, action="append", default=[])
    p.add_argument("--collect", action="store_true")
    args = p.parse_args()
    result = inspect(args.source, args.build, args.probes, args.output, args.reuse, args.earlier_caller,
                     collect=args.collect)
    print(result["seal"], result["arms"], result["differences"])
