"""Independent write-capacity and per-command proof checks before program adoption."""
from collections import Counter

from scripts.v14_public_prefix import receipt_boundary
from tests.bench.v14_computation_process import action_key, frame_identity
from tests.bench.v14_numeric_process import components


def require(ok, reason):
    if not ok:
        raise ValueError("Goal regression " + reason)


def condition(row):
    return row["query"].get("preparation", {})


def needs(row, frame):
    c = condition(row)
    kind = c.get("kind")
    if kind in ("observed_context", "admissible_contact"):
        return "no_successor_menu"
    if kind == "solid_rectangle":
        x, y, u, v = c["box"]
        if not (0 <= x <= u < len(frame[0]) and 0 <= y <= v < len(frame)):
            return "outside_frame"
        points = ((i, j, c["color"]) for i in range(x, u+1) for j in range(y, v+1))
    elif kind in ("joint_public_rows", "role_output"):
        points = c["rows" if kind == "joint_public_rows" else "role"]
    else:
        return []
    out = set()
    for x, y, color in points:
        if not (0 <= x < len(frame[0]) and 0 <= y < len(frame) and 0 <= color <= 255):
            return "outside_frame"
        if frame[y][x] != color:
            out.add((x, y, color))
    return sorted(out)


def bind_meter(source, meters):
    for names in (("box", "source", "fill", "rim", "blank", "from_end"),
                  ("box", "fill", "rim", "blank", "from_end")):
        for meter in meters:
            if all(meter[k] == source[k] for k in names):
                return meter

    def layout(m):
        w, h = m["box"][2:]
        return w, h, m["from_end"]

    matches = [m for m in meters if layout(m) == layout(source)]
    return matches[0] if len(matches) == 1 else None


def profile_status(inputs, frame, meters, pixels):
    if not pixels:
        return "not_screened", []
    if set(inputs["writers"]) - {"pigment", "selection", "translation", "count", "measurement"}:
        return "unknown_writer", []
    patch = inputs["change"]
    if patch is None:
        return "missing_patch", []
    if not inputs["complete"]:
        return "incomplete_condition", []
    if patch["shape"] != [len(frame), len(frame[0])]:
        return "wrong_shape", []
    for x, y, old, _ in patch["fixed"]:
        if not (0 <= x < len(frame[0]) and 0 <= y < len(frame) and frame[y][x] == old):
            return "fixed_mismatch", []
    strips = []
    for source in inputs["measurements"]:
        if not source:
            return "no_meter_source", []
        meter = bind_meter(source, meters)
        if meter is None:
            return "unbound_meter", []
        strips.append(meter)
    return "available", strips


def missing_write(writes, patch, strips, frame):
    def covers(meter, x, y, color):
        i, j, w, h = meter["box"]
        return i <= x < i+w and j <= y < j+h and color in (meter["fill"], meter["blank"])

    fixed = {(x, y, color) for x, y, _, color in patch["fixed"]}
    available = Counter((old, new) for _, _, old, new in patch["moving"])
    used = Counter()
    for x, y, color in writes:
        if (x, y, color) in fixed or any(covers(m, x, y, color) for m in strips):
            continue
        key = frame[y][x], color
        used[key] += 1
        if used[key] > available[key]:
            return dict(x=x, y=y, old=key[0], color=color, required=used[key], capacity=available[key])
    return None


def check_profiles(batch, frame, pending):
    from scripts.v14_public_validation import semantic_digest

    profiles = batch["profiles"]
    require(set(profiles) == {rule["profile"] for rule in batch["rules"]}, "unbound write profile")
    typed = {i for i in pending if condition(batch["inputs"][i-1]).get("kind") == "joint_effect_values"}
    writes = {i: needs(batch["inputs"][i-1], frame) for i in pending if i not in typed}
    for identity, profile in profiles.items():
        original = profile["inputs"]
        require(semantic_digest(original) == identity and
                original["writers"].count("measurement") == len(original["measurements"]), "changed write signature")
        reason, strips = profile_status(original, frame, batch["context"]["meters"], bool(writes))
        accepted, exclusions = [], []
        for target in pending:
            if target in typed or reason == "unknown_writer":
                accepted.append(target)
                continue
            wanted = writes[target]
            why = wanted if isinstance(wanted, str) else reason
            missing = None
            if why == "available":
                missing = missing_write(wanted, original["change"], strips, frame)
                if missing is None:
                    accepted.append(target)
                    continue
                why = "insufficient_writes"
            exclusions.append(dict(target=target, reason=why, missing=missing))
        require(profile == dict(inputs=original, reason=reason, accepted=accepted, exclusions=exclusions),
                "discarded a viable pair or lost a necessary-condition witness")
    return typed


