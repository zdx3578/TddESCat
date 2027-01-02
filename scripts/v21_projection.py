"""Independent replay of pre-dispatch finite projections and their use in ranking."""
from collections import defaultdict
from itertools import groupby
import json

from scripts.v21_action_category import integer, require


def command(p):
    a = p["action"]
    return a["id"], a.get("x", -1), a.get("y", -1)


class RepeatedInputs:
    """Read only confirmed links. RESET starts an independent episode."""

    def __init__(self):
        self.last = None
        self.blob = None
        self.segment = 0
        self.history = defaultdict(lambda: defaultdict(list))
        self.events = {}

    def append(self, event, outcome=None):
        ref, blob = event["event_id"], event["response_blob"]
        require(event["before_ref"] == self.last and event["completion"] == "confirmed" and ref not in self.events,
                "noncausal replay source")
        key = command(event)
        if key[0]:
            require(self.last is not None and outcome is not None, "missing input or receipt")
            self.history[self.blob][key].append(ref)
            result = (outcome["state"], outcome["levels_completed"])
        else:
            self.segment += 1
            result = None
        self.events[ref] = (self.last, self.blob, key, blob, self.segment, result)
        self.last, self.blob = ref, blob

    def project(self, before, level):
        require(before == self.last, "stale replay projection")
        rows = []
        for key, events in sorted(self.history.get(self.blob, {}).items()):
            outputs = {self.events[ref][3] for ref in events}
            if len(outputs) == 1:
                rows.append(dict(command=list(key), sources=events.copy(), response=outputs.pop(),
                                 loss=self.events[events[0]][5] == ("GAME_OVER", level)))
        return dict(version=1, before=before, input=self.blob, rows=rows) if rows else None

    def check(self, arb, before, level, public):
        from scripts.v14_public_prefix import public_blob
        from tests.bench.v14_computation_process import digest

        expected = self.project(before, level)
        require(digest(arb["repeated_inputs"]) == digest(expected), "wrong prior input, command or receipt")
        tickets = set()
        models = {}
        for row in arb["passive_history"]:
            ref, column = row["model"], row["column"]
            ticket = digest(dict(model_ref=ref, column=column, before_ref=before))
            require(ticket == row["ticket"] and ticket not in tickets and type(column) is int and column >= 0,
                    "stale or duplicate passive test")
            tickets.add(ticket)
            if ref not in models:
                models[ref] = json.loads(public_blob(public, ref))["spectral"]["tests"]
            test = models[ref][column]
            left, right = row["source"], row["reproduction"]
            require(test["source"]["counterexample"] == left[-1] and len(left) > 1 and
                    self.events[left[-1]][4] != self.events[right[-1]][4], "missing independent source")
            for path in (left, right):
                require(self.events[path[0]][1] == self.blob, "changed input for passive test")
                for i, (event, step) in enumerate(zip(path, test["steps"], strict=True)):
                    prior, source, key, result, _, _ = self.events[event]
                    require((not i or prior == path[i-1]) and key[0] and ":".join(map(str, key)) == step[0] and
                            {self.events[r][3] for r in self.history[source][key]} == {result},
                            "broken, changed or ambiguous passive history")
        if tickets:
            for p in arb["candidates"]:
                if p["source"] == "relation" and p["reason"] == "test_history_response":
                    h = (p["subject"][4] or {}).get("history") or {}
                    require(h.get("ticket") not in tickets, "passive test entered arbitration")


def optional_observation(p):
    if (p["source"] not in ("intervention", "base") or p["control"] or p["unvisited"] or p["unit"] != "observation"
            or any(key in p for key in ("operational_probe", "endpoint_repetition", "generated_probe",
                                        "control_use", "control_recheck", "policy_conflict_probe",
                                        "goal_continuation", "visual_continuation", "permutation_probe",
                                        "slot_probes", "pulse_probe", "operator_probe"))):
        return False
    common = p.get("common_probe")
    return common is None or (common.get("supplied") is False and common.get("question_supported") is False)


def prefer_unseen(offers, priority, ready, arb):
    """Keep observations and votes. Only defer leadership to a fresh command."""
    proof = arb.get("repeated_inputs")
    if not proof or arb.get("branch_continuations"):
        return offers, priority
    known = {tuple(row["command"]) for row in proof["rows"]}
    allowed = [p for p in offers if p["question"] in ready]
    if not any(command(p) not in known for p in allowed):
        return offers, priority
    protected = {command(p) for p in allowed if not optional_observation(p)}
    postpone = {tuple(row["command"]) for row in proof["rows"] if row["loss"]} - protected
    if not any(p["question"] in priority and command(p) in postpone for p in allowed):
        return offers, priority
    kept = [p for p in offers if command(p) not in postpone]
    return kept, priority if any(p["question"] in priority for p in kept) else ready


