"""Prospectively freeze a pure method's complete supported menu on one closed prefix.

Use the issuing build's scripts and native API. No command is sent unless
that exact new proposal has already been checked independently. A method
cannot be paid by another arm, its original group or a later SDK retry.
"""
import argparse
from collections import Counter
from copy import deepcopy
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median_low

import numpy as np

from scripts.v22_operational import action, digest, require


def candidates(menu, target, available):
    require(available and all(1 <= n <= 5 for n in available) and len(available) == len(set(available)),
            "an admitted click set or isolated action would need a different diagnostic")
    require([r["command"] for r in menu] == [[n, -1, -1] for n in sorted(available)], "incomplete action menu")
    for row in menu:
        require(len(row["calls"]) <= 1 and all(c["id"] == target and c["purpose"] == "aggregate"
                and len(c["members"]) == 1 and c["generation"] > 1 for c in row["calls"]),
                "not a unique generated count")
    return [r for r in menu if r["calls"]]


def obligation(call, source, cap, event, group):
    if (not group or group in source["groups"] or event in source["events"]
            or set(source["teaching"]) & {event, group} or cap["status"] != "settled"):
        return "unknown", None
    value = cap["values"]["totals"][call["members"][0]-1]
    return ("supported" if value == call["expected"] else "refuted"), value


def comparison(expected, actual, controls):
    if actual is None:
        return dict(absolute=None, avoided={})
    loss = abs(expected-actual)
    return dict(absolute=loss, avoided={k: abs(x-actual)-loss for k, x in controls.items() if x is not None})


def original(public, game, *, controls=False):
    from scripts.v22_finite_capabilities import FiniteAudit
    from scripts.v22_forks import timeline
    from scripts.v22_generated_methods import MethodReview, review_method_payment
    from scripts.v22_generated_reads import GeneratedReadAudit
    rows = timeline(public, game)
    from scripts.v22_phase_contract import public_reader_contracts
    strict, projected, available = public_reader_contracts(public)
    methods, finite = MethodReview(), FiniteAudit()
    readers = GeneratedReadAudit(strict_regions=strict, strict_projection=projected, strict_availability=available)
    witnesses, known, groups = [], [], {}
    if controls:
        from tests.bench.v22_method_chains import History
        old, later = History(1), History(4)
        methods = old.ledger
    for i, h in enumerate(rows[1:], 1):
        prior, data = rows[i-1]["response"], h["response"]
        event = json.loads((public/"events"/(h["event"]+".json")).read_bytes())
        key = h["command"]+".json"
        ticket = (public/"decisions"/key).read_bytes()
        raw = (public/"checks"/key).read_bytes()
        seal = json.loads((public/"learning"/"paid-checks"/key).read_bytes())
        require(sha256(ticket).hexdigest() == h["decision"] == seal["decision"]
                and sha256(raw).hexdigest() == seal["check"]
                and event["event_id"] == seal["event"] and event["before_ref"] == seal["before"]
                and event["response_blob"] == seal["response"] and h["command"] == seal["command"],
                "changed paid prefix")
        d, check = json.loads(ticket), json.loads(raw)
        readers.verify(event, d, check, prior, data, "continuous")
        paid = finite.verify(event, d, check, prior, data, "continuous", readers.predictions)
        group = check["generated_methods"]["group"]
        if controls:
            args = (event["sequence"], event["before_ref"], event["event_id"], group, list(h["action"]),
                    prior["frame"][-1], data["frame"], True, d, check)
            old.observe(args, d["generated_methods"], check["generated_methods"])
            for probe in later.ledger, later.direct, later.controls.neutral, later.controls.concrete:
                probe.simulate(*args)
        else:
            review_method_payment(methods, event, d, check, prior, data, h["action"], True)
        groups[h["event"]] = group
        if paid and paid["status"] == "settled" and group:
            known.append((group, list(h["action"]), paid["outcomes"]))
        witnesses.append(seal)
    if controls:
        return opponents(rows, old, later, readers, finite)
    return rows, methods, readers, finite, digest(witnesses), known, groups


