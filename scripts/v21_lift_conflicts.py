"""Verify a group experiment against the pre-action public command and reply census."""
from scripts.v14_public_validation import semantic_digest


def require(condition, message):
    if not condition:
        raise ValueError("Joint lift " + message)


def commands(rows):
    result = {}
    for row in rows:
        s = row["state"]
        require(type(s) is int and s > 0 and s not in result, "repeated or invalid member")
        group = [tuple(command) for command in row["commands"]]
        require(group == sorted(set(group), key=repr) and all(
            len(key) == 3 and all(type(n) is int for n in key) and key[0] > 0 and
            (0 <= key[1] < 64 and 0 <= key[2] < 64 if key[0] == 6 else key[1:] == (-1, -1))
            for key in group), "noncanonical command set")
        result[s] = set(group)
    return result


def verify_cores(problem, legal):
    def common(states):
        return set.intersection(*(legal[s] for s in states))

    cores = []
    for cell in problem["cores"]:
        ids = cell["core"]
        require(ids and ids == sorted(set(ids), key=str) and set(ids) <= legal.keys()
                and not common(ids) and set(ids) not in cores, "invalid minimal conflict")
        require(commands(cell["inputs"]) == {s: legal[s] for s in ids}, "lost a cell command")
        deleted = {s: common(set(ids)-{s}) for s in ids if len(ids) > 1}
        require(all(deleted.values()) and commands(cell["deletion"]) == deleted, "wrong deletion witness")
        cores.append(set(ids))
    require(type(problem["examined"]) is int and 0 < problem["examined"] <= 128
            and problem["status"] in ("closed", "work_limit"), "missing search scope")
    # Replay the bounded search using command intersections, including
    # the work charged for reductions, and reject a truncated census.
    reverse = tuple(reversed(legal))
    queried, visited, found = set(), set(), []
    pending = [frozenset(legal)]

    def conflicts(group):
        if len(queried) == 128 and group not in queried:
            raise OverflowError
        queried.add(group)
        return not common(group)

    try:
        while pending:
            group = pending.pop()
            if not group or group in visited:
                continue
            if len(visited) == 128:
                raise OverflowError
            visited.add(group)
            core = next((c for c in found if c <= group), None)
            if core is None:
                if not conflicts(group):
                    continue
                core = group
                for s in reverse:
                    if len(core) == 1:
                        break
                    if s in core and conflicts(core-{s}):
                        core -= {s}
                found.append(core)
            pending.extend(group-{s} for s in reverse if s in core)
        status = "closed"
    except OverflowError:
        status = "work_limit"
    require(found == cores and status == problem["status"] and len(queried) == problem["examined"],
            "unreported minimal conflict or altered search cost")
    return cores


def checked_lift_family(problem):
    """Return eligible experiments in the verified worst-case order."""
    legal, scope = commands(problem["inputs"]), commands(problem["domains"])
    members = list(legal)
    require(problem["version"] == 1 and len(members) > 2 and members == sorted(members, key=str)
            and list(scope) == members and all(legal[s] <= scope[s] for s in members)
            and not set.intersection(*legal.values()), "changed belief or intervention scope")
    cores = verify_cores(problem, legal)
    remaining = set.intersection(*scope.values())
    ranking = []
    eligible = {}
    for p in problem["probes"]:
        action = tuple(p["action"])
        require(action in remaining, "undeclared or repeated experiment")
        remaining.remove(action)
        rows = p["support"]
        require([r["state"] for r in rows] == members and
                all(type(r["complete"]) is bool and r["labels"] == sorted(set(r["labels"])) and
                    (r["labels"] or not r["complete"]) for r in rows), "invalid public replies")
        reads = sorted({ref for r in rows for ref in r["reads"]})
        branches = []
        for reply in sorted({out for r in rows for out in r["labels"]}):
            kept = [r["state"] for r in rows if not r["complete"] or reply in r["labels"]]
            uncut = [i for i, c in enumerate(cores, 1) if c <= set(kept)]
            branches.append(dict(outcome=reply, survivors=kept, remaining=uncut))
        require(branches == p["branches"] and p["reads"] == reads and p["unread"] == len(cores),
                "alternative outcome or unread obligation lost")
        n = [len(b["remaining"]) for b in branches]
        closed = problem["status"] == "closed" and all(r["complete"] for r in rows) and bool(n)
        worst, best = (max(n), min(n)) if closed else (None, None)
        usable = closed and best < len(cores) and all(len(c) > 1 for c in cores)
        require(p["usable"] is usable and (p["worst"], p["best"]) == (worst, best), "wrong guarantee")
        ranking.append((not usable, float("inf") if worst is None else worst, len(reads), repr(action)))
        if usable:
            marker = dict(version=1, problem=semantic_digest(problem), members=members, action=list(action),
                          cores=[r["core"] for r in problem["cores"]], worst=worst, best=best, unread=len(cores))
            eligible[action] = marker, rows
    require(not remaining and ranking == sorted(ranking), "missing scoped action or wrong ordering")
    return eligible


