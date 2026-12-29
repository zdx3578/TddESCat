"""Ordered public timing, occupied lines and unclaimed facts. No planner or score inputs."""
from functools import lru_cache
import json

from scripts.v14_public_prefix import (continuous_history, public_blob, read_public_prediction, receipt_boundary)
from scripts.v14_public_validation import checked_spatial_probe, spatial_role_binding
from scripts.v21_phase_occupation import occupation
from scripts.v21_response_clocks import face, phase_changes, predict_clocks, retained, trace
from scripts.v21_response_operator import Screen, primary_parts
from scripts.v21_spatial_crossing import checked_crossing, side_targets
from scripts.v21_timing_effects import TimingAudit, reset_condition, windows
from scripts.v21_unclaimed import ObservationAudit, comparable, domain, reader
from scripts.v22_health import identity, require
from scripts.v22_operational import action
from tests.bench.v14_computation_process import action_key, check_frozen_future_tests, digest, question_sources


def position_gaps(prior, data, event, decision, check):
    """Recover the physical positions lost when a producer keeps only one equal-colour example."""
    if "isolated_probe" in decision or not comparable(prior, data, event):
        return
    left, frames = prior["frame"][-1], data["frame"]
    right = frames[-1]
    operator = decision.get("response_operator") or {}
    claims = (check.get("public_relation_feedback") or {}).get("residual_questions", ())
    covered = {tuple(p) for row in claims if row["window"] == "final" for p in row["points"]}
    predicted = operator.get("status") == "forecast"
    seen = set()

    def gap(kind, x, y, phase, attribute):
        spec = dict(kind=kind, point=[x, y], phase=phase, attribute=attribute, ink=left[y][x])
        scope = digest(dict(domain=domain(prior), command=action_key(event["action"]), spec=spec))
        seen.add((kind, x, y, phase))
        return scope, spec

    if predicted:
        for part in operator["parts"]:
            for x, y, old, new in part["writes"]:
                covered.add((x, y))
                if old != new and right[y][x] == old:
                    yield gap("held", x, y, -1, new)
    for x, y in sorted(check["evidence"]["residual"]):
        if (x, y) not in covered and left[y][x] != right[y][x]:
            yield gap("change", x, y, -1, right[y][x])
    if not predicted and len(frames) == 1:
        return
    previous = left
    for i, frame in enumerate(frames):
        for y, line in enumerate(frame):
            for x, value in enumerate(line):
                if value == previous[y][x]:
                    continue
                if i+1 < len(frames) and value != left[y][x] == right[y][x]:
                    yield gap("reversal", x, y, i, value)
                if (predicted and (x, y) not in covered and right[y][x] != left[y][x]
                        and ("hold_breach", x, y, -1) not in seen):
                    yield gap("hold_breach", x, y, -1, right[y][x])
        previous = frame


def phase_signature(ticket, model, observed):
    prediction = ticket[model]
    wire = prediction["phases"]
    if not wire or prediction["kind"] in ("partial", "unread", "conflict"):
        return None, None
    for i, index in enumerate(wire):
        raw = bytes.fromhex(ticket["pool"][index-1])
        writes = {tuple(raw[k:k+4]) for k in range(0, len(raw), 4)}
        if i >= len(observed):
            return False, dict(phase=i, reason="phase_absent")
        if writes != observed[i]:
            return False, dict(phase=i, expected=min(writes-observed[i], default=None),
                               observed=min(observed[i]-writes, default=None))
    if len(wire) != len(observed):
        return False, dict(phase=len(wire), reason="extra_phase")
    return True, None