def opponents(rows, old, later, readers, finite):
    from scripts.v22_method_clients import clients
    from tests.bench.v22_projection_limits import envelope
    before = rows[-1]["event"]
    frame = rows[-1]["response"]["frame"][-1]
    sequence = old.ledger.sequence+1
    alternatives = dict(v1=old.ledger, v1_direct=old.direct, v4=later.ledger, v4_direct=later.direct,
                        v4_neutral=later.controls.neutral, v4_immediate=later.controls.concrete)
    controls = []
    for n in sorted(rows[-1]["response"]["available_actions"]):
        cmd = [n, -1, -1]
        cap = surface_plan(readers, finite, frame, before, cmd, sequence)
        requests, profile = clients({"capability": cap}, before, cmd, frame)
        predictions = {}
        for label, state in alternatives.items():
            draft = state.forecast(sequence, before, cmd, frame, requests, profile)
            predictions[label] = [c for c in draft["calls"] if c["purpose"] == "aggregate"]
        ranges = [list(envelope(cap, [j])) for j in range(1, len(cap["proof"]["program"]["roots"])+1)]
        controls.append(dict(command=cmd, seal=cap["seal"], bounds=ranges, forecasts=predictions))
    return dict(prefix=digest(rows), menu=controls)


def surface_plan(readers, finite, prior, before, cmd, sequence):
    from scripts.v22_finite_capabilities import plan_for
    from scripts.v22_generated_reads import Prefix
    prefix = Prefix(readers.samples, np.asarray(prior, dtype=np.uint8), cmd)
    for sites, values in prefix.groups():
        q = prefix.projection(values, int(prefix.current[sites[0]-1]))
        if q:
            for pos in sites:
                prefix.plain[pos-1] = q["value"]
    pair = prefix.predictions()
    edits = [[[i, int(y)] for i, (x, y) in enumerate(zip(prefix.current, p, strict=True), 1) if x != y]
             for p in pair]
    reads = [s.before for s in readers.samples]+[before]
    balance = sum(finite.closed.get(r, 0) for r in reads)
    validated = dict(before=before, command=cmd, at=sequence, proof=finite.proof(), reads=reads, edits=edits,
                     balance=balance, selected=1 if balance > 0 else 2, plan=plan_for(pair, finite.paths))
    return dict(validated, seal=digest(validated))


def bounds(cap, port):
    """For the original finite interface, independent of the method's answer."""
    from scripts.v22_finite_capabilities import DOMAIN, adjudicate
    low = high = 0
    for g in cap["plan"]["groups"]:
        values = [adjudicate(*d)[port-1] if n in cap["proof"]["program"]["observed"] else 0
                  for n, d in enumerate(DOMAIN, 1) if list(d[:2]) == g["key"]]
        require(values and g["weights"] > 0, "unbound count groups")
        low += min(values)*g["weights"]
        high += max(values)*g["weights"]
    return low, high


def baselines(row, cap, prior, source, competitors):
    call, = row["calls"]
    port, = call["members"]
    low, high = bounds(cap, port)
    # A measurement in a repeated origin cannot count twice. The direct
    # command median uses only earlier, separately admitted measurements.
    history = {}
    for group, command, outputs in prior:
        if command == row["command"] and group not in source["groups"] and group not in source["teaching"]:
            history.setdefault(group, outputs[port-1])
    values = list(history.values())
    require(competitors["bounds"][port-1] == [low, high], "different independent count bounds")

    def clamp(v):
        return max(low, min(high, v))

    estimates = dict(lower=low, upper=high, projection=clamp(call["expected"]),
                     median=median_low(values) if values else None,
                     projected_median=clamp(median_low(values)) if values else None)
    for name, applications in competitors["forecasts"].items():
        matches = [v for v in applications if port in v["members"]]
        if name == "v1":
            require(matches == [call], "independent reproduction of generator failed")
        else:
            estimates[name] = matches[0]["expected"] if len(matches) == 1 else None
    return dict(bounds=[low, high], examples=history, estimates=estimates)


