"""Independent public-frame audit of an applied, previously paid control."""

from hashlib import sha256

from scripts.v14_effect_alternatives import outside_confirmation_sources, source_group
from scripts.v19_spatial_replication import spatial_replication
from scripts.v21_control_paths import spatial_replication_basis
from scripts.v21_metered_motion import description, motion_scene, reading, transition
from scripts.v21_motion_experiments import require
from scripts.v21_scoped_claims import adjudicate, digest
from tests.bench import measurement_audit as meter


def pixels(frame):
    return sha256(bytes(value for column in zip(*frame, strict=True) for value in column)).hexdigest()


def render(frame, motion, value):
    b, f, box = description(motion)
    bars = meter.stripes(box)
    for n, cells in enumerate(reversed(bars) if b["from_end"] else bars):
        for x, y in cells:
            frame[y][x] = f["fill"] if n < value else b["blank"]
    require(reading(frame, motion) == value, "applied forecast lost a strip")


def member_route(frame, target, forecast, before, action, groups):
    """Re-evaluate the learned split over the connected component on the raw grid."""
    from scripts.v21_member_concepts import evaluate, parent
    from tests.bench.v14_numeric_process import components

    if not forecast:
        return None
    require(forecast["before"] == before and forecast["action"] == action, "Foreign motion member question")
    studies = {s["definition"]: s for s in forecast.get("reopenings", ()) if "reuse" in s and s["status"] == "reopened"}
    if not studies:
        return None
    m = target["meter_motion"]
    binding, face, box = description(m)
    value = reading(frame, m)
    if value is None or value <= m["cost"]:
        return None
    bars = meter.stripes(box)
    if binding["from_end"]:
        bars.reverse()
    strip = {p for line in bars[:value] for p in line}
    expected = {p for line in bars[value-m["cost"]:value] for p in line}
    rows = [r for r in forecast["readings"] if r["parent"] == parent(strip, len(frame[0]))]
    if len(rows) != 1 or len(rows[0]["proofs"]) != 1:
        return None
    row, = rows
    proof, = row["proofs"]
    model = row["model"]
    study = studies.get(proof["definition"])
    if (not study or "revision" not in proof or model["ink"] != face["fill"] or model["target"] != binding["blank"]
            or len(strip) != row["partition"]["size"]):
        return None
    require(digest(study) == proof["revision"], "Changed source for motion member")
    result, choices = evaluate(frame, components(frame), [dict(proof, model=model)], set(), before, action,
                               forecast["domain"])
    require(digest(result["readings"]) == digest([row]), "Motion member differs from the component")
    cells, split = choices[row["reader"]]
    if set(cells) != strip or split != expected:
        return None
    evidence = {study["reuse"]["method"]}
    origins = {}
    for pair in study["sources"] + study["failures"]:
        for ref, group in zip((pair["before"], pair["event"]), pair["groups"], strict=True):
            if group is None:
                return None
            require(source_group(groups, ref) == group == origins.setdefault(ref, group), "Changed motion member group")
        evidence.update((pair["id"], "member-area/" + pair["event"]))
    return dict(reader=row["reader"], definition=proof["definition"], revision=proof["revision"],
                method=study["reuse"]["method"], changes=[list(p) for p in sorted(split)], ink=model["target"],
                sources=sorted(origins), evidence=sorted(evidence), origins=[origins[k] for k in sorted(origins)],
                translated=len(split) + 2*len(target["role"]), repainted=box[2]*box[3])


def transported(raw, target, delta, debit, *, member=None):
    """Translate the public mover over the current landing color, then debit the strip."""
    motion, role = target["meter_motion"], target["role"]
    start = target["binding"]["point"]
    end = [x+d for x, d in zip(start, delta, strict=True)]
    frame = [line.copy() for line in raw["frame"][-1]]
    data = transition(role, start, end, motion, raw, raw)
    require(data and not data["complete"] and debit == motion["cost"], "inconsistent motion debit")
    floor, = {frame[end[1]+j][end[0]+i] for i, j, _ in role}
    for i, j, ink in role:
        frame[start[1]+j][start[0]+i] = floor
        frame[end[1]+j][end[0]+i] = ink
    if member is None:
        render(frame, motion, data["input"] - debit)
    else:
        for x, y in member["changes"]:
            frame[y][x] = member["ink"]
    require(transition(role, start, end, motion, raw, dict(raw, frame=[frame]))["complete"],
            "unverifiable displacement")
    return frame


