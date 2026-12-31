"""Read actual production terminal contracts from a pristine producer checkout.

Use as stdin of the producer's native Python process. Only public files and
their original payment records are read. Standard output is gzip-compressed
JSON lines. A prefix can end with a command that has no payment yet.
"""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

from scripts.v14_click_binding import checked_click_binding
from scripts.v21_click_grid import check_grid_protocol
from scripts.v22_fibre_contract import require_payment_version
from scripts.v22_generated_methods import MethodReview, review_method_payment
from scripts.v22_operational import action, require
from tests.bench.v14_computation_process import digest as method_digest
from tests.bench import v22_paid_consumers as audit


def generated(items):
    return [c for c in items if c["method"] and c["purpose"] == "terminal"]


def issue(review, decision, sequence, before, cmd):
    """Reader parameters and targets are taken before admitting the paid result."""
    plan = decision.get("generated_methods")
    calls = []
    readers = {}
    seal = None
    if plan is not None:
        require(plan["sequence"] == sequence and plan["command"] == cmd and plan["before"] == before and
                plan["seal"] == method_digest({k: v for k, v in plan.items() if k != "seal"}), "unbound method plan")
        calls = generated(plan["calls"])
        for c in calls:
            r = review.active[c["id"]]
            readers[c["id"]] = {k: r[k] for k in ("method", "generation", "purpose", "members", "ports", "sensors")
                                if k in r}
        seal = plan["seal"]
    prev = review.previous
    return dict(op="issue", command=cmd, sequence=sequence, before=before, seal=seal, calls=calls, readers=readers,
                previous=prev["command"] if prev else None)


def capture(public, launch, partial, emit):
    session = audit.payload(public, "learning/session.json")
    ledger = audit.observer(public, launch, session)
    game = public.parent.parent.name if public.parent.name == "transport-retry" else public.parent.name
    require(game in launch["games"] and public.name == "public", "foreign public ledger")
    review = MethodReview()
    groups = audit.confirmation_groups(session)
    events, paid = {}, set()
    prior = pending = None
    for path in audit.ordered_event_paths(public):
        event = audit.payload(public, path.relative_to(public))
        audit.check_event_names(event)
        key, number, seq = event["event_id"], event["command_ref"], event["sequence"]
        cmd = list(action(event["action"]))
        require(key == path.stem and key not in events and seq == int(number[1:]) and
                event["before_ref"] == (prior[0]["event_id"] if prior else None) and
                (seq == prior[0]["sequence"]+1 if prior else not cmd[0] and seq in (1, 2)), "broken event chain")
        if prior is None and seq == 2:
            audit.check_scorecard_open(public, event, game)
        name = number+".json"
        open_tail = bool(partial and cmd[0] and not (public/"learning/paid-checks"/name).is_file())
        command = audit.payload(public, "commands/"+name)
        audit.check_receipt_command(command, event, game, allow_sent=open_tail)
        decision = audit.check_dispatch_seal(public, event, command, prior)
        if cmd[0]:
            require(cmd[0] in prior[1]["available_actions"] and number not in paid and decision,
                    "duplicate or unavailable command")
            order = issue(review, decision, seq, event["before_ref"], cmd)
            order["dispatch"] = event["dispatch"]["decision_sha256"]
            if open_tail:
                pending = dict(sequence=seq, command=cmd, dispatch=order["dispatch"])
                break
            emit(order)
        data = audit.confirmed_public_response(public, event, command)
        events[key] = event
        if not cmd[0]:
            require(not decision, "RESET signed as a use")
            emit(dict(op="start", sequence=seq, event=key, frame=data["frame"][-1], blob=event["response_blob"]))
            prior = event, data
            continue
        raw = audit.read_public_file(public, "checks/"+name)[0]
        payment = sha256(raw).hexdigest()
        audit.checked_payment_seal(public, session, decision, event, order["dispatch"], payment)
        checked = audit.read_public_check(public, name, raw=raw)
        require_payment_version(ledger.method_protocol, decision, checked)
        audit.record_confirmation_group(groups, event, decision, checked, lambda ref: (events[ref], None))
        boundary = audit.classify(prior[1], event, data)
        result = review_method_payment(review, event, decision, checked, prior[1], data, tuple(cmd),
                                       boundary == "continuous") or {}
        check_grid_protocol(session, decision)
        click = None
        if cmd[0] == 6:
            grid = {}
            checked_click_binding(decision, checked, event, prior[1], data, required=True, grid_report=grid)
            request = json.loads(command["request_body"])
            echo = data["action_input"]
            require(grid.get("evidence") == "frozen" and echo["id"] == 6 and
                    grid["address"]["point"] == cmd[1:] == [request["x"], request["y"]] ==
                    [echo["data"]["x"], echo["data"]["y"]], "missing or unbound grid address")
            click = grid["address"]
        receipt = checked.get("generated_methods", {})
        paid.add(number)
        emit(dict(op="close", frame=data["frame"][-1], event=key, blob=event["response_blob"], payment=payment,
                  group=groups[key], boundary=boundary, continuous=boundary == "continuous", click=click,
                  seal=receipt.get("seal"), uses=generated(receipt.get("uses", [])),
                  counts={k: result.get(k, 0) for k in ("role_terminal", "improved", "regressed")}))
        prior = event, data
    if not partial:
        audit.checked_payment_index(public, session, paid)
        require(paid and len(paid) <= launch["budget"], "wrong payment horizon")
    return dict(paid=len(paid), pending=pending)


