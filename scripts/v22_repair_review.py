"""Track phase failures across paid revisions without overwriting the live same-version retest log."""
from collections import Counter, defaultdict

from scripts.v22_health import identity, require


def repair_review(rows, steps):
    """Consume the original failure, deletion and admission checks. A label alone is never an edge."""
    paid, versions, links, resolutions = {}, defaultdict(list), {}, {}
    for row in rows:
        if row["kind"] == "grounding":
            require(row["use"] not in paid, "duplicate phase problem use")
            paid[row["use"]] = row
            versions[row["version"]].append(row)
        elif row["kind"] == "revision":
            edge = row["failure"], row["version"]
            require(edge not in links, "duplicate phase problem edge")
            links[edge] = row
        elif row["kind"] == "reuse":
            require(row["use"] not in resolutions, "duplicate phase problem payment")
            resolutions[row["use"]] = row

    def context(row):
        step = steps[row["step"]-1]
        require(row["step"] == step["step"] and row["event"] == step["event"], "displaced phase problem")
        return step

    def origin(row):
        step = context(row)
        return step["attempt"], step["segment"], row["purpose"], row["phase"]

    cases, eligible, admitted, used = {}, set(), set(), set()
    changes, payments = defaultdict(lambda: defaultdict(set)), set()
    revisions = defaultdict(set)
    for use, row in paid.items():
        if row["verdict"] != "refuted":
            continue
        step = context(row)
        require(len(set(map(tuple, row["wrong"]))) == len(row["wrong"])
                and row["first_wrong"] == next(iter(row["wrong"]), None), "false first failed phase member")
        problem = identity([*origin(row), step["root"], row["binding"], use])
        cases[use] = dict(id=problem, failure=use, event=step["event"], version=row["version"],
                          step=row["step"], purpose=row["purpose"], first_wrong=row["first_wrong"],
                          members=len(row["wrong"]), state="open", transitions=[])
    # Limit each revision to the exact use(s) justified by a deletion witness.
    # Group sibling outcomes on one receipt before advancing the problem.
    for (failure, child), link in links.items():
        require(failure in cases and child != link["parent"], "repair without a paid parent fault")
        old, birth = paid[failure], context(link)
        require(old["version"] == link["parent"] and old["problem"] == link["problem"]
                and old["step"] <= link["step"] and origin(old)[:2] == (birth["attempt"], birth["segment"])
                and link["witnesses"] and all(w["counterexample"][1:] in old["wrong"] for w in link["witnesses"]),
                "unrelated failure, member or birth")
        sites = {tuple(w["counterexample"][1:]) for w in link["witnesses"]}
        revisions[failure].add(child)
        grant = link["approval"]
        validation = link["validation"]
        if grant is None:
            require(not link["reuses"] and validation is None, "reuse before qualification")
            continue
        require(validation in paid, "repair admission without dispatch")
        approved = paid[validation]
        checkpoint = context(approved)
        require(approved["version"] == child and approved["stage"] == "admitted"
                and approved["verdict"] == "supported" and approved["admission"] is None
                and approved["step"] > link["step"] and origin(approved) == origin(old)
                and approved["birth"] == link["event"] and checkpoint["before"] not in link["training_inputs"]
                and len(set(link["training_groups"])) >= 2
                and checkpoint["group"] and checkpoint["group"] not in link["training_groups"]
                and context(old)["group"] != checkpoint["group"], "wrong approval or purpose")
        admitted.add(child)
        protected = set(link["training_groups"]) | {checkpoint["group"], context(old)["group"]}
        held = set(link["training_inputs"]) | {checkpoint["event"], checkpoint["before"]}
        for offer in link["offers"]:
            step = context(offer)
            require(offer["approval"] == grant and step["step"] > approved["step"]
                    and step["attempt"] == checkpoint["attempt"] and step["segment"] == checkpoint["segment"]
                    and step["before"] == offer["before"] and step["action"] != offer["command"]
                    and offer["slot"] > 0 and offer["seal"], "foreign revision opportunity")
            if offer["prior_group"] and offer["prior_group"] not in protected and step["before"] not in held:
                eligible.add(child)
        claims = set(link["reuses"])
        require(len(claims) == len(link["reuses"]), "repeated paid revision")
        for read in versions[child]:
            if not read["admission"]:
                continue
            use = read["use"]
            step = context(read)
            require(grant == read["admission"] and read["step"] > approved["step"] and origin(read) == origin(old)
                    and read["birth"] == link["event"] and read["problem"] == approved["problem"],
                    "unrelated revised program")
            separate = step["group"] and step["group"] not in protected and step["before"] not in held
            if separate:
                eligible.add(child)
            if use in claims:
                require((read["stage"], read["verdict"]) in (("refuted", "refuted"), ("used", "supported")),
                        "unsettled phase repair")
                proof = resolutions.get(use)
                require(separate and proof and proof["version"] == child and proof["approval"] == grant
                        and all(proof[k] == read[k] for k in ("problem", "event", "step", "verdict"))
                        and read["verdict"] in ("supported", "refuted"), "unsupported repair result")
                claims.remove(use)
                payments.add(use)
                used.add(child)
                changes[use][failure].update(sites)
            elif read["verdict"] == "refuted":
                # Even a repeated (non-independent) counterexample can invalidate a prior success.
                changes[use][failure].update(sites)
        require(not claims, "unbound repair reader")
    require(payments == resolutions.keys(), "unmatched repair consumer")
    # Each deletion pair witnesses one failed cell. Even several definitions
    # attesting the same cell cannot discharge the remaining members.
    by_step, proved, reopened = defaultdict(list), defaultdict(set), defaultdict(set)
    for use in changes:
        by_step[paid[use]["step"]].append(use)
    for step in sorted(by_step):
        results = defaultdict(lambda: defaultdict(set))
        for use in by_step[step]:
            for failure, members in changes[use].items():
                for point in members:
                    results[failure][point].add(use)
        for failure, evidence in results.items():
            issue = cases[failure]
            good, bad = set(), set()
            for member, uses in evidence.items():
                if all(paid[u]["verdict"] == "supported" for u in uses):
                    good.add(member)
                else:
                    bad.add(member)
            if proved[failure] & bad:
                issue.setdefault("first_reopened", step)
                reopened[failure].update(proved[failure] & bad)
            proved[failure].difference_update(bad)
            proved[failure].update(good)
            reopened[failure].difference_update(good)
            if reopened[failure]:
                issue["state"] = "reopened"
            elif len(proved[failure]) == issue["members"]:
                issue["state"] = "verified"
                issue.setdefault("first_verified", step)
            elif proved[failure]:
                issue["state"] = "partial"
            else:
                issue["state"] = "open"
            issue["transitions"].append(dict(step=step, event=steps[step-1]["event"],
                                             uses=sorted(set().union(*evidence.values())),
                                             accepted=[list(x) for x in sorted(good)],
                                             refuted=[list(x) for x in sorted(bad)], state=issue["state"]))
    pending, counts = {}, Counter()
    for failure, issue in cases.items():
        issue["children"] = sorted(revisions[failure])
        issue["verified_members"] = [list(x) for x in sorted(proved[failure])]
        verified = issue["state"] == "verified"
        counts.update(failure_uses=1, with_revision=int(bool(issue["children"])), closed_problems=int(verified),
                      failed_members=issue["members"], verified_members=len(proved[failure]),
                      partial_problems=int(issue["state"] == "partial"),
                      ever_verified=int(any(t["accepted"] for t in issue["transitions"])),
                      reopened=int("first_reopened" in issue))
        if not verified:
            since = issue["step"]
            prior = "open"
            for change in issue["transitions"]:
                if prior == "verified" and change["state"] != "verified":
                    since = change["step"]
                prior = change["state"]
            pending[failure] = since
    counts.update(admitted_versions=len(admitted), eligible_versions=len(eligible), reused_versions=len(used),
                  without_opportunity=len(admitted-eligible), reuse_events=len({context(paid[u])["root"] for u in payments}))
    return counts, pending, list(cases.values())