def method_read(audit, scope, cutoff):
    rows = [v for k, v in audit.history.get(scope, {}).items() if k not in audit.removed and v["sequence"] <= cutoff]
    if not rows:
        return dict(status="new", groups=0, history=None)
    require(all(r["scope"] == scope and r["purpose"] == "motion_prediction" for r in rows), "foreign motion scope")
    result = adjudicate(rows)["judgment"]
    return dict(status=result["status"], groups=len(result["support"]), history=digest(result))


def forecasts(audit, use, groups, receipt, *, members=None, repaint=False):
    from scripts.v14_public_validation import spatial_role_binding
    d, grant, payment = use["definition"], use["grant"], use["return_receipt"]
    t, context = d["target"], d["context"]
    m, role = t["meter_motion"], t["role"]
    _, current = receipt(use["before_ref"])
    value = reading(current["frame"][-1], m)
    start, finish = t["binding"]["point"], t["destination"]
    basis = spatial_replication_basis(use, receipt)
    proof = spatial_replication(dict(use, training=basis), receipt) if basis else None
    require(use["participation"] == "dispatch" and grant and payment["grant"] == grant["id"]
            and payment["previous"] == grant["event"] and use["scope"] == grant["scope"]
            and use["replication_basis"] == basis and proof and proof == use["replication"]
            and grant["event"] in proof["witnesses"], "missing original, complete motion proof")

    def pair(ref):
        event, after = receipt(ref)
        pre = event["before_ref"]
        _, before = receipt(pre)
        a, b = before["frame"][-1], after["frame"][-1]
        x, y = (spatial_role_binding(f, [role])[1]["point"] for f in (a, b))
        require(event["action"] == d["action"] and transition(role, x, y, m, before, after)["complete"],
                "substituted a source of the public displacement")
        return dict(sources=[pre, ref], origins=[source_group(groups, k) for k in (pre, ref)],
                    to=y, debit=reading(a, m)-reading(b, m), **{"from": x})

    same = pair(grant["event"])
    require(same["from"] == start and same["to"] == finish
            and motion_scene(receipt(same["sources"][0])[1], m) == context["scene"] == motion_scene(current, m),
            "applied the historical scene at a different binding")
    away, separate = None, False
    for ref in reversed(proof["witnesses"]):
        if ref == grant["event"]:
            continue
        other = pair(ref)
        if other["from"] == start:
            continue
        away = away or other
        origins = same["origins"] + other["origins"]
        if None not in origins and len(set(origins)) == 4:
            away, separate = other, True
            break
    require(away, "missing the displaced example")
    b = m["binding"]
    common = sorted({b["face"]["source"], b["calibrated_at"], use["before_ref"]})
    route = member_route(current["frame"][-1], t, members, use["before_ref"], d["action"], groups)
    raw_separate = separate
    if route:
        separate = separate and set(same["origins"]).isdisjoint(route["origins"])
    rows = []
    for method, sample in (("same_site", same), ("displacement", away)):
        delta = [y-x for x, y in zip(sample["from"], sample["to"], strict=True)]
        require(delta == proof["delta"] and sample["debit"] == m["cost"], "changed the measured motion")
        if method == "same_site":
            raw = receipt(sample["sources"][1])[1]
            candidate = [line.copy() for line in raw["frame"][-1]]
            render(candidate, m, value-sample["debit"])
        else:
            candidate = transported(current, t, delta, sample["debit"], member=route)
        specific = route if method == "displacement" else None
        scope = digest(["metered-frame", method, use["scope"]] + ([specific["definition"]] if specific else []))
        row = dict(sample, method=method, scope=scope, prediction=pixels(candidate))
        if specific:
            row["member"] = specific
        rows.append(dict(row, proof=digest([common, row, value]), prior=method_read(audit, scope, use["cutoff"])))
    require(rows[0]["prediction"] == rows[1]["prediction"], "competing forecasts disagree")
    ready = [r for r in rows if r["prior"]["status"] in {"new", "supported"}]
    def priority(row):
        if route is None:
            return row["prior"]["groups"], 0
        return row["prior"]["groups"], -route["translated" if "member" in row else "repainted"]

    best = max(ready, key=priority)["method"] if ready else None
    packet = dict(version=1, question=use["question"], scope=use["scope"], before_ref=use["before_ref"],
                  grant=grant["id"], payment=payment, common=common, input=value, expected=value-m["cost"],
                  separate=separate, rows=rows, preferred=best)
    if repaint and raw_separate and not separate and len(ready) == 2:
        # No use of the member split, the paid successor or its digest.
        frame = transported(current, t, proof["delta"], away["debit"])
        scope = digest(["metered-frame", "displacement", use["scope"]])
        independent = dict(away, method="displacement", scope=scope, prediction=pixels(frame))
        require(independent["prediction"] == rows[1]["prediction"], "Unassisted motion projection disagrees")
        packet["repaint"] = dict(independent, proof=digest([common, independent, value]),
                                 prior=method_read(audit, scope, use["cutoff"]))
    return packet


