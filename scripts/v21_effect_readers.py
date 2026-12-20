"""Rebuild per-use projections, experiment eligibility and response samples from public evidence."""
import hashlib

from scripts.v20_target_audit import require
from tests.bench.v14_computation_process import digest as wire_hash
from tests.bench.v14_numeric_process import components, digest, scoped_read


REASONS = {"competing_measurement_successors", "unresolved_joint_output", "incomplete_effect_binding",
           "competing_joint_outputs", "unresolved_joint_role_equality", "unresolved_condition",
           "learned_condition_unknown", "measurement_interaction_unproved"}


def requirements(effect):
    def use(kind, reason, lower=None, upper=None):
        return dict(port=effect["port"], kind=kind, reason=reason, lower=lower, upper=upper,
                    window="receipt" if kind == "maintain" else "final", phases=[])

    yield use("exact", "support_contrast" if effect["family"] == "translation" else "observed_value")
    if "contract" in effect or "value_contract" in effect:
        initial = effect["binding"]["before"]
        yield use("threshold", "nonempty", 1)
        yield use("interval", "no_increase", 0, initial)
        if initial > 0:
            yield use("maintain", "sampled_non_depletion", 1)


def _values(evidence, e):
    joint = evidence["joint"]
    if joint["complete"]:
        index = e["port"] - 1
        if "values" in joint["rows"][0]:
            return [row["values"][index] for row in joint["rows"]]
        start = sum(2 if f["family"] == "translation" else 1 for f in evidence["effects"][:index])
        return [r["row"][start:start+2] if e["family"] == "translation" else r["row"][start]
                for r in joint["rows"]]
    if e["expected"] is not None:
        return [e["expected"]]
    return [b["value"] for b in e["branches"] if b["applicable"] == "proven" and b["value"] is not None]


def predicate(q, v):
    if v is None or q["kind"] == "exact":
        return v
    require(type(v) is int, "Non-integral effect")
    return v >= q["lower"] and (q["upper"] is None or v <= q["upper"])


def pending_meter_goals(batch, decision, event, prior, receipt):
    """Rebuild eligible pixel goals from the actual pre-advancement and producer receipts."""
    if "meter_goal_version" not in batch:
        return ()
    from scripts.v14_control_qualification import (PROVEN, REFUTED, checked_public_goal_sources,
                                                   preparation_value)
    require(type(batch["meter_goal_version"]) is int and batch["meter_goal_version"] in (1, 2)
            and batch.get("effect_query_version") == 2,
            "Unsupported meter preparation protocol")
    producers = decision.get("goal_producers") or {}
    candidates = [g for g in producers.get("goals", ()) if g["preparation"]["kind"] == "joint_public_rows"
                  and preparation_value(g["preparation"], prior, g["goal_action"]) == REFUTED]
    if batch["transfer"] or not candidates:
        return ()
    present = [port for a in batch["attempts"] if a["request"]["use"] == "local_effect"
               for b in a["bindings"] for r in b["rejections"] if r["evidence"]
               if (port := meter_goal_port(r["evidence"])) is not None]
    if not present:
        return ()
    require(receipt is not None, "Meter preparation requires confirmed source receipts")
    from tests.bench.v14_numeric_process import checked_quantity_calibration
    checked = {}
    for port in present:
        checked_quantity_calibration(None, port["contract"], event, prior, checked, receipt=receipt)
    scoped = dict(goal_producers=dict(producers, goals=candidates))
    goals = []
    for goal in checked_public_goal_sources(scoped, event, prior, receipt).values():
        c, action = goal["preparation"], goal["goal_action"]
        first, second, *_ = goal["reads"]
        source, produced = receipt(first)
        outcome, _ = receipt(second)
        _, prepared = receipt(outcome["before_ref"])
        require(c["phase"] == "final" and c["columns"] == ["x", "y", "color"]
                and source["completion"] == "confirmed" and source["sequence"] < outcome["sequence"]
                and produced["game_id"] == prepared["game_id"] and produced["levels_completed"] == goal["source_level"]
                and preparation_value(c, produced, action) == preparation_value(c, prepared, action) == PROVEN,
                "Unwitnessed meter preparation rows")
        goals.append(goal)
    return goals