def checked_lift_dispatch(decision, event):
    """An obligation is not a dispatch. Link any offer to that exact public obligation."""
    problems = {}
    for o in decision.get("abstract_query_obligations") or ():
        gap = o["gap"]
        if gap["reason"] == "joint_lift_conflict":
            q = gap["query"]
            require(o["before_ref"] == event["before_ref"] and gap["action"] is None
                    and gap["state"] == q["inputs"][0]["state"], "different before or claimed dispatch")
            problems[o["goal"], semantic_digest(q)] = checked_lift_family(q)
    offered = {}
    for candidate in (decision.get("task_arbitration") or {}).get("candidates", ()):
        if "lift_probe" not in candidate:
            continue
        marker = candidate["lift_probe"]
        tag = candidate.get("projected_distinction") or {}
        require(candidate["source"] == "public_goal" and candidate["contrast"] and not candidate["control"]
                and candidate["subject"][1] == "test_control_abstraction" and "policy_conflict_probe" not in candidate,
                "experimental candidate claimed control")
        use = candidate["subject"]
        physical = candidate["action"]
        key = [physical["id"], physical.get("x", -1), physical.get("y", -1)]
        require(set(tag) == {"question", "phase", "node", "digest", "origin", "previous"}
                and use[2] == key and tag["phase"] in ("intervention", "preparation")
                and (marker["action"] == key if tag["phase"] == "intervention" else tag["digest"] is not None)
                and candidate["question"] == semantic_digest(
                    ["public_goal", [use, tag["question"], tag["phase"], tag["digest"], tag["node"]]]),
                "unbound question or issued command")
        if tag.get("previous") is None:
            origin = problems.get((candidate["subject"][0], marker["problem"]), {})
            require(tuple(marker["action"]) in origin and origin[tuple(marker["action"])][0] == marker,
                    "candidate outside its frozen problem")
        record = marker, tag, use, physical
        require(offered.setdefault(candidate["question"], record) == record, "inconsistent duplicate offer")
    contracts = [c for c in decision.get("question_contracts", ()) if "lift_probe" in c]
    note = decision.get("policy") or {}
    if "lift_probe" not in note:
        require(not contracts, "unissued contract")
        return
    probe = note["lift_probe"]
    require(len(contracts) == 1 and contracts[0]["lift_probe"] == probe
            and contracts[0]["question"] in offered and contracts[0]["action"] == event["action"],
            "changed the selected experiment")
    selected, tag, use, command = offered[contracts[0]["question"]]
    require(selected == probe and use[0] == note["goal"]["definition"] and command == event["action"]
            and note["operation"] == use[1] and note["command"] == probe["action"]
            and note["status"] == "experimental" and contracts[0].get("projected_distinction") == tag
            and tag == dict(question=note["question"], phase=note["phase"], digest=note.get("preparation_sha256"),
                            node=note.get("preparation_node"), previous=note.get("preparation_previous"),
                            origin=note.get("preparation_origin")), "changed the selected question")
    if note.get("preparation_previous") is not None:
        return  # checked_projected_continuations rebinds the original marker.
    declared = problems.get((note["goal"]["definition"], probe["problem"]), {})
    require(tuple(probe["action"]) in declared, "lost the original obligation")
    marker, rows = declared[tuple(probe["action"])]
    require(probe == marker and len(rows) == len(note["comparisons"]), "changed group size")
    for support, comparison in zip(rows, note["comparisons"], strict=True):
        require(support["state"] == comparison["state"] and comparison["complete"] is True
                and support["reads"] == comparison["reads"] == sorted(comparison["versions"])
                and support["labels"] == sorted(semantic_digest(s) for s in comparison["successors"]),
                "changed the selected action's reply set")


def checked_lift_result(marker, rows, verdicts, direct):
    members = [c["state"] for c in rows]
    require(len(members) > 2 and marker["members"] == members and len(set(members)) == len(members),
            "changed member order")
    survivors = [s for s, v in zip(members, verdicts, strict=True) if v != "counterexample"]
    remaining = [i for i, c in enumerate(marker["cores"], 1) if not survivors or set(c) <= set(survivors)]
    unread = "unknown" in verdicts
    return dict(problem=marker["problem"], direct=direct, survivors=survivors, remaining=remaining, unread=unread,
                unexplained=not survivors,
                resolved=not unread and 0 < len(survivors) < len(members) and not remaining)
