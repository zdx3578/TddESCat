"""Break authenticated causal links in memory and try surviving proofs.

This diagnostic never writes to a capture. Recompute each modified join,
including its own hash, to distinguish a lost proof from an alternative.
"""
from copy import deepcopy

from scripts.v22_operational import digest, require
from scripts.v22_paid_chain import inspect_rows, payment_evidence, reread, verify_path


def relevant(rows, path):
    focus = {path["source"]["step"], path["repaired_at"], path["later"]["step"]}
    if path.get("teacher"):
        focus.add(path["teacher"]["step"])
    for row in rows:
        if row["event"] in path["repair"]["events"] and (row.get("paid_chain") or {}).get("prediction"):
            focus.add(row["step"])
    return focus


def capture_parts(event, decision, check):
    names = ("generated_methods", "generated_route", "generated_reads", "capability")
    return (event, {k: decision[k] for k in names if k in decision},
            {k: check[k] for k in (*names, "scoped_settlement") if k in check})


def changed_role(decision):
    effect = decision["generated_route"]["offer"]["effect"]
    return next(row for row in decision["generated_reads"]["rows"] if row["id"] == effect["id"])


def correction(path, rows, raw):
    """A corrected reader is not evidence of a new generation of teachers."""
    use, repair = path["use"], path["repair"]
    if use["status"] != "refuted":
        return dict(status="no_refutation")
    event, decision, check = raw[path["later"]["step"]]
    item = check["generated_methods"]
    withdrawn = [r for r in item.get("withdrawn", ()) if r["id"] == use["id"] and
                 use["member"] in r["members"] and r["cause"] == "refutation"]
    if not withdrawn:
        return dict(status="no_linked_withdrawal")
    previous = next(r for r in raw[path["repaired_at"]][2]["generated_methods"]["repairs"]
                    if r["id"] == repair["id"])
    old = next(r for r in decision["generated_methods"]["calls"] if r["id"] == use["id"] and
               use["member"] in r["members"])
    result = dict(closed=any(w["closed"] for w in withdrawn), event=event["event_id"], reader=use["id"])
    for r in item["repairs"]:
        failure = r.get("failure")
        if not failure or r["origin"] != "correction" or r["purpose"] != "aggregate":
            continue
        if not (r.get("parent") == repair["method"] and use["member"] in r["members"]
                and failure["program"] == previous["program"] and failure["ports"] == repair["ports"]
                and failure["event"] == event["event_id"] and failure["expected"] == use["expected"]
                and failure["parent"] == previous.get("definition")):
            continue
        require(set(repair["events"]) | {event["event_id"]} <= set(r["events"]) and
                set(repair["ports"]) < set(r["ports"]), "unrelated correction")
        result.update(new=r["id"], prior_ports=repair["ports"], ports=r["ports"], support=r["events"],
                      generated_by=r.get("method"), generation=r["generation"])
        for row in rows[path["later"]["step"]:]:
            receipt = row.get("paid_chain") or {}
            for new in receipt.get("uses", ()):
                if new["id"] != r["id"] or new["member"] != use["member"] or new["status"] == "unknown":
                    continue
                require(receipt["event"] not in r["events"] and receipt["group"] not in r["groups"] and
                        receipt["clients"] and receipt["settlement"]["counts"][new["member"]-1] == new["actual"],
                        "non-independent correction")
                current = next(c for c in raw[row["step"]][1]["generated_methods"]["calls"]
                               if c["id"] == new["id"] and new["member"] in c["members"])
                require(len(current["inputs"]) == len(r["ports"])+1 and len(old["inputs"]) == len(repair["ports"])+1,
                        "invalid aggregate inputs")
                subset = [current["inputs"][0], *(current["inputs"][r["ports"].index(p)+1] for p in repair["ports"])]
                return dict(result, status="used", step=row["step"], later=receipt["event"],
                            original_input=old["inputs"], input=current["inputs"],
                            old_input_recovered=subset == old["inputs"], payment=new)
        return dict(result, status="pending")
    return dict(result, status="withdrawn")