def verified_repairs(health):
    """Compare the separate phase ablations and qualification ledger at each identified use."""
    phase, proof = health.get("phase_consumption"), health.get("proof_effects")
    if not phase or not proof:
        return None
    require(phase["game"] == proof["game"] == health["game"] and phase["last_prefix"] == proof["last_prefix"]
            and phase["status"] == "verified", "mixed repair attempt")
    table = proof["tasks"]["61"]
    entries = table["rows"]
    counts, pending, cases = repair_review(entries, proof["steps"])
    require(table["problems"] == cases and all(table["counts"].get(k, 0) == n for k, n in counts.items())
            and table["pending"] == {u: dict(since=n, age=health["actions"]-n) for u, n in pending.items()},
            "changed repair timeline")
    slots = {}
    for event in phase["events"]:
        step = proof["steps"][event["step"]-1]
        require(all(step[key] == event[key] for key in ("attempt", "root", "event", "before", "decision", "command",
                                                        "action", "step", "segment")), "crossed revision payment")
        for reader in event["readers"]:
            require(reader["use"] not in slots, "duplicate revision audience")
            slots[reader["use"]] = reader
    edges = {(r["failure"], r["child"]): r for r in phase["revisions"]}
    require(len(edges) == len(phase["revisions"]), "duplicate witnessed revision")
    approved = set()
    for row in entries:
        if row["kind"] == "grounding" and row["stage"] is not None:
            reader = slots.pop(row["use"], None)
            require(reader and all(reader[k] == row[k] for k in ("slot", "binding", "verdict", "admission", "first_wrong"))
                    and reader["definition"] == row["version"] and reader["question"] == row["purpose"]
                    and reader["decision"] == row["stage"] and reader["phase"] == row["phase"]["index"]
                    and reader["role"] == row["reader"], "swapped revision reader")
            if reader["reuse"]:
                approved.add(reader["use"])
        elif row["kind"] == "revision":
            edge = edges.pop((row["failure"], row["version"]), None)
            require(edge and edge["parent"] == row["parent"] and edge["validation"] == row["validation"]
                    and edge["counterexamples"] == row["witnesses"]
                    and set(edge["reuses"]) <= set(row["reuses"]), "unmatched independent witness")
    supported = {r["use"] for r in entries if r["kind"] == "reuse" and r["verdict"] == "supported"}
    require(not edges and not slots and supported == approved and len(supported) == phase["independent"]["applications"],
            "missing revision payment or deletion")
    counts.update(pending=len(pending), reuses=len(supported), supported_events=phase["independent"]["events"],
                  positions=phase["independent"]["positions"], covered=phase["independent"].get("covered", 0))
    return dict(counts)
