"""Bind the same offline programs to paired M1 traces and issued M2 commitments."""
from collections import Counter

import numpy as np

from scripts.v21_common_actions import binding
from scripts.v21_condition_dimensions import Conditions, Context
from scripts.v21_dimension_program import UNITS, identify, require
from scripts.v21_receipt_dimensions import receipt_values


def control_values(decision, check):
    ticket = decision["adjacent_effect"]
    ctrl = ticket.get("control")
    route = (decision.get("task_arbitration") or {}).get("common_route")
    values = {}
    if not ctrl:
        return values
    values.update(planner_ns=ctrl["elapsed_ns"])
    if ctrl["status"] != "offered":
        return values
    values.update(command_offered=ctrl["command"], adopted=ctrl["adopted"],
                  control_step=ctrl["step"], control_method=ctrl["purpose"])
    if route and route["without"].get("choice"):
        values["command_without"] = binding(route["without"]["choice"]["action"])
    backend = ctrl.get("backend")
    if backend:
        values.update(worker_ns=backend["elapsed_ns"], wire_bytes=backend["input_bytes"]+backend["result_bytes"])
        result = backend.get("result") or {}
        if result.get("selected"):
            i = result["selected"]-1
            values.update(separated_pairs=result["separated"][i], untested_pairs=result["unknown"][i])
    plan = ctrl.get("plan")
    if plan:
        purpose = plan.get("purpose")
        values["selected_path"] = plan["path"]
        if purpose:
            values.update(shortest_length=purpose["distance"], shortest_count=int(purpose["count"]),
                          plan_method=purpose["method"], timing_without=purpose["without"],
                          baseline_path=purpose["baseline"], current_goal_supported=bool(plan["question"]["supported"]))
            stable = purpose.get("stable")
            if stable:
                values.update(stable_at=stable["at"], stable_remaining=stable["remaining"],
                              earliest_stable=stable["best"], first_arrival=stable["first"],
                              stable_count=int(stable["earliest_count"]))
    outcome = check["adjacent_effect"]["control"]
    if ctrl["adopted"] and outcome.get("windows"):
        i = 0 if outcome["boundary"] == "level_boundary" else -1
        window = outcome["windows"][i]
        if window["status"] == "compared":
            values.update(member_match=window["missed"] == 0, outside_errors=window["outside"])
            if window.get("assigned", True) and window["complete"] and window["references"]:
                values["target_holds"] = window["goal"]
            if "structure" in window and window["structure"]["status"] != "no_edges":
                values["structure_holds"] = window["structure"]["status"] == "preserved"
    return values


def motion_values(claim, before, after):
    rule = claim["rule"]
    values = dict(motion_ambiguous=int(rule["alternatives"]) > 1, motion_conditional=rule["condition"] is not None,
                  motion_validated=claim["validation"] is not None, suppressed=len(claim["suppressed"]),
                  sites=len(rule["sites"]), rule_cycles=len(rule["cycles"]), alternatives=int(rule["alternatives"]),
                  pixels=sum(map(len, rule["members"])))
    if after is not None and after.shape == before.shape and not claim["suppressed"]:
        writes = {(x, y): value for x, y, _, value in claim["writes"]}
        values["motion_match"] = all(after[y, x] == writes.get((x, y), before[y, x])
                                     for group in rule["members"] for x, y in group)
    return values


def comparison(issued, logged):
    common = issued["common"]
    base = {tuple(e) for e in issued["old"] if e[0] == 0}
    writes = {tuple(e) for e in issued["new"] if e[0] == 0}
    values = dict(baseline_ns=round(issued["base_time"]*1e9), response_ns=round(issued["common_time"]*1e9),
                  response_bytes=issued["common_bytes"], base_writes=len(base), introduced_writes=len(writes-base),
                  writes=len(writes), answerable=bool(writes) or issued["expects_empty"][1])
    if "maintenance" in logged:
        values.update(maintenance_ns=round(logged["maintenance"]*1e9), maintenance_bytes=logged["allocated"],
                      history_candidates=logged["candidates"], frontier=logged["frontier"],
                      evaluated=logged["evaluated"], splits=logged["splits"], repairs=logged["corrections"],
                      baseline_hits=logged["old"]["hits"])
    return common, values