def export(root, stream, *, partial):
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    build = git("rev-parse", "HEAD")
    require(not git("status", "--porcelain") and Path.cwd().resolve() == audit.ROOT.resolve(),
            "use the unmodified producer checkout")
    launch, manifest, state = audit.header(root, build, partial=partial)
    games = sorted(launch["games"])
    totals = {}
    origin = root.parent/"registration.json"
    parent = sha256(origin.read_bytes()).hexdigest() if origin.is_file() else None

    def emit(row):
        stream.write(json.dumps(row, separators=(",", ":")).encode()+b"\n")

    emit(dict(op="header", build=build, manifest=manifest, budget=launch["budget"], games=games, partial=partial,
              root=str(root), parent=parent, started_ns=state["started_ns"]))
    for name in games:
        require(Path(name).name == name and name not in (".", ".."), "invalid game label")
        folder = root/"captures"/name/name
        main, retry = folder/"public", folder/"transport-retry"/"public"
        if partial:
            public = retry if (retry/"learning/session.json").is_file() else main
        else:
            record = audit.payload(root, "checks/"+name+"/status.json")
            public = Path(record["public"])
            require(public in (main, retry) and record["status"] == "audited", "unselected attempt")
        if partial and not (public/"learning/session.json").is_file():
            totals[name] = None
            continue
        emit(dict(op="game", game=name, attempt=str(public.relative_to(root))))
        result = capture(public, launch, partial, emit)
        if not partial:
            require(record["receipts"]["actions"] == result["paid"] and record["receipts"]["partial"] is False,
                    "incomplete selected game")
        totals[name] = result
        print(name, result["paid"], file=sys.stderr, flush=True)
    require(audit.header(root, build, partial=partial)[:2] == (launch, manifest) and
            git("rev-parse", "HEAD") == build and not git("status", "--porcelain") and
            (parent is None or sha256(origin.read_bytes()).hexdigest() == parent), "changed producer")
    if not partial:
        require(sum(r["paid"] for r in totals.values()) == state["summary"]["selected"], "lost paid rows")
    emit(dict(op="footer", coverage=totals, formal_acceptance=False, control=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--prefix", action="store_true")
    args = parser.parse_args()
    with gzip.GzipFile(fileobj=sys.stdout.buffer, mode="wb", mtime=0) as out:
        export(args.root.resolve(), out, partial=args.prefix)
