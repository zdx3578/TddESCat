"""Trace a paid experiment through the two forecasts, settlement and a new reader.

This module is called after independent per-stage verification. It never
opens the historical checklist. A joined receipt demonstrates consumption,
not a causal improvement in the environment.
"""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from scripts.v22_operational import action, digest, require


def anchor(row):
    receipt = {k: row.get(k) for k in ("step", "event", "before", "action", "decision", "command", "prefix", "boundary")}
    read = row.get("generated_reads") or {}
    receipt["read"] = {k: read.get(k) for k in ("seal", "event", "before")}
    for name in ("capability", "generated_route", "generated_methods", "method_evidence"):
        receipt[name] = row.get(name)
    return digest(receipt)


def aggregate_clients(read, route, plan):
    """Reconstruct the M4 request including the exact M1 program and call shape."""
    from tests.bench.v14_computation_process import digest as wire_digest

    h, w = read["extent"]
    requests = defaultdict(set)
    for r in read["rows"]:
        if r["status"] == "known" and r["causes"]:
            requests["reuse", r["value"]].update(r["sites"])
    if route and route["served"] and route["offer"]["kind"] in ("prepare", "continue"):
        # A continuation releases the newly targeted members. Only the
        # remaining guards were actually sent to the learner.
        offer = route["offer"]
        target = offer["plan"]
        cells = target["holds"] if offer["kind"] == "prepare" else target.get("protected", ())
        for x, y, value in cells:
            require(type(x) is int and type(y) is int and 0 <= x < w and 0 <= y < h,
                    "unbound protection client")
            requests["protection", value].add(y*w+x+1)
    proof = plan["proof"]
    count = len(proof["program"]["roots"])
    requests["aggregate", w*h].update(range(1, count+1))
    shape = [len(v) for v in plan["edits"]] + plan["plan"]["needed"]
    profile = dict(before=plan["before"], seal=plan["seal"], definition=proof["definition"],
                   binding=(proof["question"], count, len(shape)), requested=shape)
    body = [(k, v, sorted(sites)) for (k, v), sites in sorted(requests.items())]
    return wire_digest(dict(body=body, profile=profile))


def shared_prediction(read, result, offer, plan):
    """One paid generated row with the same directed members in all three calls."""
    effect = offer["effect"]
    if effect["phase"] != 0:
        return None
    width = read["extent"][1]
    members = effect["members"]
    sites = [x+1+y*width for x, y in members]
    prior, value = effect["prior"], effect["value"]
    if digest([sites, 0, prior, value]) != effect["id"]:
        return None
    edits = dict(plan["edits"][0])
    for item in read["rows"]:
        if item["id"] != effect["id"] or item["status"] != "known" or not item["causes"]:
            continue
        if not item["projection"]:
            continue
        prediction = item["projection"]["value"]
        require(item["sites"] == sites and item["prior"] == prior and item["value"] == value and
                all(edits.get(n, prior) == prediction for n in sites), "different forecast or ordered binding")
        if prediction != value:
            continue
        cause = item["causes"][0]
        paid = [u for u in result["uses"] if u["id"] == cause and u["phase"] == 0 and u["expected"] == value]
        require(paid and sorted(p for u in paid for p in u["members"]) == sorted(members),
                "unpaid generated role")
        return dict(cause=cause, effect=effect["id"], member=sites[0], size=len(sites), prior=prior,
                    prediction=prediction, outcomes=sorted([u["actual"], len(u["members"])] for u in paid))
    return None