def meter_goal_port(evidence):
    joint = evidence["joint"]
    if (evidence["reason"] != "competing_measurement_successors" or not joint["complete"]
            or not joint["rows"] or joint["gap"] is not None):
        return None
    meters = [e for e in evidence["effects"] if e["family"] == "measurement"]
    if len(meters) != 1:
        return None
    e, = meters
    if "contract" not in e or e["expected"] is not None or not e["complete"]:
        return None
    return e


def meter_goal_requirements(evidence, goals, *, meter_version=2):
    """Use complete rows, never interval endpoints or a Cartesian product of readings."""
    e = meter_goal_port(evidence) if goals else None
    if e is None:
        return
    values = _values(evidence, e)
    if len(set(values)) < 2:
        return
    binding = e["contract"]["source"]["binding"]
    face = binding["face"]
    box = face["box"]
    width, height = box["width"], box["height"]
    length = max(width, height)
    for goal in goals:
        lower, upper = 0, length
        for x, y, color in goal["preparation"]["rows"]:
            i, j = x - box["x"], y - box["y"]
            if not (0 <= i < width and 0 <= j < height) or face["fill"] == binding["blank"]:
                break
            axis = i if width > height else j
            rank = length - axis if binding["from_end"] else axis + 1
            if color == face["fill"]:
                lower = max(lower, rank)
            elif color == binding["blank"]:
                upper = min(upper, rank - 1)
            else:
                break
        else:
            satisfying = [i for i, value in enumerate(values, 1) if lower <= value <= upper]
            if not satisfying or (meter_version < 2 and len(satisfying) != len(values)):
                continue
            query = dict(port=e["port"], kind="threshold" if upper == length else "interval",
                         lower=lower, upper=None if upper == length else upper, window="final", phases=[],
                         reason="goal_public_rows", goal=goal["definition"], joint=wire_hash(evidence["joint"]))
            if len(satisfying) != len(values):
                query.update(reason="distinguish_goal_rows", satisfying=satisfying)
            yield query


def projection(evidence, goals=(), *, meter_version=2):
    """The underlying dimensions and their joint source rows are checked by verify_dimension_evidence."""
    joint = evidence["joint"]
    compatible = (evidence["truth"] != "disproven" and joint["gap"] not in
                  {"duplicate_channel", "inconsistent_joint_binding", "unresolved_joint_output",
                   "unresolved_joint_role_equality"})
    records, deferred = [], []
    for e in evidence["effects"]:
        projected = _values(evidence, e) if compatible and e["binding"] is not None else []
        extra = (meter_goal_requirements(evidence, goals, meter_version=meter_version)
                 if goals and e["family"] == "measurement" and compatible and e["binding"] is not None else ())
        for q in (*requirements(e), *extra):
            values = projected if q["window"] == "final" else []
            answers = [predicate(q, x) for x in values]
            exact = q["kind"] == "exact"
            failing = [] if exact else [i for i, v in enumerate(answers, 1) if not v]
            complete = bool(values and e["complete"])
            value = answers[0] if complete and all(x == answers[0] for x in answers) else None
            gap = ("missing_binding" if e["binding"] is None else "incompatible_binding" if not compatible else
                   "requires_phases" if q["window"] != "final" else "open_branch" if not complete else
                   "different_answers" if value is None else None)
            output = deferred if "goal" in q else records
            output.append(dict(requirement=q, complete=complete, value=value,
                                guarantee=None if exact or not complete else not failing,
                                failing=failing, gap=gap))
    records.extend(deferred)
    return dict(answers=records, joint_complete=bool(joint["complete"] and records and
                all(a["complete"] for a in records)))