def challenge(rows, path, raw):
    verify_path(path)
    require(relevant(rows, path) <= raw.keys(), "incomplete raw challenge")
    for i in raw:
        require(payment_evidence(*raw[i], rows[i-1]) == rows[i-1]["paid_chain"], "changed raw challenge input")
    source = path["source"]
    first, next_step = source["step"], path["later"]["step"]
    program, member = path["use"]["id"], path["use"]["member"]
    probes = {}

    def identity(candidate):
        return candidate["repair"]["id"], candidate["later"]["event"], candidate["use"]["member"]

    def probe(label, changes):
        modified = list(rows)
        paths = []
        try:
            for step, mutate in changes:
                event, decision, check = deepcopy(raw[step])
                mutate(decision, check)
                item = payment_evidence(event, decision, check, rows[step-1])
                modified[step-1] = dict(rows[step-1], paid_chain=item)
            inspect_rows(modified, on_path=lambda p: paths.append(p) if identity(p) == identity(path) else None)
        except ValueError as exc:
            probes[label] = dict(status="rejected", reason=str(exc))
            return
        if not paths:
            probes[label] = dict(status="lost")
            return
        for candidate in paths:
            require(candidate["source"]["event"] != source["event"] or candidate["teacher"] != path["teacher"]
                    or candidate["repaired_at"] != path["repaired_at"], "surviving ungrounded link "+label)
        alternate = paths[0]
        result = dict(status="substitute", source=alternate["source"]["event"], joined_at=alternate["joined_at"])
        if alternate["teacher"] != path["teacher"]:
            result["teacher"] = alternate["teacher"]["step"]
        if alternate["repaired_at"] != path["repaired_at"]:
            result["repaired_at"] = alternate["repaired_at"]
        probes[label] = result

    def alter_command(decision, _):
        decision["generated_route"]["without"] = source["command"]

    def remove_member(decision, _):
        decision["generated_route"]["offer"]["effect"]["members"].pop()

    def remove_paid(_, check):
        use = next(u for u in check["generated_reads"]["uses"] if u["id"] == source["prediction"]["cause"] and
                   u["phase"] == 0 and u["expected"] == source["prediction"]["prediction"])
        use["members"].pop()

    def remove_projection(decision, _):
        changed_role(decision)["projection"] = None

    def change_client(decision, _):
        decision["generated_methods"]["clients"] = None

    def drop(rows, key, value):
        rows[:] = [r for r in rows if r[key] != value]

    probe("counterfactual_command", [(first, alter_command)])
    probe("directed_member", [(first, remove_member)])
    probe("paid_role", [(first, remove_paid)])
    probe("projection", [(first, remove_projection)])
    probe("client_profile", [(first, change_client)])
    for reader in ("relative", "joint"):
        caller = next(c["id"] for c in rows[first-1]["capability"]["uses"] if c["reader"] == reader)
        probe(reader, [(first, lambda _, c, ref=caller: drop(c["scoped_settlement"]["applications"], "use", ref))])
    if path.get("teacher"):
        probe("publication", [(path["teacher"]["step"],
                               lambda _, c: drop(c["generated_methods"]["publications"], "id", path["teacher"]["id"]))])
    probe("repair", [(path["repaired_at"], lambda _, c: drop(c["generated_methods"]["repairs"], "id", program))])
    probe("later_call", [(next_step, lambda d, _: drop(d["generated_methods"]["calls"], "id", program))])

    def alter_answer(_, check):
        use = next(r for r in check["generated_methods"]["uses"] if r["id"] == program and member in r["members"])
        use["actual"] += 1

    def reuse_group(_, check):
        check["generated_methods"]["group"] = path["groups"][0]

    probe("later_total", [(next_step, alter_answer)])
    probe("training_group", [(next_step, reuse_group)])
    roots = {*path["repair"]["events"], path["later"]["event"]}
    relevant_routes = [r["step"] for r in rows if r["event"] in roots and (r.get("paid_chain") or {}).get("prediction")]
    probe("all_routes", [(i, remove_projection) for i in relevant_routes])
    require(probes["all_routes"]["status"] != "substitute", "unlisted alternative")
    return dict(tested=sorted(raw), decisions={n: rows[n-1]["decision"] for n in sorted(raw)},
                scope=digest([path["repair"], path["source"]["event"], path["later"]["event"], path["use"]]),
                alternatives=relevant_routes, probes=probes, correction=correction(path, rows, raw), authority=False)


def reopen(public, rows, prior, path):
    """Only retain raw parts from the concrete path and its first correction."""
    focus = relevant(rows, path)
    raw, waiting = {}, set()
    member = path["use"]["member"]

    def observe(event, decision, check, row):
        step = row["step"]
        if step == path["later"]["step"]:
            waiting.update(r["id"] for r in check["generated_methods"]["repairs"] if
                           r["purpose"] == "aggregate" and r["origin"] == "correction" and member in r["members"])
        for use in row["paid_chain"]["uses"]:
            if use["id"] in waiting and use["member"] == member and use["status"] != "unknown":
                focus.add(step)
                waiting.remove(use["id"])
        if step in focus:
            raw[step] = capture_parts(event, decision, check)

    reread(public, rows, prior, on_payment=observe)
    return challenge(rows, path, raw)