def payment_evidence(event, decision, check, row):
    """Extract only graph edges that cannot be recovered from per-kind representatives."""
    method, paid = decision["generated_methods"], check["generated_methods"]
    ref, before, command = event["event_id"], event["before_ref"], list(action(event["action"]))
    require((row["event"], row["before"], row["action"]) == (ref, before, command) and
            (method["before"], method["command"]) == (before, command) and
            (paid["event"], paid["seal"]) == (ref, method["seal"]), "wrong method payment")
    evidence = dict(event=ref, before=before, step=row["step"], command=command, group=paid["group"],
                    method=method["seal"], clients=None, anchor=anchor(row),
                    prediction=None, route=None, settlement=None, publications=[], repairs=[], uses=[])
    read, plan = decision.get("generated_reads"), decision.get("capability")
    route = decision.get("generated_route")
    if plan and read:
        result, settled = check["generated_reads"], check["capability"]
        require((plan["before"], plan["command"]) == (before, command) == (read["before"], read["command"])
                and result["event"] == settled["event"] == ref and
                result["source"] == read["seal"] == row["generated_reads"]["seal"] and
                settled["seal"] == plan["seal"], "unbound forecast consumers")
        if settled["status"] == "settled":
            calls = [r["id"] for r in settled["uses"] if r["status"] == "supported"]
            require(len(set(calls)) == 2 and set(calls) ==
                    {r["id"] for r in row["capability"]["uses"] if r["reader"] in ("relative", "joint")}
                    and set(calls) <= {r["use"] for r in check["scoped_settlement"]["applications"]
                                       if r["status"] == "supported"}
                    and row["capability"]["outcomes"] == settled["values"]["totals"]
                    and plan["proof"]["definition"] == settled["definition"], "unpaid finite callers")
            if method.get("clients") and method["clients"] == aggregate_clients(read, route, plan):
                evidence["clients"] = method["clients"]
            evidence["settlement"] = dict(seal=plan["seal"], read=read["seal"], definition=settled["definition"],
                                           consumers=calls, counts=settled["values"]["totals"],
                                           changed=row["capability"]["changed"])
        if route and route["served"] and route["changed"] and route["without"] is not None:
            received = check["generated_route"]
            offer = route["offer"]
            require(received["event"] == ref and received["served"] and
                    route["selected"] == received["selected"] == offer["command"] == command != route["without"]
                    and received["question"] == route["question"] and route["question"],
                    "unsettled control choice")
            evidence["route"] = dict(proof=offer["proof"], scope=offer["scope"], question=route["question"],
                                     effect=offer["effect"]["id"], kind=offer["kind"], without=route["without"])
            if result["status"] == "settled":
                evidence["prediction"] = shared_prediction(read, result, offer, plan)
    for p in paid["publications"]:
        if p["status"] == "published":
            evidence["publications"].append({k: p[k] for k in ("id", "parent", "generation", "support")})
    for repair in paid["repairs"]:
        if repair["purpose"] == "aggregate":
            fields = ("id", "method", "generation", "events", "members", "scope", "ports", "new_role")
            evidence["repairs"].append({k: repair[k] for k in fields})
    planned = {(c["id"], n): c for c in method["calls"] if c["purpose"] == "aggregate" for n in c["members"]}
    for use in paid["uses"]:
        if use["purpose"] != "aggregate":
            continue
        for n in use["members"]:
            call = planned.pop((use["id"], n), None)
            require(call and all(call[k] == use[k] for k in ("expected", "method", "generation")),
                    "unbound aggregate use")
            item = {k: use[k] for k in ("id", "method", "generation", "expected", "actual", "status")}
            if item["status"] != "unknown":
                require(evidence["clients"] and evidence["settlement"] and
                        evidence["settlement"]["counts"][n-1] == item["actual"] and
                        (item["status"] == "supported") == (item["expected"] == item["actual"]),
                        "wrong independent aggregate result")
            evidence["uses"].append(dict(item, member=n))
    require(not planned, "missing aggregate use")
    return dict(evidence, seal=digest(evidence))


def verify_path(path):
    """Check concrete bindings again, without relying on the envelope hash."""
    source, repair, later, used = (path[k] for k in ("source", "repair", "later", "use"))
    route, prediction, observed = source.get("route"), source.get("prediction"), source.get("settlement")
    require(route and route["question"] and route["proof"] and route["without"] != source["command"],
            "no paid decision change")
    require(prediction and prediction["cause"] and prediction["effect"] == route["effect"]
            and prediction["size"] == sum(size for _, size in prediction["outcomes"]), "unpaid prediction")
    require(observed and observed["read"] and observed["seal"] and len(set(observed["consumers"])) == 2
            and source["clients"] and later["clients"], "missing settlement or clients")
    require(repair and (source["event"] in repair["events"] or source["event"] == later["event"]) and
            used["id"] == repair["id"] and
            used["member"] in repair["members"] and used["method"] == repair["method"] and
            used["generation"] == repair["generation"], "replacement program")
    require(later["step"] > path["repaired_at"] and later["event"] not in repair["events"] and
            later["group"] and later["group"] not in path["groups"] and used["status"] in ("supported","refuted")
            and later["settlement"] and later["settlement"]["counts"][used["member"]-1] == used["actual"]
            and (used["expected"] == used["actual"]) == (used["status"] == "supported"), "not an independent use")
    if repair["method"]:
        teacher = path.get("teacher")
        require(teacher and teacher["id"] == repair["method"] and teacher["generation"] == repair["generation"] and
                teacher["step"] < path["repaired_at"] and later["event"] not in teacher["support"],
                "lost or late teacher")


