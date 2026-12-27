"""Reconstruct the eight proposal and ordering decisions from one paid prefix."""
from collections import Counter
from itertools import product
import math

from scripts.v21_permutation_routes import replay
from scripts.v21_scoped_claims import digest
from scripts.v21_source_routes import command, domain, require


def relation(p):
    return (p["source"] == "relation" and p["reason"] in ("test_delayed_effect", "test_history_response")
            and {"baseline", "prefix", "history", "action"} <= (p["subject"][-1] or {}).keys()
            and (p["subject"][-1]["history"] or {}).get("ticket") is None)


def preference(order, indirect, history):
    if not order:
        return None

    def key(r):
        unseen = history and order["history_active"] and not r["unseen"]
        info = r["information"] if indirect and order["scored"] else 0.0
        return r["priority"], unseen, -info, r["rank"]

    return min(order["rows"], key=key)["action"]


def expected_block(order, first):
    rows = [r for r in order["rows"] if r["action"] == first]
    rows.extend(r for r in order["rows"] if r["action"] != first)
    for r in rows:
        if order["delayed"]:
            yield r["action"], "test_delayed_effect"
        if r["unseen"]:
            yield r["action"], "test_history_response"


def original_positions(candidates, order, slots):
    require(bool(slots) == (order is not None), "unbound relation order")
    if order is None:
        return []
    require(all(type(order[k]) is bool for k in ("scored", "history_active", "delayed"))
            and order["rows"], "malformed order")
    for r in order["rows"]:
        info = r["information"]
        require(type(r["unseen"]) is bool and (not r["unseen"] or order["history_active"])
                and r["priority"][0] == (r["action"]["id"] == 6), "changed history or click rank")
        if order["scored"]:
            require(type(info) in (int, float) and math.isfinite(info) and info >= 0
                    and 1 <= r["action"]["id"] <= 6, "unknown score used")
        else:
            require(info is None, "unknown response received a rank")
    for k, indirect, history in (("baseline", False, False), ("circuit", True, False), ("preferred", True, True)):
        require(order[k] == preference(order, indirect, history), "changed relation preference")
    actual = [candidates[i-1] for i in slots]
    indexed = {}
    for i, p in zip(slots, actual, strict=True):
        o = p["subject"][-1]
        h = o["history"]
        require(o["prefix"] == order["prefix"] and o["baseline"] == order["baseline"]
                and not p["control"] and p["ready"] and "planning_service" not in p
                and ((h is None) == (p["reason"] == "test_delayed_effect"))
                and (h is None or h["changed_action"] == (p["action"] != order["circuit"])),
                "changed delayed or history task")
        indexed.setdefault((digest(p["action"]), p["reason"]), []).append(i)
    require([(p["action"], p["reason"]) for p in actual] == list(expected_block(order, order["preferred"])),
            "eligible order disagrees with the source")
    return [indexed[digest(a), reason].pop(0) for a, reason in expected_block(order, None)]


def check_routes(arb, previous, continued, *, enabled):
    saved = arb.get("circuit_routes")
    candidates = arb["candidates"]
    direct = [i for i, p in enumerate(candidates, 1) if p["source"] == "circuit"]
    slots = [i for i, p in enumerate(candidates, 1) if relation(p)]
    require(("circuit_routes" in arb) == bool(enabled and (direct or slots)), "missing information comparison")
    if not enabled or not (direct or slots):
        return
    require(isinstance(saved, dict) and all(not p["control"] and "scientific_question" not in p
            and "planning_service" not in p for p in candidates if p["source"] == "circuit"),
            "coupled direct offer")
    order = saved["order"]
    original = original_positions(candidates, order, slots)
    outcomes, cases, index = [], [], {}
    primary = None
    for offer, indirect, history in product((True, False), repeat=3):
        first = preference(order, indirect, history)
        positions = sorted(original, key=lambda i: candidates[i-1]["action"] != first)
        # Rebuild all eight domains independently, even if Julia shared a result.
        replace = dict(zip(slots, positions, strict=True))
        rows = [candidates[replace.get(i, i)-1] for i in range(1, len(candidates)+1) if offer or i not in direct]
        available = [p for p in rows if p["ready"]]
        eligible, active, rebuilt = domain(arb, available, previous, continued)
        key = bool(offer and direct), tuple(positions)
        seq = index.setdefault(key, len(index)+1)
        require(1 <= seq <= len(saved["outcomes"]), "missing computation")
        stored = saved["outcomes"][seq-1]
        cost = stored["cost"]
        require(cost is None if seq == 1 else type(cost) is dict
                and set(cost) == {"elapsed_ns", "allocated"}
                and all(type(x) is int and x >= 0 for x in cost.values()), "unmeasured comparison")
        trial = replay(rebuilt, available, eligible, active, "actual", observed=stored["result"]["trace"])
        result = dict(round=previous.round_number+int(not active), independent=sorted(eligible),
                      history=rebuilt["history_starts"], branches=rebuilt["branch_continuations"], trace=trial)
        outcome = dict(positions=positions, result=result, cost=cost)
        if seq > len(outcomes):
            outcomes.append(outcome)
        else:
            require(digest(outcome) == digest(outcomes[seq-1]), "inconsistent shared route")
        if primary is None:
            primary = trial
            require(positions == slots and trial["choice"] == command(arb["choice"])
                    and trial["eligible"] == sorted(arb["ranking_ready"]) and arb["round"] == result["round"],
                    "route disagrees with the actual round")
        cases.append(dict(direct=offer, indirect=indirect, history=history, preferred=first, id=seq,
                          changed_candidates=trial["eligible"] != primary["eligible"],
                          changed_question=trial["choice"]["question"] != primary["choice"]["question"],
                          changed_command=trial["choice"]["action"] != primary["choice"]["action"]))
    result = dict(version=1, direct_slots=direct, relation_slots=slots, order=order, outcomes=outcomes, cases=cases)
    require(digest(saved) == digest(result), "changed route or judgment")
    return result


