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
    require(type(problem["examined"]) is int and problem["examined"] > 0
            and problem["status"] in ("closed", "work_limit"), "missing search scope")
    replay_search(problem, legal, cores)
    return cores


def replay_search(problem, legal, cores):
    """Rebuild the exact traversal. A sealed but truncated stack is still wrong."""
    search = problem.get("search")
    limit, slices = 128, 1
    if problem["version"] == 2:
        require(isinstance(search, dict) and type(search["limit"]) is int and search["limit"] == limit
                and type(search["slices"]) is int and search["slices"] > 0, "unknown search allowance")
        slices = search["slices"]
        scope = problem["scope"]
        slot = semantic_digest(dict(target=scope["target"], token=problem["token"], states=list(legal)))
        source = semantic_digest(dict(slot=slot, scope=scope))
        identity = semantic_digest(dict(source=source, choices=[
            dict(s=r["state"], actions=r["commands"]) for r in problem["inputs"]]))
        require(slot == search["slot"] and identity == search["identity"], "continuation changed its bindings")
    else:
        require(search is None and "scope" not in problem, "unversioned search state")
    reverse = tuple(reversed(legal))
    root = tuple(range(1, len(reverse) + 1))
    pending, visited, found, queried = [root], set(), [], {}
    required = [()]

    def conflict(cell):
        if cell not in queried:
            if len(queried) - reads == limit:
                raise OverflowError
            queried[cell] = not set.intersection(*(legal[reverse[i-1]] for i in cell))
        return queried[cell]

    for turn in range(1, slices + 1):
        visits, reads = len(visited), len(queried)
        try:
            while pending:
                cell = pending[-1]
                if not cell or cell in visited:
                    if search:
                        required.pop()
                    pending.pop()
                    continue
                if len(visited)-visits == limit:
                    raise OverflowError
                core = next((c for c in found if set(c).issubset(cell)), None)
                if core is None:
                    core = cell
                    if search and len(cell) > 2:
                        fixed = required[-1]
                        trial = tuple(sorted((*fixed, *(s for s in cell if s not in fixed))[:2]))
                        if conflict(trial):
                            core = trial
                    if not conflict(core):
                        if search:
                            required.pop()
                        visited.add(pending.pop())
                        continue
                    for s in core:
                        if len(core) == 1:
                            break
                        reduced = tuple(i for i in core if i != s)
                        if conflict(reduced):
                            core = reduced
                    found.append(core)
                visited.add(pending.pop())
                if search:
                    fixed = required.pop()
                    for s in core:
                        if s in fixed:
                            continue
                        if any(set(c).issubset(fixed) for c in found):
                            break
                        required.append(fixed)
                        fixed += (s,)
                        pending.append(tuple(i for i in cell if i != s))
                else:
                    pending.extend(tuple(i for i in cell if i != s) for s in core)
            require(turn == slices, "spurious resumption of closed search")
            status = "closed"
        except OverflowError:
            status = "work_limit"
    expected = [{reverse[i-1] for i in g} for g in found]
    require(cores == expected and status == problem["status"] and len(queried) == problem["examined"],
            "unreported minimal conflict or altered search cost")
    if search is not None:
        expected_cursor = None
        if status == "work_limit":
            body = dict(identity=identity, root=list(root), limit=limit, slices=slices, pending=list(map(list, pending)),
                        partition=True, required=list(map(list, required)),
                        seen=list(map(list, sorted(visited))), cores=list(map(list, found)),
                        cache=[[list(k), "conflict" if queried[k] else "solved"] for k in sorted(queried)])
            expected_cursor = dict(body=body, seal=semantic_digest(body))
        require(search["cursor"] == expected_cursor and semantic_digest(search["cursor"]) == semantic_digest(expected_cursor),
                "missing pending branch or invented visit")


def checked_lift_scope(problem, legal, domains):
    from tests.bench.check_real_public import projection_guarantees

    scope = problem["scope"]
    proof = scope["proof"]
    require(proof["max_work"] is None, "changed projection workload")
    successor, _, _, _ = projection_guarantees(proof)
    roots = frozenset(proof["belief"])
    for step in scope["prefix"]:
        children, _ = successor(roots, tuple(step["action"]))
        require(children and step["label"] in children, "unreachable lift prefix")
        roots = children[step["label"]]
    enabled = {r["state"]: set(map(tuple, r["actions"])) for r in proof["enabled"]}
    allowed, mapping = commands(scope["allowed"]), commands(scope["mapping"])
    if scope.get("task_domain"):
        from scripts.v21_lift_trajectories import check_realizations
        check_realizations(problem, enabled, allowed, mapping, successor)
    require(roots == legal.keys() == mapping.keys() == allowed.keys()
            and all(domains[s] == enabled[s] & allowed[s] and legal[s] == domains[s] & mapping[s] for s in roots),
            "changed realization or allowed intervention")
    return successor


