"""Join independently reconstructed commands, deferred uses and later readers.

Only a verified dispatch can be a paid application.  A scheduling comparison
is reported separately from the cause of a difference across native launches.
"""
from collections import Counter, defaultdict

from scripts.v20_target_audit import require
from scripts.v21_scoped_claims import adjudicate, digest


def control_lineage(audit, inventory, priority, receipts):
    order = {r["event"]: i for i, r in enumerate(receipts)}
    commands = {r["event"]: r for r in inventory.rows}
    ordinary = {r["event"]: i for i, r in enumerate(inventory.rows, 1)}
    resets = {r["event"]: r for r in inventory.resets}
    require(len(audit.observations) == len(commands) and len(order) == len(receipts) == len(commands) + len(resets)
            and len(commands) == len(inventory.rows) == len(audit.receipts)
            and len(resets) == len(inventory.resets) and set(order) == commands.keys() | resets.keys(),
            "Unmatched application receipt inventory")
    require([e for e in order if e in commands] == list(commands), "Reordered control receipts")
    require(all((commands.get(r["event"]) or resets[r["event"]])["command"] == r["command"] for r in receipts),
            "Substituted command at a confirmed root")
    first_multiple = None
    windows = []
    for start in range(0, len(inventory.rows), 5):
        rows = inventory.rows[start:start+5]
        windows.append(dict(first=start+1, last=start+len(rows), roots=[r["root"] for r in rows],
                            tail=len(rows) < 5, services=sum(len(r["services"]) for r in rows),
                            unchecked=sum(not s["verified"] for r in rows for s in r["services"])))
        for r in rows:
            require(r["root"] == audit.observations[ordinary[r["event"]]-1]["root"]
                    and r["event"] == audit.observations[ordinary[r["event"]]-1]["event"]
                    and len(r["services"]) == audit.observations[ordinary[r["event"]]-1]["services"],
                    "Substituted service inventory")
            if first_multiple is None and len(r["services"]) > 1:
                first_multiple = {k: r[k] for k in ("event", "before", "action", "command", "root", "group",
                                                     "primary", "services")}

    def paid(ref):
        if ref in resets:
            return dict(resets[ref], reset=True)
        r = commands[ref]
        service, = [s for s in r["services"] if s["question"] == r["primary"]]
        return dict(event=ref, command=r["command"], root=r["root"], ordinary=ordinary[ref], before=r["before"],
                    action=r["action"], group=r["group"], primary=r["primary"], verified=service["verified"])

    openings, settlements, facts = {}, {}, {}
    for scope, group in audit.history.items():
        for uid, f in group.items():
            if f["purpose"] not in ("motion_return", "control", "motion_prediction"):
                continue
            require(uid == f["id"] and scope == f["scope"] and uid not in facts and f["event"] in order,
                    "Duplicate or foreign control fact")
            facts[uid] = f
            if f["outcome"] == "awaiting_successor":
                openings[uid] = f
            if prev := f.get("resolves"):
                require(prev not in settlements, "Double settlement of a control use")
                settlements[prev] = f
    require(settlements.keys() <= openings.keys(), "Unmatched successor proof")

    # One goal payment can settle several original edges along a continued
    # suffix. Index the effects once, without multiplying by the other roots.
    declared = {}
    requests = {}
    for ref, req in audit.pending_goals.items():
        for uid in req["edges"]:
            require(uid in openings and uid not in requests and openings[uid]["event"] == ref
                    and openings[uid]["reader"] == req["reader"] and openings[uid]["purpose"] == "control",
                    "Goal detached from its original reader")
            requests[uid] = req
    for payment in (*audit.goal_payments.values(), *audit.interruptions.values()):
        for group in payment["resolutions"]:
            for uid in group["affected"]:
                require(uid not in declared and uid in facts, "Repeated or absent goal resolution")
                fact = facts[uid]
                req = requests.get(fact.get("resolves"))
                require(req and payment["event"] == fact["event"] and req["id"] == group["request"]
                        and group["event"] == req["link"]["event"] and group["grant"] == req["grant"]
                        and group["reader"] == req["reader"] and group["scope"] == req["link"]["scope"],
                        "Successor targets another original goal or grant")
                declared[uid] = payment["id"]
    applications = defaultdict(list)
    repriced = defaultdict(list)
    seen = set()
    for r in priority.receipts:
        ref = r["event"]
        key = (ref, r["reader"], r["target"])
        require(key not in seen and ref in commands and r["primary"] == (commands[ref]["primary"] == r["reader"])
                and r["scope"] == digest(["control-service", r["reader"], r["target"]]),
                "Repeated or foreign priority reader")
        seen.add(key)
        for source in r["issued"]:
            prior = facts.get(source["id"])
            require(prior and prior["event"] == source["event"] and prior["purpose"] == "control"
                    and prior["reader"] == r["reader"] and prior["scope"] == r["scope"]
                    and prior["sequence"] == source["sequence"] and order[prior["event"]] < order[ref], "Wrong earlier control in a priority read")
            change = r.get("comparison") or {}
            original = audit.motion_applications.get(source["event"])
            same = bool(original and original["control"] == source["id"]
                        and original["scope"] == r["target"] and original["grant"] == r["payment"]["grant"]
                        and original["resolution"] == r["payment"]["resolution"]
                        and original["request"] == r["payment"]["request"])
            require(not r["withheld"] or same, "Priority mask applied to another payment")
            use = {}
            if original and original["control"] == source["id"] and original.get("supports"):
                paths = original["supports"]
                active = source["available"]
                from scripts.v21_motion_applications import valid_motion_supports
                require(valid_motion_supports(original)
                        and active == [key for key in paths if key in active]
                        and bool(active) == source["retained"] and source["read"] == (active[0] if active else None),
                        "Detached replacement control proof")
                use = dict(available=active, read=source["read"],
                           replaced=bool(active and active[0] != paths[0]))
            else:
                require("available" not in source and "read" not in source, "Unissued control proof")
            repriced[source["id"]].append(dict(dispatch=paid(ref), same_payment=same, retained=source["retained"],
                withheld=r["withheld"], primary=r["primary"], changed_candidates=change.get("changed_candidates"),
                changed_reader=change.get("changed_reader"), changed_command=change.get("changed_command"), **use))

    for ref, a in audit.motion_applications.items():
        uid = a["request"]
        origin = openings.get(uid)
        settled = settlements.get(uid)
        control = facts.get(a["control"])
        require(origin and settled and origin["purpose"] == "motion_return"
                and origin["proof"] == a["grant"] and settled["id"] == a["resolution"]
                and a["scope"] == audit.motion_requests[origin["event"]]["authority"]
                and control and control["scope"] == digest(["control-service", a["question"], a["scope"]])
                and control["proof"] == digest([a["grant"], commands[ref]["root"], a["question"]])
                and settled["eligible"] and settled["outcome"] == "supported"
                and order[settled["event"]] < order[ref] and commands[ref]["before"] == a["before_ref"]
                and control["event"] == a["event"] == ref and control["purpose"] == "control"
                and control["reader"] == a["question"] == commands[ref]["primary"]
                and control["outcome"] == a["control_outcome"] and control["eligible"] == a["control_eligible"],
                "Applied an unpaid or substituted control")
        predictions = []
        readings = [*a["results"], a["repaint"]] if "repaint" in a else a["results"]
        for result in readings:
            fact = facts.get(result["id"])
            require(fact and fact["purpose"] == "motion_prediction" and fact["reader"] == result["method"]
                    and fact["scope"] == result["scope"] and fact["event"] == ref
                    and fact["eligible"] == result["eligible"] and fact["outcome"] == result["status"],
                    "Foreign applied prediction result")
            predictions.append(dict(result, selected=a["selected"] == fact["id"]))
        require(len({f["id"] for f in predictions}) == len(predictions) == 2 + ("repaint" in a)
                and ("repaint" not in a or not predictions[-1]["selected"])
                and sum(r["selected"] for r in predictions) == int(a["selected"] is not None),
                "Unmatched selected prediction")
        dispatch = paid(ref)
        verified = all(paid(e).get("verified") for e in (origin["event"], settled["event"], ref))
        support = dict(disjoint=a["disjoint"], supports=a["supports"]) if "repaint" in a else {}
        applications[uid].append(dict(dispatch=dispatch, verified=verified, control=control["id"], outcome=control["outcome"],
            eligible=control["eligible"], retained=control["id"] not in audit.removed, predictions=predictions,
            input=a["input"], expected=a["expected"], observed=a["observed"], actual=a["actual"],
            subsequent_priority_reads=repriced[control["id"]], **support))

    first_read = {}
    for reading in audit.consumption:
        for source in reading["sources"]:
            if source in facts and "resolves" in facts[source] and source not in first_read:
                require(order[facts[source]["event"]] < order[reading["event"]]
                        and facts[source]["scope"] == reading["scope"], "Inverted successor consumption")
                first_read[source] = dict(dispatch=paid(reading["event"]), status=reading["status"], reuse=reading["reuse"])
    rows = []
    current = {}
    for uid, f in sorted(openings.items(), key=lambda pair: (order[pair[1]["event"]], pair[0])):
        ref, scope = f["event"], f["scope"]
        terminal = settlements.get(uid)
        payment = None
        grant = None
        if f["purpose"] == "motion_return":
            req = audit.motion_requests.get(ref)
            raw = audit.motion_paid.get(ref)
            require(req and req["id"] == uid and req["grant"] == f["proof"] and req["reader"] == f["reader"]
                    and req["scope"] == scope and req["root"] == commands[ref]["root"]
                    and bool(terminal) == bool(raw), "Lost motion request or payment")
            require(req["reader"] == commands[ref]["primary"], "Motion grant did not serve the primary question")
            grant = req["grant"]
            if terminal:
                require(raw["id"] == terminal["id"] and raw["request"] == uid and raw["grant"] == grant
                        and raw["authority"] == req["authority"] and raw["scope"] == scope
                        and raw["outcome"] == terminal["outcome"] and raw["independent"] == terminal["eligible"]
                        and raw["previous"] == ref and raw["event"] == terminal["event"]
                        and order[terminal["event"]] == order[ref]+1, "Wrong motion successor")
                payment = raw["id"]
        elif uid in requests:
            grant = requests[uid]["grant"]
            if terminal:
                require(terminal["id"] in declared, "Missing issued goal resolution")
                payment = declared[terminal["id"]]
        resolution = None
        if terminal:
            require(order[terminal["event"]] > order[ref], "Reversed control obligation")
            resolution = dict(dispatch=paid(terminal["event"]), fact=terminal["id"], payment=payment,
                              result=terminal["outcome"], eligible=terminal["eligible"],
                              first_scoped_read=first_read.get(terminal["id"]))
        pair = [f, terminal] if terminal else [f]
        original = adjudicate([f])["judgment"]["status"]
        joined = adjudicate(pair)["judgment"]["status"]
        if scope not in current:
            current[scope] = adjudicate([v for k, v in audit.history[scope].items() if k not in audit.removed
                                        and v.get("resolves") not in audit.removed])["judgment"]["status"]
        rows.append(dict(dispatch=paid(ref), edge=uid, grant=grant, reader=f["reader"], purpose=f["purpose"],
                         scope=scope, original=original, resolution=resolution, edge_status=joined,
                         currently_retained=not any(r["id"] in audit.removed for r in pair),
                         current_scope_status=current[scope], applications=applications[uid]))
    return dict(version=1, ordinary=len(commands), resets=len(resets), windows=windows,
                first_multiple=first_multiple, services=sum(w["services"] for w in windows),
                distinct_requests=len({r["dispatch"]["event"] for r in rows}), uses=len(rows),
                results=dict(Counter(r["resolution"]["result"] if r["resolution"] else "pending" for r in rows)),
                applications=sum(len(r["applications"]) for r in rows),
                verified_applications=sum(a["verified"] for r in rows for a in r["applications"]), rows=rows)
