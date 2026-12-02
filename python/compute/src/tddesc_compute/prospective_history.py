"""Identify predictive states from independently dispatched future tests."""

from collections import defaultdict
from functools import cache

import numpy as np

from .worker import digest


def checked_opportunity(test, events):
    ticket = test["ticket"]
    if (test["format"] != "frozen-history-protocol/v1"
            or test["projection"] != "all_declared_action_prefixes"
            or ticket != digest({"model_ref": test["model_ref"], "column": test["column"],
                                 "before_ref": test["start"]})):
        raise ValueError("Unrecognized prospective history opportunity")
    trace = tuple(tuple(pair) for pair in test["steps"])
    receipts = test["receipts"]
    minimum = 1 if test.get("controlled_requirement") is not None else 2
    if len(trace) < minimum or not 1 <= len(receipts) <= len(trace):
        raise ValueError("Prospective history test has an invalid declared horizon")
    start = events[receipts[0]["event"]][0]
    if events[test["source"]][0] >= start or test["prediction"] != receipts[0]["prediction"]:
        raise ValueError("The source of a future test must precede its first dispatch")
    past = digest(["controlled-history-prefix", test["origin"]])
    history_order = []
    for step in test["history"]:
        position, origin, action = events[step["event"]]
        if origin != test["origin"] or action != step["input"]:
            raise ValueError("Prospective history changed a start observation")
        history_order.append(position)
        past = digest([past, step["input"], step["output"]])
    if (past != test["prefix"] or history_order != sorted(set(history_order))
            or (history_order and (history_order[-1] >= start or test["history"][-1]["event"] != test["start"]))
            or (not history_order and test["context"] != test["origin"])):
        raise ValueError("The declared future test lost its original history")

    before, status, reason = test["start"], "continuation", None
    applied, positions, seen = [], [], set()
    for (expected, _), receipt in zip(trace, receipts):
        event, boundary = receipt["event"], receipt["boundary"]
        if status != "continuation" or receipt["before"] != before or event in seen:
            raise ValueError("Prospective history crossed or duplicated a public receipt")
        before = event
        seen.add(event)
        if boundary == "public_reset":
            if receipt["input"] != "0:-1:-1" or any(receipt[k] is not None for k in ("output", "prediction")) or receipt["selected"]:
                raise ValueError("Prospective reset boundary is not a reset receipt")
        else:
            position, origin, action = events[event]
            if origin != test["origin"] or action != receipt["input"] or (positions and positions[-1] >= position):
                raise ValueError("Prospective history did not align the recorded intervention")
            if receipt["prediction"] is None or receipt["output"] is None:
                raise ValueError("A confirmed ordinary intervention lost its frozen history output")
            positions.append(position)
        executed = receipt["selected"] and receipt["input"] == expected and receipt["output"] is not None
        if executed != receipt["applied"]:
            raise ValueError("Prospective action alignment disagrees with its dispatch")
        if executed:
            applied.append(receipt)
        if boundary == "public_reset":
            status, reason = "terminated", boundary
        elif not executed:
            status, reason = "deviated", "outside_action_protocol" if receipt["input"] != expected else "not_selected"
        elif len(applied) == len(trace):
            status = "completed"
        elif boundary is not None:
            status, reason = "terminated", boundary
    if not applied or status != test["status"] or reason != test["reason"]:
        raise ValueError("Prospective opportunity lost its initiation or completion status")
    return {"ticket": ticket, "origin": test["origin"], "prefix": past, "trace": trace, "applied": applied, "start": start,
            "last": positions[-1], "events": seen, "status": status, "reason": reason}


class ProspectiveCells:
    def __init__(self, opportunities, overlapping):
        self.rows = defaultdict(lambda: defaultdict(list))
        for test in opportunities:
            actions = tuple(pair[0] for pair in test["trace"])
            for size in range(1, len(actions) + 1):
                actual = test["applied"][:size]
                reason = ("overlapping_receipts" if test["ticket"] in overlapping else
                          None if len(actual) == size else test["reason"] or test["status"])
                self.rows[test["prefix"]][actions[:size]].append((test["ticket"], actual, reason))

    def outcomes(self, prefix, word):
        return {tuple(r["output"] for r in actual) for _, actual, reason in self.rows[prefix][word] if reason is None}

    def measure(self, prefix, query):
        word, expected = tuple(zip(*query))
        return self.measure_word(prefix, word, lambda outputs: outputs == expected)

    def measure_word(self, prefix, word, matches):
        occurrences = self.rows.get(prefix, {}).get(word, ())
        observed, missing = [], []
        for ticket, actual, reason in occurrences:
            evidence = {"ticket": ticket, "events": [r["event"] for r in actual]}
            if reason is not None:
                missing.append({**evidence, "reason": reason})
            else:
                observed.append({**evidence, "matches": matches(tuple(r["output"] for r in actual))})
        matched = sum(r["matches"] for r in observed)
        return {"opportunities": len(occurrences), "observed": observed, "missing": missing,
                "matched": matched, "probability": matched / len(observed) if observed and not missing else None}