def checked_lift_family(problem):
    """Return eligible experiments in the verified worst-case order."""
    legal, scope = commands(problem["inputs"]), commands(problem["domains"])
    members = list(legal)
    require(type(problem["version"]) is int and problem["version"] in (1, 2) and len(members) > 2 and members == sorted(members, key=str)
            and list(scope) == members and all(legal[s] <= scope[s] for s in members)
            and not set.intersection(*legal.values()), "changed belief or intervention scope")
    if problem["version"] == 2:
        from scripts.v21_lift_successors import guarded_solver
        successor = checked_lift_scope(problem, legal, scope)
        guard = guarded_solver(problem["scope"]["proof"], successor)
    else:
        successor = guard = None
    cores = verify_cores(problem, legal)
    result = checked_probe_catalog(problem, members, scope, cores, successor, guard, semantic_digest(problem))
    needed = (problem.get("scope", {}).get("trajectory_version") == 1 and not result
              and problem["status"] == "closed" and all(len(c) > 1 for c in cores))
    require(("trajectory" in problem) == needed, "missing or unsolicited delayed search")
    if needed:
        from scripts.v21_lift_trajectories import checked_trajectories
        return checked_trajectories(problem, members, scope, successor, guard)
    return result


def checked_probe_catalog(problem, members, scope, cores, successor, guard, digest):
    from scripts.v21_lift_successors import check_after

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
        require((p["worst"], p["best"]) == (worst, best), "wrong guarantee")
        if problem["version"] == 2:
            usable, order = check_after(problem, p, action, cores, successor, guard, usable)
        else:
            require("after" not in p, "unversioned control forecast")
            order = (not usable, float("inf") if worst is None else worst, len(reads), repr(action))
        require(p["usable"] is usable, "unjustified experiment")
        ranking.append(order)
        if usable:
            marker = dict(version=problem["version"], problem=digest, members=members, action=list(action),
                          cores=[r["core"] for r in problem["cores"]], worst=worst, best=best, unread=len(cores))
            if problem["version"] == 2:
                marker.update(after=p["after"], versions=problem["scope"]["proof"]["versions"])
            eligible[action] = marker, rows
    require(not remaining and ranking == sorted(ranking), "missing scoped action or wrong ordering")
    return eligible


def measured_work(row):
    return all(type(row.get(k)) is int and row[k] >= 0 for k in ("elapsed_ns", "allocated"))


def probe_key(row, name="action"):
    action = tuple(row[name])
    return (row["route"], action) if "route" in row else action


def checked_lift_review(review, q, alternatives):
    """Match the same-problem reachability census before comparing any ballot."""
    rows = review["alternatives"]
    require(review["problem"] == semantic_digest(q) and
            [probe_key(r, "command") for r in rows] == list(alternatives), "incomplete reachability census")
    direct = not q["scope"]["prefix"] and "trajectory" not in q
    selected = selected_route = None
    for row in rows:
        command = probe_key(row, "command")
        marker, support = alternatives[command]
        require(measured_work(row) and row["reads"] == len(support)
                and row["target"] in (1, marker["members"][0]), "unbound reachability price or probe")
        available = row["status"] in ("achieved", "policy")
        require(row["available"] is available, "inconsistent admitted comparison")
        if available:
            require(row["first"] is not None and (
                (direct and row["target"] == 1 and row["status"] == "achieved" and row["preparation_rank"] is None
                 and row["first"] == row["command"]) or
                (not direct and row["status"] == "policy" and type(row["preparation_rank"]) is int
                 and row["preparation_rank"] > 0)), "changed experiment preparation")
            if "route" in row:
                require(row["first"] == marker["trail"][0]["action"]
                        and row["preparation_rank"] == len(marker["trail"]), "unbound delayed first action")
            if selected is None:
                selected, selected_route = row["command"], row.get("route")
        else:
            require(row["first"] is None and row["preparation_rank"] is None,
                    "unadmitted trial claimed a dispatch")
    require(review["selected"] == selected and review.get("route") == selected_route,
            "inferior or ineligible reachable probe")
    return selected