def probe_for(e, frame):
    binding = e["binding"]
    if binding is None:
        return None
    family = e["family"]
    if family == "translation" and e["expected"] and e["expected"] != [0, 0] and not binding.get("competing"):
        dx, dy = e["expected"]
        source = binding["support"]
        target = [[x + dx, y + dy, c] for x, y, c in source]
        if all(0 <= y < len(frame) and 0 <= x < len(frame[y]) for x, y, _ in target) and any(
                frame[y][x] != c for x, y, c in target):
            return dict(kind="support", source=source, target=target)
    if family in ("count", "measurement"):
        scope = e.get("value_contract", e.get("contract"))
        require(scope is not None, "Bound quantity missing its role scope")
        fields = {k: scope[k] for k in ("family", "instance", "unit", "capacity", "source", "before")}
        meters = scope["meters"] if family == "count" and not scope["source"]["include_displays"] else []
        alternatives = [dict(definition=b["definition"], value=b["value"]) for b in e["branches"]
                        if b["applicable"] == "proven" and b["value"] is not None]
        if "value_contract" in e:
            require("contract" not in e and fields["family"] == family and fields["before"] == binding["before"]
                    and fields["unit"] == binding["unit"] and fields["instance"] == binding["instance"]
                    and fields["capacity"] == binding["capacity"] and scope["meters"] == meters
                    and scoped_read(scope, frame, components(frame))[0] == fields["before"],
                    "Changed typed quantity scope")
        return dict(kind="quantity_samples", binding=dict(fields, meters=meters), alternatives=alternatives)
    if family in ("selection", "pigment"):
        return dict(kind=family, source=binding["support"])
    return None


def history_of(prior, context):
    previous = dict(id=prior["action_input"]["id"])
    if previous["id"] == 6:
        previous.update({k: prior["action_input"]["data"][k] for k in ("x", "y")})
    earlier = [[[len(f), len(f[0])], hashlib.sha256(bytes(x for c in zip(*f, strict=True) for x in c)).hexdigest()]
               for f in prior["frame"][:-1]]
    return dict(previous=previous, receipt=digest([context, earlier]))


def port_condition(condition, evidence, port):
    if not condition or "ports" not in condition:
        return condition
    require(len(condition["ports"]) == len(evidence["effects"]), "Missing effect condition")
    row = condition["ports"][port - 1]
    fields = {k: row[k] for k in ("rule", "command", "port", "support", "refuted", "unknown", "status", "branches")}
    if "origins" in row:
        from scripts.v21_contrast_origins import check_origins

        fields["origins"] = row["origins"]
        answers = {i: v for tag, v in (("support", True), ("refuted", False), ("unknown", None))
                   for i in row[tag]}
        check_origins(row["origins"], [t for branch in row["branches"] for t in branch["atoms"]],
                      dict(kind="port", rule=row["rule"], command=row["command"], slot=port),
                      condition["reads"], answers)
    labels = row["support"] + row["refuted"] + row["unknown"]
    require(row["rule"] == evidence["rule"] and row["port"] == port and row["command"] == evidence["command"]
            and len(labels) == len(set(labels)) and set(labels) <= set(condition["reads"])
            and row["version"] == wire_hash(fields), "Changed effect role, command, witnesses or definition")
    require(row["status"] in ("pending", "conflict", "insufficient", "fitted")
            and row["applicable"] in ("unknown_truth", "proven", "disproven")
            and (row["status"] == "fitted") == bool(row["branches"])
            and (row["branches"] or row["applicable"] == "unknown_truth"),
            "Unwitnessed per-effect prediction")
    for branch in row["branches"]:
        require(branch["atoms"] and branch["witnesses"] and set(branch["witnesses"]) <= set(row["support"])
                and row["refuted"], "Changed branch witnesses")
    return dict(version=row["version"], applicable=row["applicable"])