def numeric_readings(query, event, prior, data):
    before = prior["frame"][-1]
    templates = [query["role"], *query["orientations"]]
    require(spatial_role_binding(before, templates)[1] == query["binding"], "numerical role changed members")
    boundary = receipt_boundary(event, prior, data)
    phases, readable = [], boundary == "continuous"
    for i, frame in enumerate(data["frame"]):
        readable = readable and tuple(map(len, frame)) == tuple(map(len, before))
        state, binding = spatial_role_binding(frame, templates) if readable else ("outside_continuous_extent", None)
        phases.append(dict(phase=i, status=state, binding=binding))
    values = occupation(query, before, data["frame"], phases, boundary)
    targets = side_targets(query, before)[0] if query.get("forecast") else []
    reads = []
    if targets and query.get("side_forecast"):
        reads = checked_crossing(query, before, data, dict(boundary=boundary, phases=phases, occupation=values))
    return phases, values, targets, reads


class WindowReadings:
    def __init__(self, public, session, events):
        self.session, self.public, self.events = session, public, events
        self.history = []
        self.timing, self.observations = TimingAudit(), ObservationAudit()
        self.delays, self.finished, self.frontier = {}, set(), {}
        self.unpublished = set()
        self.truncated, self.deferred = [], []
        self.receipt = lru_cache(maxsize=32)(self._receipt)

    def _receipt(self, ref):
        event = self.events[ref]
        return event, json.loads(public_blob(self.public, event["response_blob"]))

    def boundary(self):
        self.history.clear()
        self.truncated.extend(dict(t, status="truncated") for t in self.delays.values())
        self.delays.clear()
        self.deferred.extend(dict(t, status="truncated") for t in self.frontier.values())
        self.frontier.clear()
        self.unpublished.clear()

    def pending(self, task):
        if task == "08":
            return self.truncated + list(self.delays.values())
        if task == "16":
            return self.deferred + list(self.frontier.values())
        return []

    def check(self, audit, event, decision, check, prior, data):
        if self.session.get("timing_effect_version"):
            self.clocks(audit, event, decision, check, prior, data)
        self.delay(audit, event, decision, check, prior, data)
        if self.session.get("unclaimed_version"):
            self.omissions(audit, event, decision, check, prior, data)
        self.numbers(audit, event, decision, check, prior, data)

    def clocks(self, audit, event, decision, check, prior, data):
        cmd = action(event["action"])
        screen = self.history[-1][3] if self.history else Screen(prior["frame"][-1])
        require(screen.pixels == prior["frame"][-1], "foreign clock prefix")
        required = "query_batch" in decision and not decision["query_batch"]["transfer"]
        self.timing.inputs(self.session, decision, check, required, self.session.get("response_operator_version"))
        continuous = continuous_history(event, prior, data)
        after = Screen(data["frame"][-1]) if continuous else None
        if required:
            examples = [r for r in self.history if r[1] == cmd and cmd[0] in range(1, 7)]
            parts = primary_parts(self.history, examples, screen, True, 50)
            self.timing.verify(self.history, screen, parts, cmd, decision, check, event, prior, data,
                               audit.groups, origins=self.session.get("timing_origin_version") == 1)
            ticket = decision["timing_effects"]
            observed = windows(screen.pixels, data["frame"]) if continuous else []
            candidates = predict_clocks(self.history, screen, integral=True, rank_duration=True) if cmd[0] != 7 else []
            applied = [part for part in (decision.get("response_operator") or {}).get("parts", ())
                       if part.get("kind") == "clock"]
            for tick in candidates:
                k = face(tick["box"], tick["edge"])
                used = any(identity(p) == identity(tick) for p in applied)
                period = tick["period"]
                phase = len(tick["loss"]) % period if period else None
                comparable = continuous and ticket["cadence"]["phases"] and len(observed) == 1
                hit = None
                if comparable:
                    hit = set(tick["writes"]) <= observed[0] and retained(after, tick)
                audit.sample("clock_phase", [k, phase], hit, "applied" if used else "timing_only", consumed=used,
                             version=identity([period, tick["rate"], tick["color"]]), training=ticket["cadence"]["sources"],
                             evidence=dict(face=k, phase=phase, period=period, start=tick["start"], size=tick["size"],
                                           writes=len(tick["writes"]), command_credit=None))
            for mode, name in (("direct", "command_signature"), ("lag", "lag_signature")):
                record = ticket[mode]
                if not record["sources"]:
                    continue
                hit, mismatch = phase_signature(ticket, mode, observed) if continuous else (None, None)
                target = ticket["previous"] if mode == "lag" else cmd
                audit.sample(name, target, hit, record["kind"], consumed=record["endpoint"] is not None,
                             version=identity(record), evidence=dict(trigger=event["before_ref"] if mode == "lag" else None,
                                 first_wrong=mismatch, command_credit=None, mode=mode))
        if continuous:
            screen.origin = event["before_ref"]
            previous = self.events.get(screen.origin)
            screen.initial = reset_condition(previous if previous and not previous["action"]["id"] else None, event, prior)
            if len(data["frame"]) > 1:
                after.timing = []
                phase_changes(prior, data, archive=after.timing)
            after.ticks = trace(screen, after)
            self.history.append((event["event_id"], cmd, screen, after))
        else:
            self.history.clear()

    def delay(self, audit, event, decision, check, prior, data):
        prediction = decision.get("history_prediction") or {}
        feedback = check.get("history_prediction_feedback") or {}
        future = prediction.get("future_tests", ())
        results = []
        if future or feedback.get("future_tests"):
            ledger, blob, values = question_sources(self.public, self.receipt)
            results = check_frozen_future_tests(ledger, event["event_id"], prediction, feedback, blob,
                                                lambda ref: values(ref)[0]["history_prediction"])
        selected = prediction.get("prospective_dispatch") or {}
        paid = {(q.get("model") or {}).get("ticket"): q["question"]
                for q in decision.get("question_contracts", ()) if (q.get("model") or {}).get("kind") == "history"}
        if selected:
            require(selected["ticket"] in paid and paid[selected["ticket"]] == selected["question"],
                    "unpaid delayed protocol")
        current = {t["id"] for t in future}
        if audit.row["boundary"] == "continuous":
            for key in self.delays.keys() - current:
                self.truncated.append(dict(self.delays.pop(key), status="missing_successor"))
        for t, result in zip(future, results, strict=True):
            key = t["id"]
            if key not in paid and key not in self.delays:
                continue
            require(key not in self.finished, "double paid delay")
            self.observe_delay(audit, key, t, result, event, key in paid)

    def observe_delay(self, audit, key, t, result, event, issued):
        old = self.delays.pop(key, None)
        require(key not in self.finished and (old is not None or not t["events"])
                and (not old or old["events"] == t["events"]), "late or repeated delay source")
        require(result["events"] == [*t["events"], event["event_id"]] and
                (not old or old["events"][-1] == event["before_ref"]), "foreign delay receipt")
        owner = old["owner"] if old else event["event_id"]
        due = len(t["steps"])
        binding = identity([t["model_ref"], t["column"], t["start"], t["steps"], t["scopes"]])
        require(not old or old["definition"] == binding, "changed delayed definition")
        receipt = dict(ticket=key, owner=owner, definition=binding, events=result["events"], due=due,
                       status=result["status"])
        if audit.row["boundary"] != "continuous" or not issued or result["status"] == "outside_action_protocol":
            self.truncated.append(dict(receipt, status="truncated" if issued else "unissued"))
        elif result["status"] == "continuation":
            require(len(result["events"]) < due, "overdue continuation")
            self.delays[key] = receipt
            return
        else:
            require(len(result["events"]) == due and result["status"] in ("matched", "mismatched"),
                    "unverified delay settlement")
            audit.sample("delay_due", [t["model_ref"], t["column"]], result["status"] == "matched",
                         result["status"], consumed=True, version=binding, evidence=receipt)
        self.finished.add(key)

    def omissions(self, audit, event, decision, check, prior, data):
        obs = self.observations
        version = self.session["unclaimed_version"]
        require(decision.get("unclaimed_version") == version, "missing omission contract")
        potential = {}
        service = self.session.get("observation_service_version", 0)
        require(type(service) is int and service in (0, 1) and (not service or version >= 4)
                and type(decision.get("observation_service_version", 0)) is int
                and decision.get("observation_service_version", 0) == service, "unregistered observation service")
        deliveries = []
        dispatch = dict(command=event["action"], deliveries=deliveries) if service else {}
        if "isolated_probe" not in decision:
            screen = Screen(prior["frame"][-1])
            for scope in sorted(obs.index.get(digest(domain(prior)), ())):
                if scope not in self.frontier:
                    continue
                proposal = reader(obs.facts[scope].values(), screen, event["before_ref"])
                if proposal:
                    potential[scope] = proposal
            ranked = obs.pending(prior, event["before_ref"], rebind=version >= 4, **dispatch)
        else:
            ranked = []
        offers = {r["observation_probe"]["scope"]: r for r in decision["task_arbitration"].get("candidates", ())
                  if "observation_probe" in r}
        contracts = {q["observation_probe"]["scope"]: q for q in decision.get("question_contracts", ())
                     if "observation_probe" in q}
        active = {p["scope"]: p for p in ranked if p["mode"] == "repeat"}
        require(active.keys() == offers.keys() and all(offers[k]["observation_probe"] == p for k, p in active.items()),
                "missing or stale omission producer")
        uses = []
        for p in ranked:
            if p["action"] != event["action"]:
                continue
            if p["mode"] == "repeat":
                q = contracts.get(p["scope"])
                if not q and version < 3:
                    continue
                require(q and q["observation_probe"] == p and q["action"] == event["action"]
                        and q["question"] == offers[p["scope"]]["question"]
                        and q["question"] in decision["task_arbitration"]["served"], "unpaid omission consumer")
                uses.append((q["question"], p))
            elif not service:
                require(decision.get("observation_forecast") == p, "unread subsequent observation")
                uses.append((None, p))
        if service:
            require(("observation_forecast" in decision) == bool(deliveries)
                    and identity(decision.get("observation_forecast", [])) == identity(deliveries),
                    "missing or reordered observation services")
            uses.extend((None, p) for p in deliveries)
        used = {p["scope"]: p for _, p in uses}
        require(len(used) == len(uses) and contracts.keys() == {p["scope"] for q, p in uses if q is not None}
                and bool(decision.get("observation_forecast")) == any(q is None for q, _ in uses),
                "unregistered omission read")
        expected = obs.settle(prior, data, event, decision, check, uses)
        require(identity(expected) == identity(check.get("unclaimed")), "changed omission source, answer or question")
        for scope, p in potential.items():
            if scope not in audit.first_reads:
                audit.first_reads.add(scope)
                evidence = dict(point=p["spec"]["point"], phase=p["spec"]["phase"], source=p["events"][0],
                                action=p["action"])
                reason = "read" if scope in used else "unselected" if scope in offers else "not_ranked"
                audit.sample("omission_first_read", scope, scope in used, reason, consumed=scope in used, evidence=evidence)
                self.frontier[scope].update(status=reason, first_readable=event["event_id"])
        opened = expected["missed"]["rows"]
        published = {r["scope"] for r in opened}
        positions = dict(position_gaps(prior, data, event, decision, check))
        for key, spec in positions.items():
            if key in published or key in audit.seen_gaps or key in self.unpublished:
                continue
            self.unpublished.add(key)
            audit.sample("omission_open", key, False, "missing_position", evidence=dict(spec=spec))
        for row in opened:
            key = row["scope"]
            if key not in audit.seen_gaps:
                audit.seen_gaps.add(key)
                self.frontier[key] = dict(scope=key, event=event["event_id"], status="awaiting_readable")
                if key in self.unpublished:
                    self.frontier[key]["late"] = True
                else:
                    audit.sample("omission_open", key, True, row["cause"], consumed=True,
                                 evidence=dict(spec=row["spec"]))
        for result in expected["answers"]:
            scope = result["scope"]
            p = used[scope]
            evidence = dict(point=p["spec"]["point"], phase=p["spec"]["phase"], predicted=p["answer"],
                            observed=result["answer"], mode=p["mode"], first=p["events"][0], outside=result["outside"])
            hit = None if result["answer"] is None else result["answer"] == p["answer"]
            definition = identity([p["keys"], p["answer"], p["spec"]])
            audit.sample("omission_answer", scope, hit, result["status"], version=definition, consumed=True,
                         training=p["events"], changed=p["mode"] == "before_partition", evidence=evidence)
            if scope in self.frontier:
                self.frontier[scope].update(status=result["status"], last=event["event_id"])
            if hit is not None and result["outside"]:
                gone = not any(all(r["spec"][k] == p["spec"][k] for k in ("point", "phase", "kind")) for r in opened)
                gone = gone and scope not in positions
                if gone and hit:
                    self.frontier.pop(scope, None)
                elif scope in self.frontier:
                    self.frontier[scope]["status"] = "residual" if not gone else "wrong_answer"
                audit.sample("omission_removed", scope, gone and hit, "independent_read", consumed=True, evidence=evidence,
                             version=definition, training=p["events"], changed=p["mode"] == "before_partition")

    def numbers(self, audit, event, decision, check, prior, data):
        contracts = [q for q in decision.get("question_contracts", ()) if "spatial_probe" in q]
        if not contracts:
            return
        rows = (check.get("question_settlement") or {}).get("questions", ())
        answers = {r["question"]: r for r in rows if "spatial_probe" in r}
        prediction = read_public_prediction(self.public, event["command_ref"]+".json")
        for contract in contracts:
            query = contract["spatial_probe"]
            key = contract["question"]
            row = answers.pop(key, None)
            require(row is not None, "missing spatial result")
            checked_spatial_probe(contract, row, decision, prediction, event, prior, data, self.receipt,
                                  scoped_control_ranking=self.session.get("scoped_control_ranking_version") == 1)
            if not query.get("occupation_version"):
                continue
            phases, values, targets, sampled = numeric_readings(query, event, prior, data)
            role = identity([query["role"], query["orientations"]])
            for phase, box in enumerate(values["sequence"]):
                evidence = dict(question=key, phase=phase, unit="pixel", inclusive=True, box=box,
                                binding=phases[phase]["binding"])
                address = [role, query["binding"], phase]
                audit.sample("numeric_read", address, box is not None, phases[phase]["status"], consumed=box is not None,
                             evidence=evidence)
                if box is not None:
                    audit.sample("numeric_exact", address, box == row["observed"]["occupation"]["sequence"][phase],
                                 "extent", consumed=True, evidence=evidence)
            available = {(r["axis"], r["reference"]): r for r in sampled}
            recorded = {(r["axis"], r["reference"]): r for r in row["observed"].get("side_forecast", ())}
            for target in targets:
                address = [role, target["axis"], target["reference"], target["entry"]]
                found = available.get((target["axis"], target["reference"]))
                evidence = dict(question=key, **target, unit="pixel", inclusive=True)
                if not found:
                    audit.sample("numeric_read", address, False, "missing_side_forecast", evidence=evidence)
                    continue
                saved = recorded[(target["axis"], target["reference"])]
                for value, measured in zip(found["samples"], saved["samples"], strict=True):
                    exact = value == measured if value["gap"] is not None else None
                    audit.sample("numeric_exact", [address, value["phase"]], exact, "occupied_gap",
                                 consumed=True, evidence=dict(evidence, **value))
                hit = None if found["side"] is None else found["side"] == target["expected"]
                audit.sample("boundary_hit", address, hit, found["window"], consumed=True,
                             evidence=dict(evidence, observed=found["side"]))