def expanded(menu, limit, frame):
    from scripts.v14_public_validation import bound_enclosure_targets

    def anchor(cells):
        return min(x for x, _ in cells), min(y for _, y in cells)

    def offsets(cells):
        i, j = anchor(cells)
        return frozenset((x-i, y-j) for x, y in cells)

    result = []
    for code in menu:
        if code != 6:
            result.append([code, -1, -1])
            continue
        groups = components(frame)
        targets = set(bound_enclosure_targets(groups))
        patterns = {offsets(t) for t in targets}
        ordered = sorted((cells for _, cells in groups), key=lambda s:
                         (s in targets, offsets(s) not in patterns, len(s), anchor(s), min((y, x) for x, y in s)))
        points = list(dict.fromkeys(min(group) for group in ordered)) or [(0, 0)]
        result.extend([6, x, y] for x, y in points[:limit])
    return result


def typed_established(condition_rows, rows):
    for wanted in condition_rows:
        values = [r["value"] for r in rows if r["interface"] == wanted["interface"] and r["operand"] == wanted["operand"]]
        if not values or any(v != wanted["value"] for v in values):
            return False
    return bool(condition_rows)


def validate_evaluation(batch, trial, index, command, typed):
    rule = batch["rules"][index-1]
    accepted = batch["profiles"][rule["profile"]]["accepted"]
    key = batch["commands"][command-1]
    require(trial["index"] == index and trial["command"] == command and
            trial["requests"] == len(accepted) and trial["executions"] == 1,
            "changed the action or model scope while reusing a result")
    states = {"proven", "disproven", "unknown_truth"}
    require(trial["base"] in states and (trial["gate"] in states if trial["base"] == "proven"
                                        else trial["gate"] is None), "missing gate or changed base")
    if trial["base"] != "proven" or trial["gate"] == "proven":
        require(not trial["bindings"] and not trial["projected"] and not trial["typed"], "reused a blocked producer")
    require(not trial["projected"] or any(i not in typed for i in accepted), "invented a pixel projection")
    contract = trial["contract"]
    if not trial["bindings"]:
        require(contract is None, "invented an unconsumed contract")
        return
    require(contract["rule"] == rule["rule"] and contract["version"] == rule["version"]
            and action_key(contract["action"]) == key and contract["gate"] == trial["gate"]
            and set([rule["source"], *rule["counterexamples"]]) <= set(contract["reads"])
            and bool(contract["rows"]) == trial["typed"], "lost a producer version, command or counterexample")
    targets = [b["target"] for b in trial["bindings"]]
    require(targets == sorted(set(targets)) and set(targets) <= set(accepted), "bound a duplicate or rejected goal")
    for binding in trial["bindings"]:
        i = binding["target"]
        row = batch["inputs"][i-1]
        keys = binding["establishes"]
        require(keys and len(set(keys)) == len(keys) and all(row["initial"][k] != "proven" for k in keys),
                "producer reused a previously satisfied relation")
        if i in typed:
            require(typed_established(condition(row)["rows"], contract["rows"]), "spliced typed ports across rules")
        else:
            require(trial["projected"], "pixel relation has no complete projection")


def check_programs(batch, pending, menu, arb):
    issued = {}
    for trial in batch["evaluations"]:
        for binding in trial["bindings"]:
            proof = trial["contract"]
            key = (binding["target"], proof["rule"], tuple(action_key(proof["action"])))
            issued[key] = binding["establishes"]
    for p in batch["programs"]:
        require(p["target"] in pending and p["step"] > 0 and (p["action"] is None or
                p["established"] and p["action"]["id"] in menu), "ineligible program start")
        producer = p["producer"]
        if producer is not None:
            key = (p["target"], producer["rule"], tuple(action_key(producer["action"])))
            require(p["established"] and producer["establishes"] and set(producer["establishes"]) <=
                    set(issued.get(key, ())), "attempted to consume a different goal or action")
        if p["action"] is None:
            require(p["subject"] is None and not p["votes"], "fabricated a program service")
            continue
        require(arb is not None, "no program arbitration")
        service, purpose = p["subject"]
        require(service[1] == p["definition"] and service[3] == p["step"] and
                purpose[0] == "establishes_goal_relation", "different program or cursor")
        ranked = arb.get("ranking_ready", arb["ready"])
        choice = arb["choice"]
        votes = []
        for c in arb["candidates"]:
            if c["source"] != "program" or c["action"] != p["action"] or c["subject"] != p["subject"]:
                continue
            same = c["action"] == choice["action"]
            q = c["question"]
            votes.append(dict(question=q, ready=c["ready"], ranked=c["ready"] and q in ranked,
                              selected=same and choice["source"] == "program" and choice["question"] == q,
                              served=same and c["ready"] and q in arb["served"]))
        require(p["votes"] == votes, "different program candidate, ballot or final service")