def reconstruct(audit, decision, event, root, groups, facts, frames, receipt, enabled):
    from scripts.v14_public_validation import transition_condition_continuous

    applications = []
    for contract in decision.get("question_contracts", ()):
        use = contract.get("control_use")
        if not use:
            continue
        needed = enabled and "return_receipt" in use and use["participation"] == "dispatch"
        require(("application" in use) == needed, "unpaid or missing primary application")
        if needed:
            applications.append(use)
    if not applications:
        return {}
    use, = applications
    ref, q = event["event_id"], use["question"]
    before, after = frames
    payment = use["return_receipt"]
    paid = audit.motion_paid.get(payment["previous"])
    require(paid and paid["outcome"] == "supported" and paid["independent"] is True
            and paid["id"] == payment["resolution"] and paid["request"] == payment["request"]
            and paid["scope"] == payment["scope"] and paid["event"] == payment["event"]
            and use["grant"]["id"] == paid["grant"] and paid["authority"] == use["scope"]
            and event["before_ref"] == use["before_ref"] and event["action"] == use["definition"]["action"]
            and decision["task_arbitration"]["choice"]["question"] == q,
            "applied another reader's return authorization")
    members = decision.get("member_forecast") if decision.get("unclaimed_version", 0) >= 8 else None
    a = forecasts(audit, use, groups, receipt, members=members, repaint=enabled == 3)
    require(digest(a) == digest(use["application"]), "missing or substituted motion application")
    scope = digest(["control-service", q, use["scope"]])
    proof = digest([a["grant"], root, q])
    key = "scoped-fact/" + digest([ref, digest([proof, scope])])
    service, = [r for r in facts if r["purpose"] == "control" and r["reader"] == q and r["scope"] == scope]
    require(service["proof"] == proof and service["id"] == key and service["event"] == ref,
            "application without a settled control")
    end = after["frame"][-1]
    actual = pixels(end)
    observed = reading(end, use["definition"]["target"]["meter_motion"])
    interrupted = not transition_condition_continuous(event, before, after) or after["state"] != "NOT_FINISHED"
    unread = len(after["frame"]) != 1 or observed is None
    stable = (sorted(before["available_actions"]) == sorted(after["available_actions"])
              and list(map(len, end)) == list(map(len, before["frame"][-1])))
    results = []
    selected = None
    forecasts_to_check = [*a["rows"], a["repaint"]] if "repaint" in a else a["rows"]
    for position, row in enumerate(forecasts_to_check):
        status = ("interrupted" if interrupted else "unread" if unread else
                  "supported" if stable and row["prediction"] == actual and observed == a["expected"] else "refuted")
        sources = set(a["common"]) | set(row["sources"]) | set(row.get("member", {}).get("sources", ()))
        ordinary = sorted(sources - {use["replication"]["boundary"]})
        eligible = status in ("supported", "refuted") and outside_confirmation_sources(groups, ref, ordinary)
        identifier = "scoped-fact/" + digest([ref, digest([root, q, row["scope"], row["proof"]])])
        facts.append(dict(id=identifier, event=ref, sequence=event["sequence"], scope=row["scope"],
                          proof=row["proof"], question=q, purpose="motion_prediction", reader=row["method"],
                          group=source_group(groups, ref), eligible=eligible, outcome=status))
        results.append(dict(id=identifier, method=row["method"], scope=row["scope"], status=status, eligible=eligible))
        if position < 2 and row["method"] == a["preferred"]:
            require(service["outcome"] != "supported" or status == "supported",
                    "control credited an incorrect pre-dispatch prediction")
            selected = identifier
    extra = {}
    if enabled >= 2:
        extra["supports"] = motion_supports(a, results, selected, service)
    if "repaint" in a:
        extra["repaint"] = results.pop()
        extra["disjoint"] = [results[0]["id"], extra["repaint"]["id"]] if extra["supports"] else []
    item = dict(question=q, scope=use["scope"], grant=a["grant"], request=payment["request"],
                resolution=payment["resolution"], before_ref=event["before_ref"], event=ref, control=key,
                control_outcome=service["outcome"], control_eligible=service["eligible"], input=a["input"],
                expected=a["expected"], observed=observed, actual=actual, separate=a["separate"],
                results=results, selected=selected, **extra)
    require(not item.get("supports") or valid_motion_supports(item), "Invalid support set")
    return dict(motion_application=item)


