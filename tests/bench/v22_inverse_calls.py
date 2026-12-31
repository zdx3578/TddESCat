"""Verify and price terminal requests against their original binding and purpose."""
from scripts.v22_generated_methods import ink, inputs, project
from scripts.v22_operational import require


ARMS = ("unchanged", "offered", "conditional", "rechecked")


def before_calls(plan, readers, prior, cmd, previous):
    """Recover the projected input for every actually issued generated terminal call."""
    targets, origins = [], {}
    for c in plan["calls"]:
        if not c["method"] or c["purpose"] != "terminal":
            continue
        t = readers[c["id"]]
        require(all(c[k] == t[k] for k in ("method", "generation", "purpose"))
                and c["members"] and set(c["members"]) <= set(t["members"]), "changed generated binding")
        for n in c["members"]:
            row = (*inputs(prior, n, cmd, previous), *(ink(prior, m) for m in t.get("sensors", ())))
            require(n not in origins and list(project(row, t["ports"])) == c["inputs"], "duplicate or stale input")
            origins[n] = (c["id"], c["method"], c["expected"], t["ports"])
            targets.append((n, c["expected"]))
    return targets, origins


def settle(receipt, origins, packet, prior, after, continuous):
    """Each generated site must have exactly one use, including explicitly unknown ones."""
    answers = {a["site"]: a for a in packet["answers"]}
    facts, seen = [], set()
    for u in receipt["uses"]:
        if not u["method"] or u["purpose"] != "terminal":
            continue
        for n in u["members"]:
            require(n in origins and n not in seen and
                    tuple(u[k] for k in ("id", "method", "expected")) == origins[n][:3], "foreign terminal payment")
            seen.add(n)
            pred = u["expected"]
            old = ink(prior, n)
            decision = answers.get(n)
            require((old != pred) == (decision is not None) and (not decision or
                    (decision["prior"] == old and decision["target"] == pred)), "unbound inverse test")
            if u["status"] == "unknown":
                require(u["actual"] is None, "unknown terminal paid as measured")
                continue
            require(continuous and ink(after, n) == u["actual"] and
                    u["status"] == ("supported" if pred == u["actual"] else "refuted"), "wrong terminal output")
            reason = decision["reason"] if decision else "unchanged"
            conditional = old if reason == "restore" else pred
            again = old if decision and decision["rechecked"] else pred
            facts.append(dict(site=n, ports=origins[n][3], purpose=u["purpose"], method=u["method"],
                              reader=u["id"], actual=u["actual"], reason=reason,
                              values=[old, pred, conditional, again]))
    require(seen == set(origins), "missing terminal receipt")
    return facts


def measure(totals, facts):
    totals["events"] += 1
    if not facts:
        totals["no_opportunity"] += 1
        return
    totals["compared"] += len(facts)
    for j, arm in enumerate(ARMS):
        hits = sum(f["values"][j] == f["actual"] for f in facts)
        totals[arm+"_correct"] += hits
        totals[arm+"_all_compared_correct"] += int(hits == len(facts))
    for f in facts:
        totals["reason_"+f["reason"]] += 1
        actual = f["actual"]
        old, offered = f["values"][:2]
        totals["improved"] += int(old != actual == offered)
        totals["regressed"] += int(old == actual != offered)
        for arm, proposed in zip(ARMS[2:], f["values"][2:], strict=True):
            if proposed != offered:
                totals[arm+"_changed"] += 1
                totals[arm+("_gain" if proposed == actual else "_loss" if offered == actual else "_both_wrong")] += 1