def checked_lift_dispatch(decision, event, *, cursors=None):
    """An obligation is not a dispatch. Link any offer to that exact public obligation."""
    problems = {}
    updates = {}
    origins = {}
    for o in decision.get("abstract_query_obligations") or ():
        gap = o["gap"]
        if gap["reason"] == "joint_lift_conflict":
            q = gap["query"]
            require(o["before_ref"] == event["before_ref"] and gap["action"] is None
                    and gap["state"] == q["inputs"][0]["state"], "different before or claimed dispatch")
            problems[o["goal"], semantic_digest(q)] = checked_lift_family(q)
            if q["version"] == 2:
                if "price" in gap or "family_audit_version" in decision:
                    require(measured_work(gap.get("price", {})), "missing scoped computation cost")
                origins[semantic_digest(q)] = (o["goal"], q)
                s = q["search"]
                require(q["scope"]["target"] == o["goal"], "different goal for the committed search")
                if cursors is not None:
                    prior = cursors.get(s["slot"]) or {}
                    expected = prior["slices"] + 1 if prior.get("identity") == s["identity"] else 1
                    require(s["slices"] == expected, "search without its previous confirmed receipt")
                updates[s["slot"]] = s
    if cursors is not None:
        for slot, s in updates.items():
            if s["cursor"]:
                cursors[slot] = dict(slices=s["slices"], identity=s["identity"])
            else:
                cursors.pop(slot, None)
    selected = {}
    for review in decision.get("lift_reviews", ()):
        ref = review["problem"]
        require(ref in origins, "review unrelated to current goal")
        goal, q = origins[ref]
        action = checked_lift_review(review, q, problems[goal, ref])
        binding = (action, review.get("route"))
        require(selected.setdefault(ref, binding) == binding, "inconsistent reachability on one prefix")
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
            if marker["version"] == 2:
                require(selected.get(marker["problem"]) == (marker["action"], marker.get("route")),
                        "missing authorized reachability review")
            require(probe_key(marker) in origin and origin[probe_key(marker)][0] == marker,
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
    require(probe_key(probe) in declared, "lost the original obligation")
    marker, rows = declared[probe_key(probe)]
    if "route" in probe:
        from scripts.v21_lift_trajectories import check_paid_trail
        check_paid_trail(probe, note.get("preparation"))
    require(probe == marker and len(rows) == len(note["comparisons"]), "changed group size")
    for support, comparison in zip(rows, note["comparisons"], strict=True):
        require(support["state"] == comparison["state"] and comparison["complete"] is True
                and support["reads"] == comparison["reads"] == sorted(comparison["versions"])
                and (marker["version"] == 1 or comparison["versions"].items() <= marker["versions"].items())
                and support["labels"] == sorted(semantic_digest(s) for s in comparison["successors"]),
                "changed the selected action's reply set")


def checked_lift_result(marker, rows, verdicts, direct, *, successor=None):
    members = [c["state"] for c in rows]
    require(len(members) > 2 and marker["members"] == members and len(set(members)) == len(members),
            "changed member order")
    survivors = [s for s, v in zip(members, verdicts, strict=True) if v != "counterexample"]
    remaining = [i for i, c in enumerate(marker["cores"], 1) if not survivors or set(c) <= set(survivors)]
    unread = "unknown" in verdicts
    result = dict(problem=marker["problem"], direct=direct, survivors=survivors, remaining=remaining, unread=unread,
                  unexplained=not survivors,
                  resolved=not unread and 0 < len(survivors) < len(members) and not remaining)
    if marker["version"] == 2:
        continuation = None
        if not unread and survivors and successor is not None:
            branches = [b for b in marker["after"]["branches"] if b["mask"] == 7
                        and b["labels"] == [semantic_digest(successor)]]
            require(len(branches) == 1 and branches[0]["survivors"] == survivors
                    and branches[0]["remaining"] == remaining, "measured branch changed its survivors")
            index = branches[0]["cell"]
            cell = marker["after"]["cells"][index-1]
            continuation = dict(cell=index, status=cell["status"], rank=cell["rank"], conflicts=cell["conflicts"],
                                successors=cell["states"], first=cell["tree"][-1]["action"] if cell["tree"] else None)
        result.update(continuation=continuation, control_achieved=None)
    return result