def project_exploration(offers, priority, ready, arbitration):
    proof = arbitration.get("revisits")
    if (not proof or not proof["resolved"] or arbitration.get("branch_continuations")
            or arbitration.get("history_continuations")):
        return offers, priority
    resolved = set(map(tuple, proof["resolved"]))

    reproduced = set(map(tuple, proof.get("reproduced", ())))
    fresh = reproduced and any(p["question"] in ready and command(p) not in resolved for p in offers)

    def pending_history(p):
        if p["source"] != "relation" or p["reason"] != "test_history_response":
            return False
        subject = p.get("subject", ())
        h = (subject[4] or {}).get("history") if len(subject) >= 5 else None
        return not (fresh and command(p) in reproduced and isinstance(h, dict) and h.get("ticket") is not None
                    and h.get("continuation") is False and h.get("window", 0) > 1
                    and h.get("changed_action") is False and h.get("controlled_requirement") is None
                    and h.get("answer") == "unknown")

    def retained(p):
        return (command(p) not in resolved or p["control"] or p["source"] == "repeat_confirmation"
                or pending_history(p)
                or (p.get("generated_probe") or {}).get("fresh") is True
                or any(k in p for k in ("common_probe", "endpoint_repetition", "permutation_probe",
                                        "goal_continuation", "visual_continuation")))

    if all(retained(p) for p in offers if p["question"] in priority):
        return offers, priority
    kept = list(filter(retained, offers))
    for domain in (priority, ready):
        if any(p["question"] in domain for p in kept):
            return kept, domain
    return offers, priority


def partition(rows):
    """Direct finite sets, independent of GAP's ordered paths and enumeration."""
    fibres = defaultdict(set)
    immediate, reps = set(), {}
    projection = []
    for i, (key, readout, successor) in enumerate(rows, 1):
        fibres[key].add((readout, successor))
        immediate.add((key, readout))
        projection.append(reps.setdefault((key, readout, successor), i))
    conflicts = {k for k in fibres if len(fibres[k]) > 1}
    return dict(blocks=len(fibres), classes=len(reps), common=len(rows)-len(immediate),
                conflicts=len(conflicts)), projection, conflicts


def verify_endpoints(arb):
    trace = arb.get("endpoint_projections")
    require(isinstance(trace, list), "Missing native candidate projection")
    questions = defaultdict(list)
    for p in arb["candidates"]:
        if p["source"] != "endpoint" or p["reason"] != "test_endpoint_transform":
            continue
        subject = p["subject"]
        obligation = subject[4]
        if not obligation or "endpoint_variable" not in obligation:
            continue
        key = command(p)
        variable = obligation["endpoint_variable"]
        models = obligation["models"]
        ids = tuple(m["definition"] for m in models)
        versions = tuple(m["version"] for m in models)
        require(ids and tuple(subject[1]) == key and subject[0] == p["reason"]
                and p["comparison_domain"]["target"] == [variable, list(ids)],
                "Endpoint projection lost its binding")
        questions[key].append(((variable[0] == "reading", len(ids)), ids, versions))
    for proof in trace:
        require(isinstance(proof, dict) and set(proof) == {
            "action", "questions", "blocks", "classes", "common", "conflicts", "trials",
            "measurements", "original", "indexed", "visited"
        } and all(integer(v) and v >= 0 for k, v in proof.items() if k != "action")
                and isinstance(proof["action"], list) and len(proof["action"]) == 3
                and all(map(integer, proof["action"])), "Malformed candidate projection")
        rows = questions.pop(tuple(proof["action"]), ())
        sizes = (proof["trials"], proof["measurements"])
        expected, _, _ = partition(rows)
        require(rows and len(rows) == proof["questions"] and all(proof[k] == v for k, v in expected.items())
                and proof["original"] == sum(sizes[r[0][0]] for r in rows)
                and proof["indexed"] == sum(sizes[k] for k in {r[0][0] for r in rows})
                and proof["visited"] <= sum(sizes[r[0][0]] for r in set(rows)),
                "Wrong candidate quotient or projection workload")
    require(not questions, "Missing endpoint projection")


def public_state(obs):
    return (obs["state"], obs["levels_completed"], obs["win_levels"],
            tuple(obs["available_actions"]), obs.get("full_reset"))