def verify_binding(b, batch, prior, readers, old, *, goals=()):
    duties, active, action = [], set(), b["action"]
    history = None
    for idx, rejection in enumerate(b["rejections"], 1):
        e = rejection["evidence"]
        if not e or rejection["reason"] not in REASONS:
            require("plan" not in rejection, "Experiment outside a rejected effect")
            continue
        if history is None:
            history = history_of(prior, batch["context"])
        ports = []
        condition = rejection["condition"]
        require(condition is None or (condition["version"] and set(condition["reads"]) <= set(b["reads"])),
                "Lost the effect condition or its dependencies")
        for effect in e["effects"]:
            probe = probe_for(effect, prior["frame"][-1])
            key = None
            if probe is not None:
                key = wire_hash(dict(before=batch["before"], action=action, probe=probe))
                require(key in readers and readers[key]["action"] == action, "Missing public reader")
            local = port_condition(condition, e, effect["port"])
            scope = wire_hash(dict(context=batch["context"], action=action, key=rejection["key"], condition=local,
                                   rule=e["rule"], references=e["references"], port=effect["port"],
                                   signature=effect["signature"], binding=effect["binding"], expected=effect["expected"],
                                   branches=effect["branches"], reads=effect["reads"], program=effect.get("expression"),
                                   revision=effect.get("search", {}).get("grammar_revision"),
                                   correlation=e["joint"].get("revision"), probe=probe))
            ports.append(dict(scope=scope, reader=key))
        plan = dict(ports=ports, projection=projection(e, goals, meter_version=batch.get("meter_goal_version", 0)))
        used = {a["requirement"]["goal"] for a in plan["projection"]["answers"] if "goal" in a["requirement"]}
        require(all(set(g["reads"]) <= set(b["reads"]) for g in goals if g["definition"] in used),
                "Missing meter preparation reads")
        require("plan" in rejection and wire_hash(rejection["plan"]) == wire_hash(plan),
                "Conditional effect projection changed")
        for i, answer in enumerate(plan["projection"]["answers"], 1):
            q = answer["requirement"]
            port = ports[q["port"] - 1]
            key = wire_hash(dict(scope=port["scope"], requirement=q))
            attempt = wire_hash(dict(key=key, history=history))
            answered = old.get("resolved", {}).get(key)
            paid = old.get("tried", {}).get(attempt)
            saved = None
            if batch.get("effect_query_version") == 2 and answered and port["reader"]:
                record = old["effect_answers"][key]
                expected = True if q["reason"] == "support_contrast" else answer["value"]
                verdict = ("observed" if expected is None else
                           "supported" if record["value"] == expected else "refuted")
                if record["verdict"] == verdict:
                    require(answered in b["reads"], "Rechecked effect omitted its confirmed source")
                    saved = record
                else:
                    answered = paid = None
            status = ("unbound" if not port["reader"] else "resolved" if answered else
                      "waiting" if paid else "due")
            if status == "due":
                active.add(port["reader"])
            previous = answered or paid
            if status == "unbound" and batch.get("effect_query_version") == 2:
                previous = None
            duty = dict(rejection=idx, use=i, key=key, attempt=attempt, status=status, previous=previous)
            if saved:
                duty["rechecked"] = saved
            duties.append(duty)
    if duties:
        require(wire_hash(b.get("history")) == wire_hash(history) and wire_hash(b.get("duties")) == wire_hash(duties)
                and b["readers"] == sorted(active), "Effect service lost its wake-up, role or prior response")
    else:
        require("duties" not in b and "history" not in b, "Unjustified effect duties")


def read_effect(probe, prior, response):
    kind = probe["kind"]
    if kind == "quantity_samples":
        scope = probe["binding"]
        def read(frame):
            return scoped_read(scope, frame, components(frame) if scope["family"] == "count" else ())[0]
        values = ([read(f) for f in response["frame"]] if read(prior["frame"][-1]) == scope["before"] else
                  [None] * len(response["frame"]))
        final = values[-1]
        excluded = sorted({a["definition"] for a in probe["alternatives"]
                           if final is not None and a["value"] != final})
        status = ("unread" if final is None else "observed" if not excluded else
                  "separated" if any(p["value"] == final for p in probe["alternatives"]) else "neither")
        return dict(status=status, value=values, excluded=excluded)
    groups = components(response["frame"][-1])
    if kind == "selection":
        from scripts.v14_public_validation import bound_enclosure_targets
        targets = bound_enclosure_targets(groups)
        value = [min(c) for c in zip(*targets[0])] if len(targets) == 1 else None
    else:
        require(kind == "pigment", "Unknown public port")
        cells = {(x, y) for x, y, _ in probe["source"]}
        matches = [color for color, points in groups if points == cells]
        value = matches[0] if len(matches) == 1 else None
    return dict(status="observed" if value is not None else "unread", value=value, excluded=[])


