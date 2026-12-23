"""Reconstruct past-only routing privileges from public decisions and trace entries."""
from collections import Counter, defaultdict
import json

from scripts.v20_target_audit import require
from scripts.v21_cardinality import CardinalityAudit
from scripts.v21_component_keys import ComponentKeyAudit, paid_charge
from scripts.v21_membership_refinement import (
    RevisionOutcomes, check_input_header, permitted, project, revision, revision_cause,
)
from tests.bench.v21_handler_replay import CONDITIONS, decide, reference_reply
from tests.bench.v21_join_replay import digest
from tests.bench.v21_member_observer import FIELDS, average, cells, learn_fields, sources


def stamped(row, field="definition"):
    body = row.copy()
    uid = body.pop(field)
    require(digest(body) == uid, "Changed membership " + field)
    return uid


def handler(activity):
    seed = activity["seed"]
    stamped(seed, "seal")
    p = seed["program"]
    uid = stamped(p)
    require(p["version"] == 1 and p["conditions"] == [CONDITIONS[0]] and p["plan"] == dict(
        insert="union", remove="dependent", close="reopen", measure="distinct"), "Changed proof rules")
    for count in range(4):
        for phase in ("end", "read", "wake", "gap"):
            require(decide(p["code"], CONDITIONS[0], count, phase) == reference_reply(0, count, phase),
                    "Handler returns the wrong truth value")
    for failure in activity["rejected"]:
        row = failure["witness"]
        expected = reference_reply(0, row["n"], row["phase"])
        require(failure["actual"] == decide(failure["code"], row["c"], row["n"], row["phase"]) != expected
                and expected == row["reply"], "Changed synthesis failure")
    return uid


def observer(activity, rows):
    program = activity["program"]
    stamped(program)
    fields = learn_fields(rows)
    initial = rows[0]
    require(program["version"] == 1 and len({r["group"] for r in rows}) >= 2 and program["source"] == sources(rows)
            and program["fields"] == fields and program["cells"] == cells(rows, fields)
            and program["through"] == max(r["order"] for r in rows) and activity["old"] == average(rows)
            and all(program[k] == initial[k] for k in ("caller", "family", "handler")),
            "Missing or future observer inputs")
    return program


def admission(activity, program, rows, seed):
    approved = activity["approval"]
    stamped(approved)
    verified = permitted(program, rows)
    require(verified and approved["approved"] == verified and approved["observer"] == program["definition"]
            and len({r["group"] for r in rows}) >= 2 and approved["source"] == sources(rows)
            and approved["roots"] == sources([seed]) and approved["through"] == max(r["order"] for r in rows)
            and all(r["order"] > program["through"] and r["group"] not in {s["group"] for s in program["source"]}
                    for r in rows), "Unverified membership permit")
    return approved


def inspect_use(choice, route, values, approval, program, group, seq):
    if approval is None:
        require(route == "direct" and choice != "demand", "Unlicensed route")
        return
    groups = {s["group"] for s in program["source"] + approval["source"] + approval["roots"]}
    eligible = group and group not in groups and seq > approval["through"]
    cell = next((c for c in approval["approved"] if c["key"] == values), None)
    require((choice == "demand") == bool(eligible and cell) and route == (
        "demand" if choice == "demand" else "direct"), "Route contradicts the frozen cell")


PAIR_COST_FIELDS = ("atoms", "reachable", "available", "loaded", "retained", "full_ns", "full_bytes",
                    "full_compile_ns", "view_ns", "view_bytes", "view_compile_ns", "compile_ns")


def verify_pair_costs(row):
    details = row["cost"]
    require(set(details) == {"version", *PAIR_COST_FIELDS} and nonnegative(details) and details["version"] == 1
            and details["loaded"] <= details["available"] and details["reachable"] <= details["atoms"]
            and details["reachable"] <= len(set(row["input"]["rights"]))
            and row["ns"] >= sum(details[k] for k in ("full_ns", "view_ns")) + row["pull"]["ns"] + row["direct"]["ns"]
            and row["bytes"] >= details["full_bytes"] + details["view_bytes"]
            and nonnegative({arm: row[arm]["compile_ns"] for arm in ("direct", "pull")}),
            "Inconsistent paired reader preparation, scope or costs")
    return {"pair_" + key: details[key] for key in PAIR_COST_FIELDS}