def pending(public, run):
    from tests.bench.check_effect_confirmation import (
        audit_rows, dispatch_confirmation_window, independent_observation, next_question,
    )
    records = []
    for path in sorted((public/"events").glob("*.json")):
        e = json.loads(path.read_bytes())
        d = public/"decisions"/(e["command_ref"]+".json")
        raw = (public/"blobs"/e["response_blob"]).read_bytes()
        require(sha256(raw).hexdigest() == e["response_blob"], "foreign source frame")
        records.append(dict(event=e, response=json.loads(raw), decision=json.loads(d.read_bytes()) if d.exists() else {}))
    policy = json.loads((run/"policy.json").read_bytes())
    require(policy["schema_version"] == 2 and __debug__, "need enabled confirmation checks")
    history = audit_rows(records, confirm_absence=policy["confirm_controlled_absence"], policy_version=2)
    group, = [g for g in history["groups"] if g["status"] == "pending"]
    start = len(records)-1-len(group["confirmations"])
    require(records[start]["event"]["event_id"] == group["origin"], "misbound pending history")
    window = dispatch_confirmation_window(records[start]["decision"], records[start-1]["response"],
                                          records[start]["response"])
    observed = [independent_observation(records[i-1]["response"], records[i]["response"], window)
                for i in range(start, len(records))]
    return dict(group=group["origin"], origin=group["origin"], ordinal=len(observed), action=group["action"],
                before_ref=records[-1]["event"]["event_id"], question=next_question(observed), mode="sequential")


def freeze(public, run, ledger):
    from scripts.v22_finite_capabilities import applications
    from scripts.v22_generated_reads import Prefix
    from scripts.v22_method_clients import clients
    rows, methods, readers, finite, evidence, known, groups = ledger
    with (run/"native.jsonl").open() as stream:
        preview = stream.readline()
    require(preview.endswith("\n"), "no complete signed menu from native replay")
    declaration = json.loads(preview)
    request = json.loads((run/"request").read_text())
    before, data, seq = rows[-1]["event"], rows[-1]["response"], methods.sequence+1
    frame = data["frame"][-1]
    target = request["reader"]
    item = methods.active[target]
    source = dict(events=item["events"], groups=item["groups"], teaching=sorted(item["teaching"]),
                  ports=item["ports"], binding=list(item["binding"]), method=item["method"])
    require(declaration["head"] == request["head"] and declaration["reader"] == target
            and declaration["steps"] == len(rows)-1 and declaration["sequence"] == seq
            and declaration["before"] == before and source == declaration["source"]
            and declaration["head"] != declaration["resumed"], "misbound source or checkpoint")
    root = (run/"head.json").read_bytes()
    require(sha256(root).hexdigest() == request["head"] and json.loads(root)["parent"] == declaration["resumed"],
            "skipped a settled parent")
    confirmation = declaration["confirmation"]
    require(pending(public, run) == confirmation, "incorrect outstanding repeat")
    require(confirmation and confirmation["group"] == confirmation["origin"] == groups[before]
            and confirmation["before_ref"] == before and list(action(confirmation["action"])) == list(rows[-1]["action"])
            and confirmation["mode"] == "sequential", "unverified confirmation continuation")
    supported = candidates(declaration["menu"], target, data["available_actions"])
    controls = []
    rivals = json.loads((run/"controls.json").read_bytes())
    require(rivals["prefix"] == digest(rows), "counterfactuals crossed a prefix")
    for row, opponent in zip(declaration["menu"], rivals["menu"], strict=True):
        cmd = row["command"]
        cap = surface_plan(readers, finite, frame, before, cmd, seq)
        requests, profile = clients({"capability": cap}, before, cmd, frame)
        forecast = methods.forecast(seq, before, cmd, frame, requests, profile)
        require(row["seal"] == cap["seal"] and row["calls"] == [c for c in forecast["calls"] if c["id"] == target],
                "altered menu, computation or matching client")
        require(opponent["command"] == cmd and opponent["seal"] == cap["seal"], "counterfactuals changed arms")
        if row["calls"]:
            controls.append(baselines(row, cap, known, source, opponent))
    for d, row in zip(declaration["choices"], supported, strict=True):
        cmd = row["command"]
        require(row["seal"] == d["capability"]["seal"] and d["before_ref"] == before
                and list(action(d["action"])) == cmd and applications(d) == d["scoped_uses"]["applications"],
                "changed eligible arm")
        same = d["action"] == confirmation["action"]
        require(d.get("repeat_confirmation") == (confirmation if same else None), "lost confirmation")
        cache = d["generated_reads"]
        pf = Prefix(readers.samples, np.asarray(frame, dtype=np.uint8), cmd)
        pf.verify_rows(cache, Counter())
        require(cache["seal"] == digest({k: v for k, v in cache.items() if k != "seal"})
                and cache["reads"] == d["capability"]["reads"], "foreign perception")
        requests, profile = clients(d, before, cmd, frame)
        expected = methods.forecast(seq, before, cmd, frame, requests, profile)
        require(expected == d["generated_methods"], "different actual method request")
    require(controls, "no matching extension in this prefix")
    return dict(declaration=declaration, opponents=digest(rivals), controls=controls, evidence=evidence, prefix=digest(rows),
                native=sha256((run/"native.jl").read_bytes()).hexdigest(),
                commands=[r["command"] for r in supported], authority="separate_sdk_diagnostic")