class InformationAudit:
    def __init__(self, public, receipt, version):
        self.version = version
        self.public, self.receipt = public, receipt
        self.stats = Counter()
        self.cache = {}
        self.sources = None

    def scores(self, decision, event, arb, route):
        from tests.bench.v14_computation_process import close, design_scores, digest as version_digest, question_sources

        direct = [p for p in arb["candidates"] if p["source"] == "circuit" and p["reason"] == "test_circuit_structure"]
        designs = decision.get("information_designs", [])
        require(bool(direct) == ("information_designs" in decision) and len(designs) == len(direct),
                "missing posterior input")
        if direct and self.sources is None:
            self.sources = question_sources(self.public, self.receipt)
        by_command = {}
        for d, p in zip(designs, direct, strict=True):
            ledger, blob, _ = self.sources
            require(d["information_route_version"] == 1 and d["action"] == p["action"]
                    and d["before_ref"] == event["before_ref"] and p["unit"] == "nats"
                    and p["comparison_domain"]["target"] == d["comparison_domain"]
                    and d["question_scope"] == p["subject"] and d["schema_digest"] == blob(d["model_ref"])["job"]["schema_digest"],
                    "unrelated direct score")
            require(d["weight_version"] == version_digest(dict(generation=d["scope"], weights=d["weights"],
                    prior_events=d["weight_events"])), "changed weight version")
            require(len(set(d["weight_events"])) == len(d["weight_events"]) and all(
                self.receipt(k)[0]["sequence"] < event["sequence"] for k in d["weight_events"]),
                "future or repeated weight event")
            weighted = [(mid, math.exp(w)) for mid, w, status in d["weights"] if status == "supported"]
            require(all(status == "supported" or status == "excluded" and w is None
                        for mid, w, status in d["weights"]) and len(weighted) == len(d["covered_members"])
                    and all(m["id"] == mid and close(w, m["weight"])
                            for (mid, w), m in zip(weighted, d["covered_members"], strict=True)),
                    "partial or changed model weight")
            by_command[digest(d["action"])] = d
        if direct:
            for value, p in zip(design_scores(designs, blob, self.cache, ledger=ledger), direct, strict=True):
                require(close(value, p["information"]), "different posterior score")
        order = route["order"] if route else None
        secondary = decision.get("circuit_relation_order")
        require(("circuit_relation_order" in decision) == bool(order and order["scored"]),
                "unregistered indirect comparison")
        if secondary is not None:
            require(all(secondary[k] == order[k] for k in
                        ("preferred", "baseline", "circuit", "rows", "history_active")), "different indirect order")
            views = set()
            for r, d in zip(order["rows"], secondary["designs"], strict=True):
                source = by_command.get(digest(r["action"]))
                require(source and all(d.get(k) == v for k, v in source.items() if k != "weights")
                        and r["information"] == d["value"], "unpaid indirect input")
                views.add(tuple(d[k] for k in ("model_ref", "schema_digest", "weight_version",
                                               "comparison_domain", "question_scope")))
            require(len(views) == 1, "mixed indirect domains")

    def observe(self, decision, event, isolated):
        arb = decision.get("task_arbitration") or {}
        route = arb.get("circuit_routes")
        active = decision.get("information_route_version", 0)
        require(type(active) is int and active == self.version, "changed route version")
        if not active or isolated:
            require("circuit_routes" not in arb and "information_designs" not in decision, "unlicensed route")
            return
        self.scores(decision, event, arb, route)
        self.stats["decisions"] += 1
        if route is None:
            return
        self.stats["comparisons"] += 1
        self.stats["direct"] += int(bool(route["direct_slots"]))
        self.stats["indirect"] += int(bool((route["order"] or {}).get("scored")))
        self.stats["history"] += int(bool((route["order"] or {}).get("history_active")))
        self.stats["recomputations"] += len(route["outcomes"])-1
        self.stats["allocated"] += sum(o["cost"]["allocated"] for o in route["outcomes"][1:])
        self.stats["elapsed_ns"] += sum(o["cost"]["elapsed_ns"] for o in route["outcomes"][1:])
        for c in route["cases"][1:]:
            omitted = "_".join(k for k in ("direct", "indirect", "history") if not c[k])
            for key in ("changed_candidates", "changed_question", "changed_command"):
                self.stats[omitted+"_"+key] += int(c[key])