def compare(activity, trial, verdict, step):
    r = trial["price"]
    require(all(trial[k] == activity[k] for k in trial) and activity["demand_first"] == bool(step % 2)
            and r["equivalent"] and r["direct_ns"] == activity["direct"]["ns"]
            and r["demand_ns"] == activity["pull"]["ns"] and r["observe_ns"] >= 0
            and activity["ns"] >= r["direct_ns"] + r["demand_ns"]
            and activity["direct"]["result"]["verdict"] == activity["pull"]["result"]["verdict"] == verdict,
            "Paired comparison changed results, order or price")
    return r


def checked_estimate(program, approval, values, choice, estimate):
    require(len(values) == len(program["fields"]) and all(type(v) is bool for v in values), "Incomplete observations")
    cell = next((v for v in program["cells"] if v["key"] == values), None)
    granted = next((v for v in approval["approved"] if v["key"] == values), None)
    if cell is None:
        expected = ("uncovered", None)
    elif cell["ns"] <= 0:
        expected = ("direct", cell["ns"])
    elif granted is None:
        expected = ("unverified", None)
    else:
        expected = ("demand", granted["ns"])
    require((choice, estimate) == expected and (estimate is None or type(estimate) is int),
            "Prediction was not available before the call")


def price_diagnosis(row, order, view):
    r = row["price"]
    gross = r["direct_ns"] - r["demand_ns"]
    net = gross - r["observe_ns"]
    selected = row["route"] == "demand"
    label = ("reader" if gross <= 0 else "observation" if net <= 0 else "saved") if selected else (
        "missed" if net > 0 else "retained")
    work = row["pull"]["work"]["handler"]
    require(work and work["deliveries"] == 1 and work["waits"] == 0, "Unsettled demand measurement")
    probe = work["first"]
    if probe is not None:
        require(probe["name"] in row["input"]["rights"], "First producer lookup outside request")
    return dict(sequence=order, name=key_for(r), event=r["event"], group=r["group"], phase=view,
                first=probe, direct_first=row["direct"]["work"]["first"], caller=r["caller"],
                choice=row["choice"], estimate_ns=row["estimate_ns"], selected=selected,
                examined=work["examined"], probes=work["probes"], direct_ns=r["direct_ns"],
                demand_ns=r["demand_ns"], observation_ns=r["observe_ns"],
                gross_ns=gross, saving_ns=net, outcome=label)


def window_prices(commands, counts, pairs):
    # Selected uses that were not independently paired have no counterfactual.
    selected = [p for p in pairs if p["selected"]]
    first = next((p for p in pairs if p["outcome"] in ("observation", "reader", "missed")), None)
    if not counts["eligible"]:
        state = "no_opportunity"
    elif not pairs:
        state = "no_independent_price"
    elif not selected:
        state = "direct_only"
    else:
        state = "priced_selection"
    paid = paid_charge(counts)
    require(sum(p["saving_ns"] for p in selected) == counts["local_difference_ns"]
            and len(pairs) == counts["audited"] and len(selected) <= counts["route_demand"],
            "Independent prices detached from consumption")
    return dict(commands=commands, counts=counts, status=state, selected_pairs=len(selected),
                unpriced_selections=counts["route_demand"] - len(selected), pairs=pairs, first_error=first,
                paid_check_ns=paid, paired_local_ns=counts["local_difference_ns"],
                next_check={"reader": "producer_range", "observation": "observer_cost",
                            "missed": "distinguishing_inputs"}.get(first["outcome"]) if first else None)


def key_for(row):
    return row["family"] + "/" + row["caller"]


def new_series():
    return dict(phase="discovery", calibration=[], discovery=[], validation=[], audit=[])


def nonnegative(row):
    return all(type(v) is int and v >= 0 for v in row.values())