def trace_probability(state, trace, operators, termination):
    probability = 1.0
    for action, outcome in trace:
        branches = {symbol: state @ op for (a, symbol), op in operators.items() if a == action}
        masses = {symbol: float(value @ termination) for symbol, value in branches.items()}
        if (outcome not in masses or not all(np.isfinite(v) and -1e-8 <= v <= 1 + 1e-8 for v in masses.values())
                or not np.isclose(sum(masses.values()), 1, atol=1e-8, rtol=0)):
            return None
        mass = masses[outcome]
        if mass <= 0:
            return 0.0
        state = branches[outcome] / mass
        probability *= min(1.0, mass)
    return probability


def required_protocols(reason, queries):
    return {"status": "unknown", "reason": reason,
            "required_protocols": [[list(pair) for pair in q] for q in sorted(set(queries))]}


def required_observations(reason, cells, **details):
    return {"status": "unknown", "reason": reason,
            "required_cells": [{"prefix": prefix, "steps": [list(pair) for pair in query]}
                               for prefix, query in sorted(set(cells))], **details}


def successor_basis_request(training, basis, eligible, singles, probability, fit):
    coordinates = np.asarray(fit["observation_basis"])
    for row in fit["shifted_support"]:
        if row.get("closure_residual", 0) <= 1e-8:
            continue
        pair = tuple(row["symbol"])
        head = (pair,)
        shifts = [head + q for q in eligible]
        for parent in row["prefixes"]:
            marginal = probability(parent, head)
            if marginal <= 0:
                continue
            measured = np.asarray([marginal, *[probability(parent, q) for q in shifts]])
            if np.allclose(measured @ coordinates.T @ coordinates, measured, atol=1e-8, rtol=1e-8):
                continue
            child = digest([parent, *pair])
            tests = [*eligible, *((symbol,) + q for symbol in singles for q in eligible)]
            missing = [(child, test) for test in tests if probability(child, test) is None]
            if not missing or child in basis:
                continue
            trace = shifts[0]
            word = tuple(action for action, _ in trace)
            observed = training.measure_word(parent, word, lambda output: output[0] == pair[1])["observed"]
            source = next(r for r in observed if r["matches"])
            witness = {"parent": parent, "prefix": child, "head": list(pair), "ticket": source["ticket"],
                       "first_event": source["events"][0], "source": source["events"][-1]}
            return required_observations("unclosed_controlled_operator", missing, fit=fit, basis_extension=witness)
    return None


def distinguishing_basis_request(training, basis, eligible, singles, probability, fit, coordinates):
    indexed = dict(zip(basis, coordinates, strict=True))
    for support in fit["shifted_support"]:
        if support.get("closure_residual", 0) <= 1e-8:
            continue
        prefixes = support["prefixes"]
        span = np.asarray([indexed[h] for h in prefixes])
        head = (tuple(support["symbol"]),)
        for test in (head, *(head + q for q in eligible)):
            measured = np.asarray([probability(h, test) for h in prefixes])
            fitted = span @ np.linalg.lstsq(span, measured, rcond=None)[0]
            if np.allclose(fitted, measured, atol=1e-8, rtol=1e-8):
                continue
            prerequisites = [test, *((symbol,) + test for symbol in singles)]
            missing = [(h, probe) for h in basis for probe in prerequisites if probability(h, probe) is None]
            if not missing:
                continue
            witness = {"symbol": support["symbol"], "steps": [list(pair) for pair in test],
                       "measured": [{"prefix": h, **training.measure(h, test)} for h in prefixes]}
            return required_observations("unclosed_controlled_operator", missing, fit=fit, basis_refinement=witness)
    return None