class ReceiptIndexer:
    """Own one contiguous public stream. Raw receipts stay outside SQLite under their digests."""

    def __init__(self, library, token, identity):
        self.lib = library
        self.run = library.run(token, identity)
        self.seen = {}
        self.history = {}
        self.last = None
        self.previous = None
        self.guards = Conditions(library)
        self.totals = Counter()
        self.ports = {}
        self.metrics = {}
        self.count = 0
        self.first = {}

    def port(self, name):
        if name not in self.ports:
            self.ports[name] = self.lib.catalog.port(name)
        return self.ports[name]

    def measures(self, values):
        e = self.lib.catalog.bind(values, unknown={k: "not_comparable" for k in UNITS if values.get(k) is None})
        for name in values:
            e.get(self.port(name))
        for name, op, left, right in (
                ("write_precision", "rate", "correct_writes", "writes"),
                ("edit_coverage", "rate", "correct_writes", "final_changes"),
                ("ordering_changed", "different", "baseline_path", "selected_path"),
                ("timing_changes_offer", "different", "timing_without", "command_offered"),
                ("withdrawal_changes_command", "different", "issued", "command_without")):
            if left in values and right in values:
                if name not in self.metrics:
                    self.metrics[name] = self.lib.catalog.combine(name, op, self.port(left), self.port(right))
                e.get(self.metrics[name])
        if len(self.lib.ids) < len(self.lib.catalog.nodes):
            self.lib.publish()
        return e

    def index(self, event, data, info, prior, frames, command, values, *, instance,
              claim=None, score=None, references=()):
        boundary = info["boundary"]
        continuous = boundary == "continuous"
        comparable = continuous or boundary == "level_boundary"
        menu = self.previous["available_actions"] if self.previous and command[0] else []
        values.update(receipt_values(self.previous, data, comparable, info["counts"] if continuous else None,
                                     info["net"] if continuous else None))
        values.update(issued=command, available=sorted(set(menu)))
        if comparable:
            values["was_advanced"] = values["progress"] > 0
        if command[0] == 6:
            values["click_value"] = int(prior[command[2], command[1]])
        if continuous:
            require(score is not None and score["changed"] == info["net"], "ungraded endpoint")
            values.update(held_pixels=info["held"], restored_pixels=info["restored"],
                          correct_writes=score["hits"])
            if score["changed"]:
                values["exact_nonempty"] = score["exact"]
        sequence = self.count
        self.count += 1
        src = self.lib.source(self.run, f"{sequence}:{event}", sequence,
                              dict(event=event, boundary=boundary, digest=identify(data), counts=info.get("counts")))
        last = (0, -1, -1, -1)
        if self.history:
            before = next(reversed(self.history.values()))
            last = (*before.command, int(np.count_nonzero(before.frame != before.after)))
            values.update(previous_command=before.command, previous_changes=last[-1])
        previous = self.last if command[0] else None
        ctx = Context(src, previous, command, last, menu, prior, frames[-1])
        refs = set(references)
        if claim:
            rule = claim["rule"]
            refs.update(rule["sources"])
            if claim["validation"]:
                refs.add(claim["validation"])
            if rule["condition"]:
                refs.update(rule["condition"]["rejected"])
                instance["condition_reading"] = self.guards.check(rule, self.history, ctx)
            instance["operator"] = identify(rule)
            target = frames[-1] if continuous else frames[0] if boundary == "level_boundary" else None
            for name, v in motion_values(claim, prior, target).items():
                values.setdefault(name, v)
        require(refs <= self.seen.keys(), "unobserved forecast source")
        sources = {self.seen[i] for i in refs}
        prior_refs = [] if previous is None else [previous]
        sources.update(prior_refs)
        e = self.measures(values)
        self.lib.record(src, "receipt", instance, e,
                        dependencies={"adjacent": prior_refs, "forecast": sources},
                        basis_by_role={"response": "adjacent", "outcome": "forecast", "offer": "forecast",
                                       "forecast": "forecast", "cost": "forecast", "fit": "forecast"},
                        basis_by_name={k: "adjacent" for k in ("held_pixels", "restored_pixels", "was_advanced",
                                       "issued", "available", "click_value", "previous_command", "previous_changes")})
        self.totals[boundary] += 1
        for name in ("member_match", "motion_match", "target_holds", "exact_nonempty", "was_advanced", "adopted"):
            if values.get(name) is not None:
                self.totals[f"{name}_{values[name]}"] += 1
        for name, key in self.metrics.items():
            if key in e.readings and e.readings[key].value is True:
                self.totals[name] += 1
                self.first.setdefault(name, event)
        if continuous:
            self.history[event] = ctx
        else:
            self.history.clear()
            self.guards.clear()
        self.previous = dict(available_actions=data["available_actions"], levels_completed=data["levels_completed"])
        self.seen[event] = src
        self.last = src

    def paired(self, actual, issued, logged, prior, frames, menu):
        info = logged["counts"]
        claim, values = comparison(issued, logged) if issued else (None, {})
        self.index(info["event"], actual["value"], info, prior, frames, info["command"], values,
                   instance=dict(arm=issued["combination"] if issued else "reset", forecast=identify(issued)),
                   claim=claim, score=logged.get("new"))

    def online(self, event, decision, check, prior, data):
        command = binding(event["action"])
        ticket = (decision or {}).get("adjacent_effect")
        settled = (check or {}).get("adjacent_effect")
        before = np.asarray(prior["frame"][-1], dtype=np.uint8) if prior and command[0] else None
        frames = [np.asarray(frame, dtype=np.uint8) for frame in data["frame"]]
        info = dict(boundary="isolated_unbound" if command[0] else "reset")
        values = {}
        instance = dict(dispatch=(event.get("dispatch") or {}).get("decision_sha256"),
                        blob=event["response_blob"], before=event.get("before_ref"))
        if ticket:
            info = settled["evidence"]
            forecast = ticket["forecast"]
            n = sum(e[0] == 0 for e in forecast["edits"])
            values = dict(writes=n, answerable=bool(n) or forecast["expects_empty"])
            history = ticket.get("history")
            if history:
                values.update(candidate_count=history["candidates"], frontier_count=history["frontier"])
            values.update(control_values(decision, check))
            instance.update(combination=ticket["combination"], control=(ticket.get("control") or {}).get("id"))
        self.index(event["event_id"], data, info, before, frames, command, values, instance=instance,
                   claim=ticket["common"] if ticket else None, score=settled, references=ticket["reads"] if ticket else ())

    def report(self):
        return dict(run=self.run, receipts=self.count, indexed=dict(self.totals),
                    conditions=dict(self.guards.stats), first=self.first)