def group_prices(records):
    prices = defaultdict(list)
    for r in records:
        prices[r["group"]].append(r)
    groups = list(prices)
    return [dict(groups=groups[i:i+5], price=average([r for g in groups[i:i+5] for r in prices[g]]))
            for i in range(0, len(groups), 5)]


class MembershipAudit:
    """A sealed choice can depend only on a handler and grants from earlier commands."""

    def __init__(self, session, public=None):
        version = session.get("member_observer_version", 0)
        require(type(version) is int and version in (0, 1), "Unknown membership version")
        self.enabled = version == 1
        self.cost_version = session.get("member_pair_version", 0)
        require(type(self.cost_version) is int and (self.cost_version == 0 or self.cost_version == 1 and self.enabled),
                "Unknown membership pricing protocol")
        checkpoint = session.get("member_checkpoint_version", 0)
        require(type(checkpoint) is int and (checkpoint == 0 or checkpoint == 1 and self.enabled),
                "Unknown membership checkpoint protocol")
        self.review = session.get("member_review_version", 0)
        require(type(self.review) is int and (self.review == 0 or self.review == 1 and self.enabled),
                "Unknown membership review contract")
        self.revision = session.get("member_revision_version", 0)
        require(type(self.revision) is int and (self.revision == 0 or
                self.revision == self.review == checkpoint == self.cost_version == 1), "Unknown observer revision")
        self.public = public
        self.profile = CardinalityAudit(session, public)
        self.component = ComponentKeyAudit(session, public, self.revision)
        self.revisions = RevisionOutcomes()
        self.header_cache = {}
        self.sources = {}
        self.seed = self.uid = None
        self.series = defaultdict(new_series)
        self.counts = Counter()
        self.records = []
        self.prices = defaultdict(list)
        self.comparisons = defaultdict(list)
        self.activity = defaultdict(list)
        self.requests = Counter()
        self.settled = set()
        self.first = {}
        self.last_order = 0
        self.last_stage = None
        if self.enabled:
            require(not session.get("frozen") and session.get("confirmation_source_version") == 2,
                    "Missing strict confirmation contract")
            if public is not None:
                with (public / "learning" / "execution.jsonl").open() as stream:
                    last_record = None
                    for line in stream:
                        last_record = line
                        if '"member_activity"' not in line and '"member_request"' not in line:
                            continue
                        entry = json.loads(line)
                        self.requests.update({k: v for k, v in entry["counters"].items() if k.startswith("member_request")})
                        for row in entry.get("member_activity", ()):
                            kind = row["kind"]
                            if kind == "generation":
                                key = row["seed"]["settlement"]
                            elif kind in ("comparison", "retired"):
                                key = row["order"]
                            else:
                                key = row["event"]
                            self.activity[key].append(row)

                    if last_record is not None:
                        self.last_stage = json.loads(last_record).get("stage")

    def valid_source(self, row):
        require(row["group"] and self.sources.get(row["event"]) == (row["group"], row["order"])
                and row["order"] < self.last_order, "Foreign, missing or future member source")

    def expected_methods(self):
        result = []
        for state in self.series.values():
            if state["phase"] == "ready":
                p, a = state["program"], state["approval"]
                result.append(dict(family=p["family"], caller=p["caller"], handler=self.uid,
                                   observer=p["definition"], approval=a["definition"], through=a["through"]))
        return sorted(result, key=lambda x: (x["family"], x["caller"]))

    def verify_use(self, use, methods):
        require(use["route"] in ("direct", "demand") and use["execution_ns"] > 0 and use["observation_ns"] >= 0
                and use["scope"][1] == use["event"] and use["scope"][-1] == "before",
                "Missing price, invalid use or wrong frame")
        if use["approval"] is None:
            require(use["route"] == "direct" and use["choice"] != "demand" and use["observer"] is None
                    and use["definition"] is None, "Unapproved reader consumed")
            return
        m = methods.get(use["approval"])
        require(m and m["observer"] == use["observer"] and m["caller"] == use["consumer"]
                and m["handler"] == use["definition"], "Consumer lost its specific grant")
        group, seq = self.sources[use["event"]]
        require(group == use["group"], "Misbound consumer group")
        state = self.series[key_for(m)]
        program, auth = state["program"], state["approval"]
        inspect_use(use["choice"], use["route"], use["values"], auth, program, group, seq)
        checked_estimate(program, auth, use["values"], use["choice"], use["estimate_ns"])
        if use["route"] == "demand":
            require(use["estimate_ns"] == next(c["ns"] for c in auth["approved"] if c["key"] == use["values"])
                    and use["observed"] in ("proven", "disproven", "unknown_truth")
                    and bool(use["proof"]) == (use["observed"] != "unknown_truth"), "Missing delivery evidence")

    def observe_pair(self, row, trial, point, command, view):
        require(self.seed is not None and row["order"] == self.last_order, "No paid handler before comparison")
        r = compare(row, trial, row["direct"]["result"]["verdict"], self.counts["paid_pairs"] + point["paired"])
        self.valid_source(r)
        source = row["input"]
        name = key_for(r)
        state = self.series[name]
        require(all(source[k] == r[k] for k in ("group", "event", "order", "family", "caller"))
                and source["fields"] == r["features"] and source["id"] == name
                and len(r["features"]) == len(FIELDS) and all(type(b) is bool for b in r["features"])
                and source["scope"][1] == r["event"] and r["order"] > self.seed["order"]
                and r["handler"] == self.uid and r["group"] != self.seed["group"]
                and source["phase"] == state["phase"] != "retired", "Pair changed purpose or temporal scope")
        if self.revision:
            require(type(r["input_size"]) is int and r["input_size"] >= 0
                    and type(source["input_size"]) is int and source["input_size"] == r["input_size"]
                    and nonnegative({k: r[k] for k in ("route_ns", "fields_ns")})
                    and type(source["profile_ns"]) is int and source["profile_ns"] > 0
                    and r["observe_ns"] == max(r["route_ns"], r["fields_ns"] + source["profile_ns"])
                    and source["rights"] == sorted(set(source["rights"])), "Rebound pre-query observation")
            if self.public is not None:
                rebuilt = check_input_header(self.public, self.header_cache, source)
                point["headers_rebuilt" if rebuilt else "headers_unresolved"] += 1
        else:
            require("input_size" not in source and "input_size" not in r, "Unknown observer operand")
        point["paired"] += 1
        if not state["calibration"]:
            state["calibration"].append(r)
            return
        phase = state["phase"]
        if phase in ("validation", "ready"):
            p = state["program"]
            require(r["order"] > p["through"] and r["group"] not in {s["group"] for s in p["source"]},
                    "Training root repeated in a later phase")
        if phase == "ready":
            auth = state["approval"]
            require(r["order"] > auth["through"] and r["group"] not in {s["group"] for s in auth["source"]},
                    "Approval root repeated in a later use")
            values = list(project(r, p["fields"]))
            inspect_use(row["choice"], row["route"], values, auth, p, r["group"], r["order"])
            checked_estimate(p, auth, values, row["choice"], row["estimate_ns"])
            item = price_diagnosis(row, self.last_order, view)
            self.comparisons[command].append(item)
            saving = item["saving_ns"]
            chosen = row["route"] == "demand"
            if self.revision:
                self.revisions.compare(self.last_order, view, state, r, chosen)
            point["mistaken"] += int(chosen and saving <= 0)
            point["missed"] += int(not chosen and saving > 0)
            point["uncovered"] += int(row["choice"] in ("unverified", "uncovered"))
            point["local_difference_ns"] += saving if chosen else 0
            point["audited"] += 1
            if chosen and saving <= 0:
                self.first.setdefault("excess", item)
            if not chosen and saving > 0:
                self.first.setdefault("missed", item)
            self.prices[name].append(r)
            state["audit"].append(r)
        else:
            require(row["route"] == "direct", "New method activated in its own fitting window")
            state[phase].append(r)

    def publish(self, row, event):
        k = row["kind"]
        if k == "generation":
            require(self.uid is None and row["seed"]["settlement"] == event["event_id"], "Second or foreign seed")
            self.seed, self.uid = row["seed"], handler(row)
            self.valid_source(self.seed)
            require(all(self.seed["source"][key] == self.seed[key] for key in ("event", "order", "group"))
                    and self.seed["source"]["phase"] == "seed", "Wrong handler training input")
            return
        state = self.series[row["id"]]
        if k == "observer":
            require(state["phase"] == "discovery" and row["event"] == event["event_id"], "Untimely observer")
            state["program"] = observer(row, state["discovery"])
            state["phase"] = "validation"
        elif k == "revision":
            require(self.revision and event["action"]["id"] in range(1, 7), "Revision outside observer contract")
            active = state["phase"] == "ready"
            revision(state, row, event)
            if row["status"] == "candidate":
                self.revisions.propose(event, row, state["program"], active)
        elif k == "admission":
            require(state["phase"] == "validation" and row["event"] == event["event_id"], "Untimely admission")
            state["approval"] = admission(row, state["program"], state["validation"], self.seed)
            self.revisions.admit(event, state)
            state["phase"] = "ready"
        elif k == "retired":
            require(state["phase"] != "retired" and row["order"] == self.last_order, "Unexplained retirement")
            self.revisions.retire(event, state)
            state["phase"] = "retired"
        else:
            raise ValueError("Unexpected membership activity")

    def checked_window(self, event, dispatch, settlement):
        review = settlement.get("review")
        require(all(type(w.get("revision_version", 0)) is int and self.revision == w.get("revision_version", 0)
                    for w in (dispatch, settlement)), "Different revision protocol at settlement")
        require(type(dispatch.get("review_version", 0)) is int
                and self.review == dispatch.get("review_version", 0), "Changed dispatched review version")
        if not self.review:
            require(review is None, "Unexpected membership review")
            return dispatch, None
        require(isinstance(review, dict), "Missing sealed settlement observations")
        stamped(review, "seal")
        n = review["prefix"]
        require(type(n) is int and n >= 0 and settlement.get("seal") == review["parent"] == dispatch["seal"]
                and settlement.get("samples") == dispatch["samples"]
                and settlement.get("review_version") == self.review
                and review["event"] == event["event_id"] and review["order"] == event["sequence"]
                and review["before"] == dispatch["before"] and review["response"] == event["response_blob"]
                and review["ordinary"] is (event["action"]["id"] in range(1, 7)), "Rebound settlement receipt")
        require(nonnegative(dispatch["counters"]) and nonnegative(review["counters"])
                and all(review["counters"].get(k, -1) >= v for k, v in dispatch["counters"].items())
                and review["trials"][:len(dispatch["trials"])] == dispatch["trials"]
                and all(use in review["uses"] for use in dispatch["uses"]), "Prior paid work disappeared")
        fields = ("samples", "uses", "trials", "counters")
        require(type(review["replayed"]) is bool and
                (review["ordinary"] and not review["replayed"] or all(review[k] == dispatch[k] for k in fields)),
                "Isolated or replayed command gained post-action work")
        return {**dispatch, **{k: review[k] for k in fields}}, n

    def verify(self, event, decision, group, parent, *, activity=None):
        require(self.enabled == (decision is not None), "Inconsistent membership selector")
        if not self.enabled:
            return
        d = decision
        stamped(d, "seal")
        ref, seq = event["event_id"], event["sequence"]
        require(self.last_order < seq == d["sequence"] and d["before"] == event["before_ref"] == parent["event_id"]
                and event["completion"] == "confirmed" and ref not in self.settled
                and type(d["version"]) is int and d["version"] == 1, "Invalid membership transaction")
        self.last_order = seq
        self.sources[d["before"]] = group, parent["sequence"]
        if activity is None:
            activity = self.activity.pop(seq, []) + self.activity.pop(ref, [])
        retirements = [r["id"] for r in activity if r["kind"] == "retired"]
        require(len(retirements) == len(set(retirements)), "Duplicate retirement")
        for row in activity:
            if row["kind"] == "retired" and row["reason"] == "origin_withdrawn" and (
                    row["id"] not in {key_for(m) for m in d["methods"]}):
                self.publish(row, event)
        require(d["handler"] == self.uid and d["origin"] == (sources([self.seed])[0] if self.seed else None)
                and d["methods"] == self.expected_methods(), "Method used ahead of publication or after retirement")
        costs = [r for r in activity if r["kind"] == "settlement"]
        require(len(costs) == 1 and costs[0]["event"] == ref and costs[0]["sequence"] == seq
                and costs[0]["before"] == d["before"], "Missing unique settlement")
        d, prefix = self.checked_window(event, decision, costs[0])
        self.profile.accept(event, decision, costs[0], self.sources)
        methods = {m["approval"]: m for m in d["methods"]}
        c = Counter(d["counters"])
        require(nonnegative(c) and c["eligible"] == c["route_direct"] + c["route_demand"]
                == sum(v for k, v in c.items() if k.startswith("advice_"))
                and (c["eligible"] > 0) == bool(d["uses"])
                and (c["route_demand"] > 0) == any(u["route"] == "demand" for u in d["uses"]),
                "Reading denominator or delivered route changed")
        for u in d["uses"]:
            self.verify_use(u, methods)
            if self.revision:
                self.revisions.use(seq, "dispatch" if u in decision["uses"] else "review", u)
        point = Counter()
        pairs = [r for r in activity if r["kind"] == "comparison"]
        require(len(pairs) == len(d["trials"]) == c["paid_pairs"] - c["unsupported_cut"],
                "Comparison omitted or counted twice")
        accounting = self.component.check(d, pairs)
        point.update(accounting)
        if self.component.enabled and prefix is not None:
            prior = self.component.check(decision, pairs[:len(decision["trials"])])
            for name in ("component_issued", "component_served_calls", "component_trial_calls",
                         "component_served_inclusions", "component_trial_inclusions", "component_issue_ns"):
                point["review_"+name] += c[name] - decision["counters"].get(name, 0)
            for name, amount in accounting.items():
                point["review_"+name] += amount - prior[name]
        if self.cost_version or any("cost" in p for p in pairs):
            measured = Counter()
            for entry, trial in zip(pairs, d["trials"], strict=True):
                require(entry.get("cost") is not None and entry["cost"] == trial.get("cost"),
                        "Missing sealed comparison charge")
                measured.update(verify_pair_costs(entry))
            for name in PAIR_COST_FIELDS:
                key = "pair_" + name
                require(c[key] >= measured[key] and (c["unsupported_cut"] or c[key] == measured[key]),
                        "Changed comparison totals")
        pending = [dict(kind="paired", input=t["input"], price=t["price"]) for t in d["trials"]]
        for row in activity:
            if row["kind"] == "generation":
                seed = row["seed"]
                pending.append(dict(kind="seed", input=seed["source"], witness=seed["witness"], sample=seed["sample"]))
        # A fresh but unanswered reading need not have a candidate. If its
        # source disappeared during settlement it can never authorize use.
        if pending or not c["eligible"] or self.seed:
            require(d["samples"] == digest(pending), "Settlement used different pending evidence")
            if prefix is not None:
                require(prefix <= len(pending) and decision["samples"] == digest(pending[:prefix]),
                        "Dispatch acquired evidence from its own future")
        for position, (row, trial) in enumerate(zip(pairs, d["trials"], strict=True)):
            view = "dispatch" if position < len(decision["trials"]) else "review"
            self.observe_pair(row, trial, point, event["command_ref"], view)
        charge = costs[0]["counters"]
        if self.revision:
            reads = sum(len(p["input"]["rights"]) for p in pairs)
            duration = sum(p["input"]["profile_ns"] for p in pairs)
            require(c["profile_reads"] >= reads and c["profile_ns"] >= duration
                    and c["profile_ns"] <= c["screen_ns"] and (c["unsupported_cut"] or
                    (c["profile_reads"], c["profile_ns"]) == (reads, duration)),
                    "Uncharged authorized header reads")
        attempts = [r for r in activity if r["kind"] == "revision"]
        if attempts or self.revision:
            active = {key_for(r["price"]) for r in pairs}
            withdrawn = {r["id"] for r in activity if r["kind"] == "retired" and r["reason"] == "origin_withdrawn"}
            expected = {k for k in active - withdrawn if revision_cause(self.series[k])}
            require(self.revision and expected == {r["id"] for r in attempts} and len(attempts) == len(expected)
                    and len(attempts) == charge.get("revision_attempts", 0)
                    and sum(r["status"] == "candidate" for r in attempts) == charge.get("revised", 0)
                    and sum(r["ns"] for r in attempts) == charge.get("revision_ns", 0) <= charge["settlement_ns"]
                    and sum(r["bytes"] for r in attempts) == charge.get("revision_bytes", 0),
                    "Missing revision evidence or price")
            for row in attempts:
                self.publish(row, event)
                if row["status"] != "candidate" and row["entry"]["reason"] != "repeated_miss":
                    require(row["id"] in retirements, "Failed repair retained its license")
        require(nonnegative(charge) and all(charge.get(k) == v for k, v in d["counters"].items())
                and costs[0]["ns"] == charge["settlement_ns"], "Incorrect settlement price")
        for row in activity:
            if row["kind"] in ("settlement", "comparison", "revision"):
                continue
            if row["kind"] == "retired" and self.series[row["id"]]["phase"] == "retired":
                continue
            require(event["action"]["id"] in range(1, 7) or row["kind"] == "retired",
                    "Isolated command attributed to generation")
            self.publish(row, event)
        require(sum(r["kind"] == "generation" for r in activity) == charge.get("generated", 0)
                and sum(r["kind"] == "admission" for r in activity) == charge.get("admitted", 0)
                and len(retirements) == charge.get("retired", 0), "Uncharged membership change")
        for k in ("eligible", "route_demand", "generated", "admitted", "retired", "paid_pairs",
                  "component_issued", "component_trial_inclusions", "component_served_inclusions"):
            if charge.get(k):
                self.first.setdefault(k, seq)
        point.update(charge)
        if prefix is not None:
            point["review_commands"] += 1
            point["review_replayed"] += int(costs[0]["review"]["replayed"])
            point["review_eligible"] += c["eligible"] - decision["counters"].get("eligible", 0)
            point["review_demand"] += c["route_demand"] - decision["counters"].get("route_demand", 0)
        self.settled.add(ref)
        self.counts.update(point)
        self.records.append((event["command_ref"], event["action"]["id"], point))

    def report(self):
        actions = [(k, c) for k, a, c in self.records if a in range(1, 7)]
        windows = []
        for i in range(0, len(actions), 5):
            batch, counts = actions[i:i+5], Counter()
            for _, c in batch:
                counts.update(c)
            commands = [k for k, _ in batch]
            windows.append(window_prices(commands, counts,
                                         [p for k in commands for p in self.comparisons.get(k, ())]))
        total = self.counts
        status = ("adopted" if total["route_demand"] else "admitted_without_use" if total["admitted"] else
                  "unapproved" if total["generated"] else "no_training_source" if total["eligible"] else
                  "no_truth_only_consumer" if self.requests["member_request"] else "no_request_recorded")
        costs = paid_charge(total)
        profile = dict(cardinality_events=self.profile.events) if self.profile.enabled else {}
        if self.profile.gates:
            profile["cardinality_refusals"] = self.profile.refusals
        if self.revision:
            profile["observer_revisions"] = self.revisions.summary()
        return dict(counts=total, first=self.first, commands=len(self.records), ordinary=len(actions),
                    entry_status=status, execution_counters=self.requests, windows=windows,
                    independent_prices={k: group_prices(v) for k, v in self.prices.items()},
                    paired_local_ns=total["local_difference_ns"], paid_check_ns=costs,
                    unused_activity=sum(map(len, self.activity.values())), **profile)