def evidence(run, history, game, manifest, bundle=None):
    from contextlib import nullcontext
    from scripts.v21_collect import plan, save
    from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm
    from tests.bench.v21_quotient_live import verify_bundle
    folder = run/"physical"
    if bundle:
        games, _ = plan()
        verify_bundle(bundle, games)
        require(game in games, "unknown public episode")
        folder.mkdir()
        save(folder/"commit.json", manifest)
    require(read(folder/"commit.json") == manifest, "changed prior decisions")
    seal = file_digest(folder/"commit.json")
    identities, records = set(), []
    with (official(bundle, folder) if bundle else nullcontext(None)) as endpoint:
        for i, cmd in enumerate(manifest["commands"]):
            d = manifest["declaration"]["choices"][i]
            wire = folder/f"arm-{i}.jsonl.gz"
            if endpoint:
                capture_arm(endpoint, game, history, cmd, wire, seal)
            arm, answer = read_arm(game, history, cmd, wire, seal)
            require(arm["status"] == "aligned" and arm["verified"] == len(history)
                    and file_digest(folder/"commit.json") == seal, "diverged or changed prefix")
            for k in ("guid", "card"):
                require(arm[k] and arm[k] not in identities, "repeated scorecard or GUID")
                identities.add(arm[k])
            with gzip.open(wire) as stream:
                lines = stream.readlines()
            request, reply = (json.loads(s) for s in lines[-4:-2])
            uid = "sdk-revision/"+digest([seal, arm["guid"], reply["sha256"]])
            event = dict(before_ref=history[-1]["event"], event_id=uid, action=d["action"],
                         response_blob=reply["sha256"], sequence=manifest["declaration"]["sequence"],
                         completion="confirmed", dispatch=dict(decision_sha256=digest(d), seal=seal))
            records.append(dict(raw=reply["body"], guid=arm["guid"], event=event, arm=arm, answer=answer))
            require(request["seal"] == seal, "lost request binding")
    payload = [{k: r[k] for k in ("raw", "guid", "event")} for r in records]
    return records, payload


def scope(frame, data, cache):
    observed = np.asarray(data["frame"], dtype=np.uint8)
    base = np.asarray(frame, dtype=np.uint8)
    final = observed[-1]
    predicted = base.copy()
    target = np.zeros_like(base, dtype=bool)
    groups = []
    for r in cache["rows"]:
        if r["status"] != "known":
            continue
        sites = np.asarray(r["sites"])-1
        expected = r["value"]
        predicted.flat[sites] = expected
        if expected == r["prior"]:
            continue
        target.flat[sites] = True
        hits = int(np.count_nonzero(final.flat[sites] == expected))
        groups.append(dict(id=r["id"], n=len(sites), hits=hits, complete=hits == len(sites)))
    outside = (final != base) & ~target
    visits = (observed != base) & ~target
    return dict(groups=groups, requested=int(target.sum()), complete=sum(g["complete"] for g in groups),
                errors=int((final != predicted).sum()), outside=int(outside.sum()), visits=int(visits.sum()),
                transient=int((visits.any(axis=0) & ~outside).sum()), explicitly_protected=0)