def verify_batch(batch, prior, before, choice, history, limit, arbitration=None):
    if not batch["inputs"]:
        require(type(batch["programs_pending"]) is bool and type(batch["version"]) is int and batch ==
                dict(version=1, context=dict(before=before), programs_pending=batch["programs_pending"], inputs=[]),
                "unbound record without producer inputs")
        return dict(pairs=0, retained=0, excluded=0, commands=0, evaluations=0, bindings=0)
    frame = prior["frame"][-1]
    ctx = batch["context"]
    require(type(batch["version"]) is int and batch["version"] == 1 and type(batch["programs_pending"]) is bool
            and ctx["before"] == before and ctx["frame"] == frame_identity(frame)[1]
            and ctx["available_actions"] == prior["available_actions"] and ctx["coordinates"] == limit
            and ctx["history"] == history and ctx["successor_menu"] is None,
            "input came from another frame, menu, history or projection interface")
    require(batch["selected"] == {k: choice[k] for k in ("question", "action", "source")},
            "altered the actual question or command")
    inputs = batch["inputs"]
    pending = []
    for i, row in enumerate(inputs, 1):
        initial = row["initial"]
        require(row["explicit"] is (row["query"]["relation"] == "distance_to_marker")
                and (not row["explicit"] or i == 1) and initial and
                set(initial.values()) <= {"proven", "disproven", "unknown_truth"}, "changed an initial binding")
        if any(s != "proven" for s in initial.values()):
            pending.append(i)
    require(batch["pending"] == pending and (batch["programs_pending"] or not inputs) and
            (pending or not batch["rules"] and not batch["programs"]), "changed pending inputs")
    typed = check_profiles(batch, frame, pending)
    active = {}
    identities = set()
    for i, rule in enumerate(batch["rules"], 1):
        require(rule["code"] in prior["available_actions"] and rule["version"].startswith("mechanism-")
                and rule["rule"] not in identities, "duplicate rule or illegal action")
        identities.add(rule["rule"])
        if batch["profiles"][rule["profile"]]["accepted"]:
            active.setdefault(rule["code"], []).append(i)
    menu = [code for code in prior["available_actions"] if code in active]
    require(batch["commands"] == expanded(menu, limit, frame), "filtered the wrong complete command")
    attempts = iter(batch["evaluations"])
    for command, key in enumerate(batch["commands"], 1):
        for index in active[key[0]]:
            trial = next(attempts, None)
            require(trial is not None, "missing evaluation")
            validate_evaluation(batch, trial, index, command, typed)
    require(next(attempts, None) is None, "extra evaluation")
    check_programs(batch, pending, prior["available_actions"], arbitration)
    accepted = sum(len(batch["profiles"][rule["profile"]]["accepted"]) for rule in batch["rules"])
    pairs = len(pending) * len(batch["rules"])
    return dict(pairs=pairs, retained=accepted, excluded=pairs-accepted, commands=len(batch["commands"]),
                evaluations=len(batch["evaluations"]), bindings=sum(len(t["bindings"]) for t in batch["evaluations"]))


class GoalProducerAudit:
    def __init__(self, session, config):
        version = session.get("goal_batch_version", 0)
        require(type(version) is int and version in (0, 1), "unknown producer version")
        self.enabled = bool(version and not session.get("frozen"))
        self.history = []
        self.limit = config.get("search", {}).get("max_action_coordinates", 4096)
        self.explicit = "goal" in config.get("planning", {})

    def reset(self):
        self.history = [0]

    def consume(self, decision, event, prior, response, raw_dispatch):
        require(("goal_batch" in decision) == (self.enabled and not raw_dispatch), "lost actual input census")
        if not self.enabled:
            return
        if not raw_dispatch:
            batch = decision["goal_batch"]
            arb = decision["task_arbitration"]
            verify_batch(batch, prior, event["before_ref"], arb["choice"], self.history, self.limit, arb)
            if batch["programs_pending"]:
                goals = [r["query"] for r in batch["inputs"] if not r["explicit"]]
                require(goals == (decision.get("goal_producers") or {}).get("goals", [])
                        and (self.explicit or all(not r["explicit"] for r in batch["inputs"])),
                        "changed shared input sequence or introduced an explicit goal")
        frame = prior["frame"][-1]
        if (receipt_boundary(event, prior, response) == "continuous" and (event["action"]["id"] == 7 or
                response["state"] == "NOT_FINISHED" and
                all((len(f), len(f[0])) == (len(frame), len(frame[0])) for f in response["frame"]))):
            self.history.append(event["action"]["id"])
        else:
            self.history.clear()
