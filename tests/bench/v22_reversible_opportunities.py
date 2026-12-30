"""Identify prior, actually signed two-step returns from the current public prefix.

This audit is an observer with no vote. Historical reversibility of a subset,
service of some other group on the same commands and previously signed delivery
of this whole request are deliberately different outcomes.
"""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_forks import file_digest  # noqa: E402
from scripts.v22_generated_reads import GeneratedReadAudit  # noqa: E402
from scripts.v22_generated_routes import RouteReview  # noqa: E402
from scripts.v22_operational import action, digest, require  # noqa: E402
from scripts.v22_receipts import observation  # noqa: E402
from scripts.v22_route_scope import bound  # noqa: E402
from tests.bench.v21_common_online import classify  # noqa: E402
from tests.bench.v22_generated_utility import emission  # noqa: E402
from tests.bench.v22_handoff_limits import potential  # noqa: E402
from tests.bench.v22_handoff_scope import consequence  # noqa: E402


def item(offer):
    effect = offer["effect"]
    return dict(emission(offer), program=effect["id"], consumer=offer["plan"]["caller"],
                output=[[*p, effect["value"]] for p in effect["members"]])


def pair_key(row):
    """A physical test can serve more than one review. Keep distinct authorizations."""
    return digest([row["game"], row["prefix"], sorted([row["selected"], row["alternative"]]), row["caller"]])


def repeated(history, issue, ledger):
    proposal = issue["offer"]
    use = item(proposal)
    limits = potential(history, use, set(issue["reads"]), proposal["plan"]["sources"])
    physical = limits.pop("earlier")
    paid, same = [], []
    for prior, first, last in physical:
        old = ledger.get(first, {})
        delivered = ledger.get(last, {})
        if old.get("status") != "ready" or delivered.get("status") != "executed":
            continue
        require(delivered.get("opened") == first and old["offer"]["kind"] == "prepare",
                "crossed continuation")
        former = item(old["offer"])
        require(former["command"] == use["command"] and former["consumer"] == use["consumer"],
                "different previously paid commands")
        proof = dict(events=[prior, first, last], earlier=former)
        paid.append(proof)
        if former == use:
            same.append(proof)
    return dict(**limits, physical=physical, paid=paid, same=same, use=use)


def valuation(scope, uses, before, first, after):
    result = consequence(scope, before, first, after, uses)
    require(set(map(tuple, scope["throughout"])) == set(map(tuple, uses["holds"])),
            "changing the protection domain")
    require(result["net"] <= sum(before[y][x] != v for x, y, v in uses["output"]),
            "gain impossible from the initial state")
    return result


def export(public, steps, target):
    """Stream an exact prefix, including unmodified receipt and decision bytes."""
    require(steps > 0, "empty measurement")
    files = sorted((public/"events").glob("*.json"))[:steps+1]
    require(len(files) == steps+1, "short archive")
    with gzip.GzipFile(fileobj=target, mode="wb", mtime=0, compresslevel=2) as out:
        for i, path in enumerate(files):
            event = json.loads(path.read_bytes())
            response = (public/"blobs"/event["response_blob"]).read_bytes().decode("utf-8")
            decision = check = None
            if i:
                filename = event["command_ref"]+".json"
                decision = (public/"decisions"/filename).read_bytes().decode("utf-8")
                check = json.loads((public/"checks"/filename).read_bytes())
                require(sha256(decision.encode()).hexdigest() == event["dispatch"]["decision_sha256"],
                        "changed decision bytes")
            require(sha256(response.encode()).hexdigest() == event["response_blob"], "changed receipt bytes")
            row = dict(game=public.parent.name, step=i, event=event, response=response, decision=decision, check=check)
            out.write(json.dumps(row, separators=(",", ":")).encode()+b"\n")


def authenticate(body, previous):
    raw, event = body["response"], body["event"]
    cmd = action(event["action"])
    data = json.loads(raw)
    echo = data["action_input"]
    require(sha256(raw.encode()).hexdigest() == event["response_blob"] and event["completion"] == "confirmed",
            "changed response or no receipt")
    require(data["game_id"] == body["game"] and
            cmd == (echo["id"], echo["data"].get("x", -1), echo["data"].get("y", -1)), "different command")
    if body["step"] == 0:
        require(cmd == (0, -1, -1) and body["decision"] is body["check"] is None, "missing initial reset")
        return cmd, data, None
    require(previous and previous["event_id"] == event["before_ref"]
            and event["dispatch"]["before_response"] == previous["response_blob"]
            and previous["sequence"]+1 == event["sequence"], "different prefix")
    require(event["dispatch"]["decision_sha256"] == sha256(body["decision"].encode()).hexdigest(),
            "different pre-action decision")
    decision = json.loads(body["decision"])
    check = body["check"]
    require(decision["before_ref"] == event["before_ref"] and decision["command_id"] == event["command_ref"]
            and check["event_ref"] == event["event_id"] and action(decision["action"]) == cmd == action(check["action"]),
            "different consumer or command")
    return cmd, data, decision