class ProjectionAudit:
    def __init__(self):
        self.edges = defaultdict(list)

    def verify(self, arb, ticket, event, prior, slot, segment):
        require(isinstance(arb, dict) and "revisits" in arb, "Missing native abstraction review")
        verify_endpoints(arb)
        # The source domain is fixed by game, level, dimensions, public
        # state, legal menu and *all* pre-action pixels. Bind every command.
        edges = sorted(self.edges.get((slot[:-1], public_state(prior)), ()), key=lambda x: x[0])
        actual = arb["revisits"]
        if not edges:
            require(actual is None, "Revisit without a prior public source")
            return
        stats, representative, split = partition([e[:3] for e in edges])
        resolved, reproduced = [], []
        for key, fibre in groupby(edges, key=lambda e: e[0]):
            segments = {r[3] for r in fibre}
            if key not in split and (segment in segments or len(segments) > 1):
                resolved.append(list(key))
                if len(segments) > 1:
                    reproduced.append(list(key))
        expected = dict(version=1, before=event["before_ref"], sources=[e[4] for e in edges], **stats,
                        representative=representative, failed=[int(e[0] in split) for e in edges], resolved=resolved)
        if ticket.get("version", 0) >= 55:
            expected.update(version=2, reproduced=reproduced)
        require(json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)
                and set(expected["sources"]) <= set(ticket["reads"]), "Unproved abstraction or missing revisit")

    def observe(self, slot, prior, response, segment, frames, ref):
        self.edges[slot[:-1], public_state(prior)].append(
            (slot[-1], frames, (frames[-1], public_state(response)), segment, ref))


def continuation_review(rows):
    """Recompute ordered successor refinement from finite rows, without GAP."""
    blocks = [set(range(len(rows)))]
    labels = [1] * len(rows)
    work = set(blocks[0])
    rounds = [1] if rows else []
    proof, examined = [], 0
    incoming = defaultdict(set)
    for i, row in enumerate(rows):
        for j in row:
            if j > 0:
                incoming[j - 1].add(i)
    while work:
        examined += len(work)
        active = sorted({labels[i] for i in work if len(blocks[labels[i] - 1]) > 1})
        work = set()
        observations, groups = [], defaultdict(lambda: defaultdict(set))
        for label in active:
            for i in sorted(blocks[label - 1]):
                immediate = tuple(min(1, j) for j in rows[i])
                future = tuple(labels[j - 1] if j > 0 else j for j in rows[i])
                observations.append((label, immediate, future))
                groups[label][future].add(i)
        if observations:
            stats, _, _ = partition(observations)
            proof.append(dict(members=len(observations), **stats))
        for label, children in groups.items():
            ordered = sorted(children.values(), key=lambda b: (-len(b), min(b)))
            blocks[label - 1] = ordered[0]
            for child in ordered[1:]:
                blocks.append(child)
                for i in child:
                    labels[i] = len(blocks)
                    work.update(incoming[i])
        if len(blocks) != rounds[-1]:
            rounds.append(len(blocks))
    # Test every transition of every fibre independently at the fixed point.
    classes = {(label, tuple(labels[j - 1] if j > 0 else j for j in row))
               for label, row in zip(labels, rows, strict=True)}
    require(len(classes) == len(set(labels)), "Control projection lost a successor")
    return dict(native_partition=proof, rounds=rounds, classes=len(classes), domain=len(rows),
                partition_checks=examined)


def verify_continuation(plan):
    from scripts.v21_inverse_actions import canonical
    holding = (plan.get("purpose") or {}).get("holding")
    if holding is None:
        return
    question, moves = plan["question"], plan["moves"]
    targets = tuple(question["targets"])
    sizes = [len(c["start"]) for c in question.get("components", [question])]
    n = len(plan["sites"])
    require(sum(sizes) == len(targets) > 1 and len(set(targets)) == len(targets)
            and all(1 <= t <= n for t in targets) and canonical(targets, sizes) == targets
            and moves and all(sorted(m) == list(range(1, n + 1)) for m in moves),
            "Invalid control menu or role binding")
    roles = []
    for size in sizes:
        roles.extend([slice(len(roles), len(roles) + size)] * size)
    states = {}
    for i in range(len(targets)):
        for x in range(1, n + 1):
            if x not in targets:
                state = canonical(targets[:i] + (x,) + targets[i + 1:], sizes)
                states.setdefault(state, (len(states) + 1, i))
    rows = []
    for state, (_, missing) in states.items():
        row = []
        for move in moves:
            after = canonical((move[x - 1] for x in state), sizes)
            if any(t not in after[roles[i]] for i, t in enumerate(targets) if i != missing):
                row.append(-1)
            else:
                row.append(0 if after == targets else states[after][0])
        rows.append(row)
    expected = continuation_review(rows)
    require(json.dumps({k: holding.get(k) for k in expected}, sort_keys=True)
            == json.dumps(expected, sort_keys=True), "Invalid native control partition")
