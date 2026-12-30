"""Reconstruct an observation question induced by a paid, missing phase.

Inputs are the old request, actual finite windows and the next issued command.
A binary result never supplies an ink or changes an old receipt. This reviewer
is independent of the producer and sees the next payment only in settle().
"""
from scripts.v22_operational import digest, require


def identified(role, **data):
    return dict(data, id="generated-availability/"+role+"/"+digest(data))


def notice(old, issue, event):
    sites = [y*issue["extent"][1]+x+1 for x, y in old["members"]]
    require(old["phase"] > 1 and sites and sites == sorted(set(sites)) and old["sources"] and
            set(old["sources"]) <= set(issue["reads"]) and
            old["id"] == digest([sites, old["phase"], old["prior"], old["value"]]),
            "unbound missing phase use")
    return identified("notice", issuer=old["id"], origin=issue["seal"], source=event, loss=event,
                      command=issue["command"], sites=sites, phase=old["phase"], prior=old["prior"],
                      value=old["value"], generation=1, parent=None, failure=None)


def renewal(request, event, failure):
    body = {k: v for k, v in request.items() if k != "id"}
    body.update(loss=event, generation=request["generation"]+1, parent=request["id"], failure=failure)
    return identified("notice", **body)


def reduce_key(prefix, labels, value, path):
    """Find an actual disagreeing row for every retained coordinate.

    An omitted historical value is never counted as a different reading.
    """
    different = {
        i+1: {k for k, (lag, site, expected) in enumerate(path, 1)
              if prefix.column((lag, site))[i] not in (-1, expected)}
        for i, actual in enumerate(labels) if actual != value
    }
    if not all(different.values()):
        return [], [], next(i for i, row in different.items() if not row)
    kept = set(range(1, len(path)+1))
    for k in reversed(range(1, len(path)+1)):
        if all(edge & (kept-{k}) for edge in different.values()):
            kept.remove(k)
    return (sorted(kept), [[k, next(i for i, row in different.items() if row & kept == {k})]
                           for k in sorted(kept)], None)


def decision(prefix, issue, phase):
    labels = [len(sample.windows) >= phase for sample in prefix.samples]
    require(all(r.windows for r in prefix.samples) and len(set(labels)) == 2,
            "no paid contrast for the requested phase")
    status, path, active, _, conflict = prefix.query(labels)
    key, witnesses, gap = [], [], None
    value = None
    if status == "known":
        value = labels[active[0]]
        key, witnesses, gap = reduce_key(prefix, labels, value, path)
        if gap is not None:
            status, value = "missing_read", None
        else:
            rows = set(range(len(labels)))
            for k in key:
                lag, site, expected = path[k-1]
                column = prefix.column((lag, site))
                require(column[-1] == expected, "wrong current availability input")
                rows.intersection_update(i for i in rows.copy() if column[i] == expected)
            require({labels[i] for i in rows} == {value}, "inconsistent reduced availability program")
    return identified("program", basis=digest([issue["before"], issue["command"], issue["reads"]]),
                      phase=phase, status=status, value=value, path=path, active=[i+1 for i in active],
                      key=key, witnesses=witnesses, conflict=conflict, gap=gap)