def ablate(path):
    verify_path(path)
    tests = dict(command=("source", "route"), prediction=("source", "prediction"),
                 settlement=("source", "settlement"), clients=("source", "clients"),
                 program=(None, "repair"), independent=("later", "settlement"))
    if path["repair"]["method"]:
        tests["teacher"] = (None, "teacher")
    result = {}
    for name, (branch, key) in tests.items():
        alternative = deepcopy(path)
        (alternative[branch] if branch else alternative)[key] = None
        try:
            verify_path(alternative)
        except ValueError:
            result[name] = "rejected"
        else:
            raise ValueError("retained authority without " + name)
    return result


def inspect_rows(rows, *, on_path=None):
    """Chronological join within one independently audited game."""
    prior, definitions, teachers = {}, {}, {}
    totals, cases = Counter(), {}
    missing = 0
    for i, row in enumerate(rows, 1):
        event = row["event"]
        require(event not in prior and i == row["step"], "duplicate or unordered use")
        item = row.get("paid_chain")
        if not item:
            missing += int(row.get("generated_methods") is not None)
            prior[event] = None
            continue
        require(item["anchor"] == anchor(row) and item["seal"] == digest({k:v for k,v in item.items() if k!="seal"})
                and item["event"] == event and item["step"] == i, "different payment or method history")
        prior[event] = item
        totals["checked"] += 1
        if item["settlement"]:
            totals["settled"] += 1
            totals["bound_aggregate"] += int(bool(item["clients"]))
        if item["route"]:
            totals["changed"] += 1
            if item["prediction"]:
                totals["shared_effect"] += 1
                if item["settlement"] and item["clients"]:
                    totals["shared_settlement"] += 1
        for used in item["uses"]:
            if used["status"] == "unknown":
                totals["unsettled"] += 1
                continue
            totals["aggregate_paid"] += 1
            record = definitions.get(used["id"])
            if not record:
                continue
            repair, step, groups, source, teacher = record
            if source is None and item["route"] and item["prediction"] and item["settlement"] and item["clients"]:
                source = item
            if source is None:
                continue
            if repair["method"] and not teacher:
                totals["unlinked_teacher"] += 1
                continue
            path = dict(source=source, repair=repair, repaired_at=step, groups=groups,
                        joined_at="repair" if source["event"] != event else "later",
                        later=item, use=used, teacher=teacher)
            verify_path(path)
            if on_path is not None:
                on_path(path)
            key = "method_closure" if repair["method"] else "direct_closure"
            totals[key] += 1
            totals[key+"_"+used["status"]] += 1
            cases.setdefault(key, path)
        for repair in item["repairs"]:
            origins = [prior.get(e) for e in repair["events"]]
            if not all(origins):
                totals["unlinked_source"] += 1
                continue
            candidates = [p for p in origins if p["route"] and p["prediction"] and p["settlement"] and p["clients"]]
            source = candidates[0] if candidates else None
            if source:
                totals["repair"] += 1
            definitions[repair["id"]] = (repair, i, [p["group"] for p in origins], source, teachers.get(repair["method"]))
        for p in item["publications"]:
            teachers[p["id"]] = dict(p, step=i)
    example = cases.get("method_closure") or cases.get("direct_closure")
    status = ("method_closure" if cases.get("method_closure") else "direct_closure" if example else
              "unverified" if missing or not totals["checked"] else
              "unbound_input" if totals["settled"] and not totals["bound_aggregate"] else
              "no_later_use" if totals["repair"] else
              "no_linked_repair" if totals["shared_settlement"] else "no_common_paid_effect" if totals["changed"]
              else "no_command_change")
    return dict(status=status, counts=totals, missing=missing, example=example,
                destructive=ablate(example) if example else {})


def file_digest(path):
    with path.open("rb") as stream:
        return sha256_file(stream)


def sha256_file(stream):
    h = sha256()
    while part := stream.read(1 << 20):
        h.update(part)
    return h.hexdigest()