def identify_query(prefix, query, training, validation, columns, fit_history_operators):
    @cache
    def probability(h, q):
        return training.measure(h, q)["probability"]

    response = probability(prefix, query)
    if response is None:
        return required_protocols("missing_controlled_response", [query])
    actions = {a for a, _ in query}
    singles = [q[0] for q in columns if len(q) == 1 and q[0][0] in actions]
    missing = actions - {a for a, value in singles if probability(prefix, ((a,value),)) is not None}
    if missing:
        return required_protocols("missing_controlled_one_step_domain", [min((pair,) for pair in query if pair[0] == a)
                                                                          for a in missing])
    eligible = [q for q in columns if all(a in actions for a, _ in q) and probability(prefix, q) is not None and
                all(probability(prefix, (pair,) + q) is not None for pair in singles)]
    if not eligible:
        return required_protocols("missing_controlled_shift",
                                  [(pair,) + query for pair in singles if probability(prefix, (pair,) + query) is None])
    # Retain only rows jointly observed under the same prospective prefix policy.
    basis = [h for h in training.rows if all(probability(h, q) is not None for q in eligible)]
    shifted = {}
    for h in basis:
        for action, output in singles:
            head = ((action, output),)
            marginal = probability(h, head)
            for q in eligible:
                word = (action,) + tuple(a for a, _ in q)
                joint = training.measure_word(h, word, lambda actual: actual[0] == output)["probability"]
                shift = head + q
                witness = {"prefix": h, "shift": [list(pair) for pair in shift]}
                if joint is not None and marginal is None:
                    return required_observations("missing_controlled_basis_marginal", [(h, head)],
                                                 comparison={**witness, "direct": marginal, "shifted": joint})
                if joint is not None and not np.isclose(joint, marginal, atol=1e-8, rtol=0):
                    return required_observations("inconsistent_controlled_shift_marginal", [(h, head), (h, shift)],
                                                 comparison={**witness, "direct": marginal, "shifted": joint})
                child = digest([h, action, output])
                direct = probability(child, q)
                measured = probability(h, shift)
                if (direct is not None and measured is not None and marginal is not None
                        and not np.isclose(marginal * direct, measured, atol=1e-8, rtol=0)):
                    return required_observations("inconsistent_independent_successor", [(h, shift), (child, q)],
                                                 comparison={**witness, "successor": child, "direct": direct,
                                                             "marginal": marginal, "shifted": measured})
        for pair in singles:
            shifted[h, pair] = [training.measure(h, (pair,)), *(training.measure(h, (pair,) + q) for q in eligible)]
    fit = {}
    coordinates, initial, termination, operators = fit_history_operators(fit, basis, prefix, eligible, singles, probability)
    if set(operators) != set(singles):
        missing = []
        for row in fit["shifted_support"]:
            if row["rank"] >= fit["rank"]:
                continue
            head = (tuple(row["symbol"]),)
            shifts = [head, *(head + subquery for subquery in eligible)]
            missing.extend((r["prefix"], shifts[j]) for r in row["missing"] for j in r["missing"])
        if missing:
            return required_observations("unclosed_controlled_operator", missing, fit=fit)
        extension = successor_basis_request(training, basis, eligible, singles, probability, fit)
        if extension is not None:
            return extension
        refinement = distinguishing_basis_request(training, basis, eligible, singles, probability, fit, coordinates)
        if refinement is not None:
            return refinement
        return {"status": "unknown", "reason": "unclosed_controlled_operator", "fit": fit}
    certificate = {
        "basis": [[list(pair) for pair in q] for q in eligible],
        "basis_prefixes": basis,
        "shifted_cells": [{"prefix": h, "symbol": list(pair), "cells": cells} for (h, pair), cells in shifted.items()],
        "fit": fit, "state": initial.tolist(), "termination": termination.tolist(),
        "operators": [{"test": list(pair), "matrix": op.tolist()} for pair, op in operators.items()],
    }

    def refuted_fit(reason, h, trace, projected):
        cell = training.measure(h, trace)
        source = cell["observed"][0]
        comparison = {"prefix": h, "steps": [list(pair) for pair in trace],
                      "measured": cell["probability"], "projected": projected,
                      "ticket": source["ticket"], "events": source["events"]}
        return required_observations(reason, [(h, trace)], fit_discrepancy=comparison, counterexample_fit=certificate)

    for h, state in zip(basis, coordinates):
        for q in eligible:
            projected = trace_probability(state, q, operators, termination)
            if projected is None or not np.isclose(projected, probability(h, q), atol=1e-8, rtol=0):
                return refuted_fit("inconsistent_controlled_operator", h, q, projected)
    projected = trace_probability(initial, query, operators, termination)
    if projected is None or not np.isclose(projected, response, atol=1e-8, rtol=0):
        return refuted_fit("inconsistent_controlled_response", prefix, query, projected)
    if not validation:
        return required_protocols("missing_later_same_protocol", [query])
    losses = []
    for later in validation:
        actual = tuple((r["input"], r["output"]) for r in later["applied"])
        likelihood = trace_probability(initial, actual, operators, termination)
        if likelihood is None or likelihood <= 0:
            counterexample = {"ticket": later["ticket"], "events": [r["event"] for r in later["applied"]],
                              "likelihood": likelihood}
            return required_observations("unpredicted_later_protocol_output", [(prefix, actual)],
                                         later_counterexample=counterexample, counterexample_fit=certificate)
        losses.append(-np.log(likelihood))
    return {"status": "qualified", "probability": projected, "heldout_log_loss": float(np.mean(losses)),
            **certificate}