def prepare_availability(prefix, issue, waiting, retired=()):
    """No question before a real lack of a frame, and no new read on partial membership."""
    if not waiting:
        return None
    retired = set(retired)
    reads = [r.before for r in prefix.samples]+[issue["before"]]
    require(reads == issue["reads"] and len(reads) == len(set(reads)) and issue["command"] == prefix.command,
            "detached availability history")
    require(retired.isdisjoint(reads), "withdrawn availability evidence")
    require(len({r["id"] for r in waiting}) == len(waiting), "duplicate availability notice")
    programs, refs, trials = [], {}, []
    events = {s.event: s for s in prefix.samples}
    occupied = {(old["phase"], y*prefix.width+x+1) for old in issue["phases"] for x, y in old["members"]}
    assigned = set()
    for r in waiting:
        check = identified("notice", **{k: v for k, v in r.items() if k != "id"})
        source = events.get(r["source"])
        require(check["id"] == r["id"] and source and r["loss"] in events
                and r["command"] == source.command and 0 < len(source.windows) < r["phase"]
                and r["sites"] and r["sites"] == sorted(set(r["sites"]))
                and all(1 <= p <= len(source.prior) and int(source.prior[p-1]) == r["prior"] for p in r["sites"])
                and r["issuer"] == digest([r["sites"], r["phase"], r["prior"], r["value"]]),
                "changed availability notice")
        points = {(r["phase"], s) for s in r["sites"]}
        program = covered = 0
        if not retired.isdisjoint((r["id"], r["issuer"], r["origin"], r["parent"])):
            mode = "withdrawn"
        elif r["command"] != prefix.command or any(int(prefix.current[i-1]) != r["prior"] for i in r["sites"]):
            continue
        elif "region" in issue:
            mode = "region"
        elif points & occupied:
            covered = len(points & occupied)
            mode = "existing" if covered == len(points) else "partial"
        elif points & assigned:
            mode = "overlap"
        else:
            assigned.update(points)
            t = r["phase"]
            if t not in refs:
                programs.append(decision(prefix, issue, t))
                refs[t] = len(programs)
            program = refs[t]
            selected = programs[program-1]
            mode = ("withdrawn" if selected["id"] in retired else "unanswered" if selected["value"] is None
                    else "read" if selected["value"] else "defer")
        trials.append(dict(notice=r["id"], phase=r["phase"], mode=mode, program=program, covered=covered))
    if not trials:
        return None
    ticket = identified("issue", version=1, control=False, programs=programs, trials=trials,
                        basis=digest([issue["before"], issue["command"], issue["reads"], issue["phases"]]))
    require(ticket["id"] not in retired, "withdrawn availability issue")
    return ticket


def audit_availability(prefix, issue, waiting, retired, *, strict):
    require(type(strict) is bool, "invalid availability contract")
    ticket = prepare_availability(prefix, issue, waiting, retired) if strict else None
    if ticket is None:
        require("phase_availability" not in issue, "unsupported phase availability")
        return None
    require("phase_availability" in issue, "missing phase availability")
    require(digest(issue["phase_availability"]) == digest(ticket), "changed phase availability")
    return ticket


def settle_availability(issue, waiting, event, sample, retired=()):
    """Binary frame availability is paid first. Only an authorised read can see its ink."""
    active = sample is not None
    if active:
        require(sample.before == issue["before"] and sample.command == issue["command"] and sample.event == event
                and sample.windows and event not in issue["reads"], "unbound availability payment")
    offer = issue.get("phase_availability")
    trials = {} if offer is None else {r["notice"]: r for r in offer["trials"]}
    require(len(trials) == len(offer["trials"] if offer else []) and trials.keys() <= {r["id"] for r in waiting},
            "invented availability use")
    received, uses, pending, dropped, withdrawn = [], [], [], [], []
    for r in waiting:
        trial = trials.get(r["id"])
        if trial is None:
            (pending if active else dropped).append(r if active else r["id"])
            continue
        mode = trial["mode"]
        asked = mode in ("defer", "read")
        available = active and r["phase"] <= len(sample.windows)
        colours, agreements, disagreements, missed = None, 0, 0, 0
        if not active:
            status = "boundary"
        elif not asked:
            status = mode
        else:
            status = "supported" if (mode == "read") == available else "refuted"
            if available and mode == "read":
                colours = [int(sample.windows[r["phase"]-1][site-1]) for site in r["sites"]]
                agreements = colours.count(r["value"])
                disagreements = len(colours)-agreements
            elif available:
                missed = len(r["sites"])
            if status == "refuted":
                failure = offer["programs"][trial["program"]-1]["id"]
                if failure not in withdrawn:
                    withdrawn.append(failure)
                received.append(renewal(r, event, failure))
        uses.append(identified("use", notice=r["id"], issue=offer["id"], event=event, mode=mode,
                               status=status, present=available if active and asked else None, colours=colours,
                               agreed=agreements, disagreed=disagreements, missed=missed))
    if active:
        for row in issue["phases"]:
            if row["phase"] > len(sample.windows) and row["id"] not in retired and issue["seal"] not in retired:
                new = notice(row, issue, event)
                if new["id"] not in retired:
                    received.append(new)
    pending.extend(received)
    if not (uses or received or dropped):
        return None, pending
    return dict(received=received, uses=uses, retired=withdrawn, dropped=dropped, waiting=len(pending)), pending