def choose(issue, decision, history, ledger, totals):
    if not issue or not issue.get("offer") or issue["offer"]["kind"] != "prepare":
        return None
    proof = repeated(history, issue, ledger)
    for level, active in (("offered", True), ("served", issue["served"]), ("changed", issue["changed"])):
        if active:
            totals[level] += 1
            totals[level+"_room"] += int(proof["room"])
            for kind in ("physical", "paid", "same"):
                totals[level+"_"+kind] += int(bool(proof[kind]))
    if proof["room"] or not proof["paid"]:
        return None
    if decision["task_arbitration"]["remaining_actions"] < 2:
        totals["no_follow_budget"] += 1
        return None
    return proof


def audit(path, *, producer=None):
    # The original compact diagnostic streams carried no build attestation.
    # They remain confined to their pre-projection scope. They cannot credit
    # newer clients. Current evidence needs an independently pinned build.
    from scripts.v22_phase_contract import availability_at, contract_at, projection_at
    regions = True if producer is None else contract_at(producer)
    projected = False if producer is None else projection_at(producer)
    available = False if producer is None else availability_at(producer)
    records, totals, cases, proposals = {}, {}, [], []
    previous = prior = current = None
    with gzip.open(path) as stream:
        for line in stream:
            body = json.loads(line)
            game, step, event = body["game"], body["step"], body["event"]
            cmd, data, decision = authenticate(body, previous)
            if step == 0:
                require(game not in records, "duplicate trajectory")
                history, ledger, counts = [], {}, Counter()
                records[game], totals[game], current = history, counts, game
                prefix = digest([game])
                m2 = GeneratedReadAudit(strict_regions=regions, strict_projection=projected,
                                        strict_availability=available)
                m3 = RouteReview()
            else:
                require(current == game and len(history) == step and data["guid"] == prior["guid"],
                        "crossed or missing step")
                issue = decision.get("generated_route")
                # Decide whether to measure before admitting any fact from the current outcome.
                proof = choose(issue, decision, history, ledger, counts)
                boundary = classify(prior, event, data)
                if not decision.get("adjacent_effect") and boundary == "continuous":
                    boundary = "isolated_probe"
                check = body["check"]
                row = m3.verify(event, decision, check, prior, data, boundary, m2.samples, step, prefix)
                m2.verify(event, decision, check, prior, data, boundary)
                counts.update(steps=1, verified_route=int(bool(row)))
                if proof:
                    require(row and row["kind"] == "prepare", "missing historical preparation")
                    proposals.append(dict(step=step, game=game, prefix=prefix, paid=proof["paid"],
                                          same=len(proof["same"]), paired=bool(row["pair"])))
                    if row["pair"]:
                        plan = m3.scheduled[-1]
                        require(plan["id"] == row["pair"] and plan["prefix"] == prefix
                                and plan["selected"] == list(cmd), "different current intervention")
                        counts["paired_"+plan["mode"]] += 1
                        if plan["selected"] != plan["alternative"]:
                            scope = bound(decision, plan, prior["frame"][-1])
                            case = dict(game=game, step=step, prefix=prefix, before=event["before_ref"],
                                        caller=proof["use"]["consumer"], selected=plan["selected"],
                                        alternative=plan["alternative"], version=row["version"], plan=plan,
                                        scope=scope, proof=proof, reads=issue["reads"])
                            cases.append(dict(case, key=pair_key(case)))
                if boundary != "continuous":
                    ledger = {}
                elif row:
                    ledger[event["event_id"]] = dict(status=row["handoff"], offer=issue["offer"],
                                                     opened=row["opened"])
            history.append(dict(step=step, event=event["event_id"], action=cmd, response=observation(data), prefix=prefix))
            prefix = digest([prefix, cmd, observation(data)])
            prior, previous = data, event
    require(records and all(r["steps"] for r in totals.values()), "no paid actions")
    return dict(source=file_digest(path), counts=totals, proposals=proposals, cases=cases), records


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="operation", required=True)
    sub = commands.add_parser("export")
    sub.add_argument("public", type=Path)
    sub.add_argument("steps", type=int)
    sub = commands.add_parser("audit")
    sub.add_argument("archive", type=Path)
    sub.add_argument("--producer", help="原始构建的完整提交，省略时仅按原诊断口径核验")
    args = parser.parse_args()
    if args.operation == "audit":
        print(json.dumps(audit(args.archive, producer=args.producer)[0], sort_keys=True))
    else:
        export(args.public, args.steps, sys.stdout.buffer)