def prospective_history(episodes, records, fit_history_operators):
    events = {s["event"]: (i, origin, s["input"]) for i, (origin, s) in
              enumerate((ep["origin"], s) for ep in episodes for s in ep["steps"])}
    if len({test["ticket"] for test in records}) != len(records):
        raise ValueError("Duplicate prospective history ticket")
    groups, owners = defaultdict(list), defaultdict(set)
    for test in records:
        opportunity = checked_opportunity(test, events)
        scope = digest({"origin": test["origin"], "scopes": test["scopes"], "projection": test["projection"]})
        groups[scope].append(opportunity)
        for receipt in opportunity["applied"]:
            owners[receipt["event"]].add(test["ticket"])
    overlapping = {ticket for tickets in owners.values() if len(tickets) > 1 for ticket in tickets}
    blocks = []
    for scope, opportunities in sorted(groups.items()):
        ordered = sorted(opportunities, key=lambda rep: (rep["start"], rep["ticket"]))
        cut = max(1, len(ordered) * 4 // 5)
        train, later = ordered[:cut], ordered[cut:]
        training = ProspectiveCells(train, overlapping)
        train_events = set().union(*(r["events"] for r in train))
        last_training = max(r["last"] for r in train)
        queries = {(r["prefix"], r["trace"]) for r in train}
        later_queries = {(r["prefix"], r["trace"]) for r in later}
        columns = {q[:n] for _, q in queries for n in range(1, len(q) + 1)}
        for prefix, row in training.rows.items():
            for word in row:
                columns.update(tuple(zip(word, outcome)) for outcome in training.outcomes(prefix, word))
        columns = sorted(columns)
        cells = [{"prefix": h, "cells": [{"column": i, **training.measure(h, q)}
                                         for i, q in enumerate(columns) if tuple(a for a, _ in q) in row]}
                 for h, row in training.rows.items()]
        results = []
        for prefix, query in sorted(queries | later_queries):
            opportunities = [r for r in later if r["prefix"] == prefix and r["trace"] == query]
            blocked = [r["ticket"] for r in opportunities if r["status"] != "completed" or r["ticket"] in overlapping
                       or r["start"] <= last_training or not train_events.isdisjoint(r["events"])]
            if (prefix, query) not in queries:
                check = required_protocols("missing_earlier_same_protocol", [query])
            elif blocked:
                check = required_protocols("incomplete_or_overlapping_later_protocol", [query])
            else:
                check = identify_query(prefix, query, training, opportunities, columns, fit_history_operators)
            results.append({"prefix": prefix, "steps": [list(pair) for pair in query],
                            "later_tickets": [r["ticket"] for r in opportunities], "blocked_later_tickets": blocked, **check})
        blocks.append({"scope": scope, "origin": ordered[0]["origin"], "absent_cell": "unmeasured",
                       "tests": [[list(pair) for pair in q] for q in columns], "matrix": cells,
                       "training_tickets": [r["ticket"] for r in train], "validation_tickets": [r["ticket"] for r in later],
                       "opportunities": [{"ticket": r["ticket"], "status": r["status"], "reason": r["reason"],
                                          "completed_prefix": [step["event"] for step in r["applied"]]} for r in ordered],
                       "queries": results})
    return {"method": "prospective-empirical-hankel-svd", "scope": "preregistered_action_prefixes",
            "overlapping_tickets": sorted(overlapping), "required_cell_version": 5, "blocks": blocks}