def read_samples(q, values):
    indices = (range(len(values)) if q["window"] == "receipt" else q["phases"] if q["window"] == "indexed"
               else [len(values) - 1])
    absent, failing, value = [], [], None
    for i in indices:
        actual = predicate(q, values[i]) if 0 <= i < len(values) else None
        if actual is None:
            absent.append(i)
        elif q["kind"] != "maintain":
            value = actual
        elif not actual:
            failing.append(i)
    if q["kind"] == "maintain":
        value = False if failing else True if indices and not absent else None
    return dict(value=value, absent=absent, failing=failing)


def match_rows(evidence, measured):
    known = sorted(measured)
    joint = evidence["joint"]
    if not known or not joint["complete"] or not joint["rows"]:
        return dict(known=known, matching=[], verdict="unknown")
    columns = {p: _values(evidence, evidence["effects"][p - 1]) for p in known}
    matched = [i + 1 for i in range(len(joint["rows"])) if all(
        columns[p][i] == measured[p] for p in known)]
    verdict = ("incompatible" if not matched else "compatible" if len(known) == len(evidence["effects"]) else
               "partial")
    return dict(known=known, matching=matched, verdict=verdict)


def settle_effects(row, b, local, status_of):
    by_id = {obs["id"]: obs["value"] for obs in local}
    checks, remaining, measured = [], [], {}
    for i, task in enumerate(b["duties"], 1):
        if task["status"] == "resolved":
            continue
        if task["status"] != "due":
            remaining.append(i)
            continue
        rejected = b["rejections"][task["rejection"] - 1]
        plan = rejected["plan"]
        exact = measured.setdefault(task["rejection"], {})
        answer = plan["projection"]["answers"][task["use"] - 1]
        q = answer["requirement"]
        port = q["port"] - 1
        raw = by_id[plan["ports"][port]["reader"]]
        support = q["reason"] == "support_contrast"
        if raw is None or support:
            reading = dict(value=None if raw is None else raw["moved"] and not raw["original"], absent=[], failing=[])
        else:
            numeric = rejected["evidence"]["effects"][port]["family"] in ("count", "measurement")
            reading = read_samples(q, raw if numeric else [raw])
        expected = True if support else answer["value"]
        verdict = ("unread" if reading["value"] is None else "observed" if expected is None else
                   "supported" if expected == reading["value"] else "refuted")
        if verdict == "unread":
            remaining.append(i)
        elif q["kind"] == "exact" and not support:
            exact[q["port"]] = reading["value"]
        elif q["reason"] == "distinguish_goal_rows":
            # Only this intervention's sampled length identifies rows.
            exact[q["port"]] = raw[-1]
        check = dict(duty=i, **reading, verdict=verdict)
        condition = rejected.get("condition")
        if q["kind"] == "exact" and condition and "ports" in condition:
            p = port_condition(condition, rejected["evidence"], port + 1)
            check.update(condition_version=p["version"], forecast=(
                "abstained" if p["applicable"] != "proven" else
                "unknown" if verdict in ("observed", "unread") else verdict))
        checks.append(check)
    information = any(c["verdict"] != "unread" for c in checks)
    status = ("partial" if information else "unresolved") if remaining else status_of(local, False)
    if not remaining and information and status == "unresolved":
        status = "observed"
    joint = [dict(rejection=i, **match_rows(b["rejections"][i-1]["evidence"], values))
             for i, values in sorted(measured.items())]
    return dict(id=row["id"], readers=b["readers"], status=status, information=information,
                complete=not remaining, remaining=remaining, checks=checks, joint=joint)