def common_scope(before, plans, records):
    """Use each precommitted nonempty effect domain across every aligned arm."""
    require(len(records) == len(plans), "incomplete physical arms")
    endpoints = [np.asarray(r["answer"]["frame"][-1]) for r in records]
    queries = []
    for i, d in enumerate(plans):
        answers = [scope(before, r["answer"], d["generated_reads"]) for r in records]
        if answers[i]["requested"]:
            queries.append(dict(owner=i, answers=answers))
    differences = [dict(left=j, right=i, sites=int((f != endpoints[j]).sum()))
                   for i, f in enumerate(endpoints) for j in range(i)]
    return dict(queries=queries, endpoint_difference=differences)


def correction(old, new, use, event):
    """A fresh port is useful here only when removing it restores the actual collision."""
    keys, columns = old["ports"], new["ports"]
    require(columns[:len(keys)] == keys and len(columns) == len(keys)+1 and len(set(columns)) == len(columns)
            and new["rows"][:-1] == old["rows"] and new["target"][:-1] == old["target"]
            and new["events"] == old["events"]+[event] and new["target"][-1] == use["actual"]
            and use["actual"] != use["expected"], "unbound correction")

    def project(row, ports):
        return [row[0], *(row[i] for i in ports)]

    fresh = new["rows"][-1]
    aliases = []
    table = {}
    for ref, row, target in zip(new["events"], new["rows"], new["target"], strict=True):
        if ref != event and project(row, keys) == project(fresh, keys):
            require(target == use["expected"], "different old collision")
            aliases.append(ref)
        choice = tuple(project(row, columns))
        require(-1 not in choice and table.setdefault(choice, target) == target, "unresolved collision")
    require(aliases, "new port added without a counterexample")
    return dict(old_aliases=aliases, previous=keys, extra=columns[len(keys):],
                entries=[dict(inputs=k, answer=v) for k, v in table.items()], later_use=None)


def violations(plan, payment, reader):
    """Tamper with one proof link at a time, leaving the two sealed physical records untouched."""
    calls = plan["generated_methods"]["calls"]
    index, = [i for i, c in enumerate(calls) if c["id"] == reader]
    check = payment["check"]
    ticket = check["generated_methods"]
    use, = [i for i, c in enumerate(ticket["uses"]) if c["id"] == reader]
    paths = [
        ("expected", ("generated_methods", "calls", index, "expected"), -1),
        ("group", ("check", "generated_methods", "group"), "other"),
        ("payout", ("check", "generated_methods", "uses", use, "actual"), -1),
        ("same_question", ("check", "capability", "definition"), "other"),
        ("port", ("check", "capability", "values", "totals", 0), -1),
        ("recipient", ("check", "scoped_settlement", "applications", 0, "use"), "other"),
        ("command", ("check", "generated_reads", "source"), "other"),
        ("receipt", ("event", "event_id"), "other"),
    ]
    if "repeat_confirmation" in plan:
        paths.append(("skip_repetition", ("repeat_confirmation", "group"), "other"))
    if ticket["withdrawn"]:
        paths.append(("withdrawal", ("check", "generated_methods", "withdrawn"), []))
    if ticket["repairs"]:
        paths.append(("successor", ("check", "generated_methods", "repairs"), []))
    for label, path, value in paths:
        d, p = deepcopy(plan), deepcopy(payment)
        node = p if path[0] in ("event", "check") else d
        for part in path[:-1]:
            node = node[part]
        require(node[path[-1]] != value, "inert tamper")
        node[path[-1]] = value
        yield label, d, p