def reread(public, rows, prior, *, on_payment=None, on_verified=None):
    """Re-extract from signed decisions, including receipts from before this probe."""
    from tests.bench.v21_common_online import audit
    by_event = {row["event"]: row for row in rows}
    observed, reconstructed = set(), 0

    def visit(event, decision, check, previous, data):
        nonlocal reconstructed
        if not decision or "generated_methods" not in decision:
            return
        ref = event["event_id"]
        row = by_event.get(ref)
        require(row and ref not in observed and event["before_ref"] == row["before"] and
                event["dispatch"]["decision_sha256"] == row["decision"], "lost method commitment")
        observed.add(ref)
        piece = payment_evidence(event, decision, check, row)
        if row.get("paid_chain"):
            require(piece == row["paid_chain"], "mismatched stored cross-stage evidence")
        else:
            reconstructed += 1
            row["paid_chain"] = piece
        if on_verified is not None:
            on_verified(prior["game"], row, event, decision, check, previous, data)
        if on_payment is not None:
            on_payment(event, decision, check, row)

    result = audit(public, partial=prior["partial"], on_receipt=visit,
                   event_limit=prior["through"] if prior["partial"] else None)
    require(result["game"] == prior["game"] and result["commitment_sha256"] == prior["commitment_sha256"]
            and observed == {r["event"] for r in rows if r.get("generated_methods") is not None},
            "different capture or omitted method settlement")
    return dict(checked=len(observed), reconstructed=reconstructed)


def selected_capture(captures, receipts, game, *, preview):
    """Resolve the issued attempt. Never read the discarded transport arm."""
    require(type(game) is str and game not in ("", ".", "..") and Path(game).name == game,
            "unsafe game reference")
    parent = captures.resolve(strict=True)/game/game
    status = receipts.parent/"status.json"
    if preview and not status.exists():
        require(not (parent/"transport-retry").exists(), "unsealed retry selection")
        return parent/"public"
    require(receipts.name == "receipts" and receipts.parent.name == game and status.is_file(),
            "unidentified collection member")
    row = json.loads(status.read_bytes())
    name = row["original"]["selected"]
    attempts = row["original"]["attempts"]
    expected = ["initial"] if name == "initial" else ["initial", "transport-retry"]
    require(row["game"] == game and row["status"] == "audited" and name == expected[-1] and
            [a["attempt"] for a in attempts] == expected and attempts[-1]["selected"] is True and
            all(a["selected"] is False for a in attempts[:-1]), "unverified or ambiguous selected attempt")
    public = parent/("transport-retry" if name == "transport-retry" else "")/"public"
    require(public == Path(row["public"]) == public.resolve(strict=True), "substituted selected capture")
    return public


def review(directory, *, captures=None, preview=False, challenge=False, on_verified=None):
    """Read one receipt directory or the checks tree of one batch."""
    require(not challenge or captures, "raw challenge requires captures")
    games, counts = {}, Counter()
    for path in sorted(directory.rglob("steps.json")):
        root = path.parent
        if not (root/"audit.json").is_file() or not (root/"summary.json").is_file():
            continue
        summary = json.loads((root/"summary.json").read_bytes())
        audit = json.loads((root/"audit.json").read_bytes())
        game = audit["game"]
        require(game not in games and summary["game"] == game and (preview or not summary["partial"]) and
                summary["commitments"] == audit["commitment_sha256"], "incomplete or mixed capture")
        files = ("steps.json", "uses.json", "deletions.json", "law_history.json", "handoffs.json")
        fingerprint = digest([[k, file_digest(root/k)] for k in files])
        if "receipt_evidence" in summary:
            require(fingerprint == summary["receipt_evidence"], "changed sealed receipts")
        rows = json.loads(path.read_bytes())
        require(len(rows) == summary["actions"], "lost commands")
        public = selected_capture(captures, root, game, preview=preview) if captures else None
        reread_counts = reread(public, rows, audit, on_verified=on_verified) if captures else None
        result = inspect_rows(rows)
        counts.update(result["counts"])
        games[game] = dict(**result, actions=len(rows), reread=reread_counts, files=fingerprint,
                           sealed=summary.get("receipt_evidence") == fingerprint, partial=summary["partial"])
        if challenge and result["example"]:
            from scripts.v22_paid_challenge import reopen
            games[game]["raw_challenge"] = reopen(public, rows, audit, result["example"])
    require(games, "no independently verified receipts")
    return dict(preview=preview, games=games, counts=counts,
                method_closure=any(g["status"] == "method_closure" for g in games.values()),
                interpretation="read and use provenance only", causal_authority=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--captures", type=Path)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--challenge", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = review(args.directory, captures=args.captures, preview=args.preview, challenge=args.challenge)
    with args.output.open("x") as writer:
        json.dump(report, writer, indent=2, ensure_ascii=False, sort_keys=True)
    print(json.dumps(report["counts"]))