def valid_motion_supports(item):
    paths = item.get("supports", [])
    rows = item.get("results", [])
    if (not item.get("control_eligible") or item.get("control_outcome") != "supported" or len(rows) != 2
            or any(r["status"] != "supported" or not r["eligible"] for r in rows)
            or len(set(paths)) != len(paths) or item.get("selected") not in {r["id"] for r in rows}):
        return False
    x, y = rows
    first = item["selected"]
    other = y["id"] if first == x["id"] else x["id"]
    if "repaint" not in item:
        return item["separate"] and "disjoint" not in item and paths == [first, other]
    r = item["repaint"]
    return (not item["separate"] and r["status"] == "supported" and r["eligible"]
            and x["method"] == "same_site" and y["method"] == r["method"] == "displacement"
            and r["scope"] == digest(["metered-frame", "displacement", item["scope"]]) != y["scope"]
            and item.get("disjoint") == [x["id"], r["id"]] and paths == [first, r["id"], other])


def motion_supports(application, results, selected, service):
    """An additional proof does not create another adoption or shared permission."""
    if not (service["eligible"] and service["outcome"] == "supported" and selected):
        return []
    if "repaint" in application:
        x, y = application["rows"]
        row = application["repaint"]
        require(not application["separate"] and len(results) == 3 and "member" in y and "member" not in row
                and row["origins"] == y["origins"] and row["sources"] == y["sources"]
                and len(set(x["origins"] + row["origins"]) - {None}) == 4
                and not set(x["origins"]).isdisjoint(y["member"]["origins"]), "No independent calibrated pair")
        if (any(r["status"] != "supported" or not r["eligible"] for r in results)
                or any(r["prior"]["status"] not in ("new", "supported") for r in (x, y, row))):
            return []
        ids = [r["id"] for r in results]
        require(len(set(ids)) == 3 and selected in ids[:2], "Duplicate or substituted motion path")
        return [selected, ids[2], ids[int(selected == ids[0])]]
    if not application["separate"]:
        return []
    if (len(results) != 2 or any(r["status"] != "supported" or not r["eligible"] for r in results)
            or any(row["prior"]["status"] not in ("new", "supported") for row in application["rows"])):
        return []
    ids = {row["id"] for row in results}
    require(len(ids) == 2 and selected in ids, "An unbound or duplicated motion route")
    return [selected, (ids - {selected}).pop()]