def audit(run, ledger, manifest, records, *, details=False, attack=False):
    from scripts.v22_generated_methods import review_method_payment
    rows, methods, readers, finite = ledger[:4]
    prior = rows[-1]["response"]
    decl = manifest["declaration"]
    with (run/"native.jsonl").open() as stream:
        require(json.loads(next(stream)) == decl, "changed native proposal")
        payments = [json.loads(raw) for raw in stream]
    result, repaired, denied = [], [], []

    def check_one(row, d, payment):
        cmd = list(action(d["action"]))
        event, data, check = row["event"], row["answer"], payment["check"]
        require(payment["event"] == event and payment["boundary"] == "continuous", "unbound payment")
        independent = deepcopy(readers)
        independent.verify(event, d, check, prior, data, "continuous")
        paid = deepcopy(finite).verify(event, d, check, prior, data, "continuous", independent.predictions)
        after = deepcopy(methods)
        review_method_payment(after, event, d, check, prior, data, cmd, True)
        group = payment["group"]
        require(group == check["generated_methods"]["group"] and
                (group is None or payment["confirmation"]["group"] == group), "altered confirmation group")
        call, = [c for c in d["generated_methods"]["calls"] if c["id"] == decl["reader"]]
        item, = [u for u in check["generated_methods"]["uses"] if u["id"] == call["id"]]
        status, observed = obligation(call, decl["source"], check["capability"], event["event_id"], group)
        require((status, observed) == (item["status"], item["actual"]), "ineligible method use")
        return item, paid, after

    for row, control, d, payment in zip(records, manifest["controls"], decl["choices"], payments, strict=True):
        event, data, check = row["event"], row["answer"], payment["check"]
        cmd = list(action(d["action"]))
        item, paid, after = check_one(row, d, payment)
        if attack:
            for label, spoofed, altered in violations(d, payment, decl["reader"]):
                try:
                    check_one(row, spoofed, altered)
                except ValueError:
                    denied.append(dict(command=cmd, label=label))
                else:
                    raise ValueError("accepted incorrect " + label)
        group = payment["group"]
        loss = comparison(item["expected"], item["actual"], control["estimates"])
        charged = check["generated_methods"]
        result.append(dict(arm=row["arm"], group=group, command=cmd, progress=data["levels_completed"]
                           - prior["levels_completed"], scope=scope(prior["frame"][-1], data, d["generated_reads"]),
                           capability=paid, use=item, loss=loss, controls=control,
                           withdrawn=[v for v in charged["withdrawn"] if v["id"] == item["id"]],
                           successors=[v for v in charged["repairs"] if v.get("failure") and
                                       v["failure"]["parent"] == methods.active[item["id"]]["definition"]]))
        if details and item["status"] == "refuted":
            old = methods.active[item["id"]]
            if len(old["members"]) == len(item["members"]):
                require(item["id"] not in after.active, "refuted reader remained active")
            for child in result[-1]["successors"]:
                newer = after.active[child["id"]]
                if newer["events"] == old["events"]+[event["event_id"]] and newer["purpose"] == old["purpose"]:
                    info = correction(old, newer, item, event["event_id"])
                    repaired.append(dict(info, successor=child["id"], event=event["event_id"]))
    report = dict(authorization=manifest["authority"], prefix=manifest["prefix"], original_credits=0,
                  head=decl["head"], resumed=decl["resumed"], results=result)
    if details:
        report.update(corrections=repaired, common=common_scope(prior["frame"][-1], decl["choices"], records))
    if attack:
        report.update(denied=denied)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("inspect", "collect", "review", "controls", "study", "attack"))
    parser.add_argument("run", type=Path)
    parser.add_argument("public", type=Path)
    parser.add_argument("game")
    parser.add_argument("--bundle", type=Path)
    args = parser.parse_args()
    if args.mode == "controls":
        print(json.dumps(original(args.public, args.game, controls=True), sort_keys=True))
        raise SystemExit
    ledger = original(args.public, args.game)
    manifest = freeze(args.public, args.run, ledger)
    if args.mode == "inspect":
        print(json.dumps(manifest, sort_keys=True))
    else:
        require((args.mode == "collect") == bool(args.bundle), "supply a bundle only for a new collection")
        receipts, payload = evidence(args.run, ledger[0], args.game, manifest, args.bundle)
        if args.mode == "collect":
            print(json.dumps(payload, sort_keys=True))
        else:
            report = audit(args.run, ledger, manifest, receipts, details=args.mode != "review",
                           attack=args.mode == "attack")
            print(json.dumps(report, sort_keys=True))
