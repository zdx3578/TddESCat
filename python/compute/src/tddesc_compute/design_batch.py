"""Reuse CirKit views across prospective evidence rows within one verified draw set."""
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import chain, product
import math

import numpy as np
import torch

from .circuit_adapter import QueryMass, conditioned_values, supported_assignment
from .service_work import measured_work


# A memory bound only. Crossing it starts another group for the same frozen
# request. Changing this value must not change the cases or draws examined.
MASS_CELLS = 1 << 20


class Marginals:
    def __init__(self, model):
        self.model = model
        self.index = {}
        self.requests = 0

    def key(self, row):
        # The compiler removes only unit carriers. Support is checked on
        # the complete logical assignment before entering this image.
        return tuple(row[i] for i in self.model.active)

    def bind(self, key):
        self.requests += 1
        return self.index.setdefault(key, len(self.index))

    def plan(self, row, columns, targets, dimensions):
        allowed = supported_assignment(self.model.structure, row)
        fixed = [None if i in columns else v for i, v in enumerate(row)] if columns else row
        if not allowed:
            if columns and supported_assignment(self.model.structure, fixed):
                return dict(status="excluded_by_evidence", reason="structurally_impossible_random_evidence")
            return dict(status="out_of_domain", reason="structurally_unsupported_input")
        base = self.key(row)
        reference = self.key(fixed) if columns else None
        cells = []
        for values in product(*(range(n) for n in dimensions)):
            assignment = list(row)
            for j, value in zip(targets, values, strict=True):
                assignment[j] = value
            cells.append(self.key(assignment) if supported_assignment(self.model.structure, assignment) else None)
        return base, reference, cells

    def fits(self, plan, capacity):
        if isinstance(plan, dict):
            return True
        base, reference, cells = plan
        available = capacity - len(self.index)
        if len(cells) + 2 <= available:
            return True
        new_keys = set()
        for key in chain((base, reference), cells):
            if key is not None and key not in self.index:
                new_keys.add(key)
                if len(new_keys) > available:
                    return False
        return True

    def allocate(self, plan):
        if isinstance(plan, dict):
            return plan
        base, reference, cells = plan
        slot = self.bind(base)
        fixed = self.bind(reference) if reference is not None else slot
        return slot, fixed, [self.bind(key) if key is not None else None for key in cells]

    @torch.no_grad()
    def run(self, target, draws, work):
        groups = defaultdict(list)
        for key, slot in self.index.items():
            missing = tuple(i for i, v in enumerate(key) if v is None)
            groups[missing].append((key, slot))
        batches = []
        for missing, cases in groups.items():
            selector = np.array([slot for _, slot in cases])
            inputs = None if len(missing) == len(self.model.active) else torch.tensor(
                [[0 if v is None else v for v in key] for key, _ in cases], dtype=torch.long)
            batches.append((selector, QueryMass(self.model.integrated(missing), inputs)))
        n = len(draws)
        work.update(batch_groups=1, design_bindings=n*self.requests, evaluated_masses=n*len(self.index),
                    circuit_calls=n*sum(mass.calls for _, mass in batches), draw_updates=n if groups else 0)
        result = np.empty((n, len(self.index)), dtype=np.float64)
        if not groups:
            return result
        for i, draw in enumerate(draws):
            target.set_position(draw)
            for selector, mass in batches:
                values = mass()
                result[i, selector] = values.reshape(len(selector)).double().numpy()
        return result


def planned_batches(model, cases, count, width, targets, dimensions):
    # A structural zero has no matrix column. The complete logical layout,
    # including zeros, is bounded separately. As before, a single design
    # larger than the budget is indivisible and must be evaluated in full.
    capacity = MASS_CELLS // count
    plan_limit = max(1, MASS_CELLS // max(count, width + 2))
    image, plans = Marginals(model), []
    for row, columns in cases:
        plan = image.plan(row, columns, targets, dimensions)
        if plans and (len(plans) >= plan_limit or not image.fits(plan, capacity)):
            yield image, plans
            image, plans = Marginals(model), []
        plans.append(image.allocate(plan))
    if plans:
        yield image, plans


def predict(plan, values, posterior, dimensions, projections, axes, integral):
    if isinstance(plan, dict):
        return plan
    base, reference, cells = plan
    support = [slot is not None for slot in cells]
    probabilities, logs, evidence = [], [], []
    for row in values:
        denominator = float(row[base])
        if not math.isfinite(denominator):
            return dict(status="unknown", reason="nonfinite_input_log_mass")
        scores = [float(row[j]) if j is not None else -math.inf for j in cells]
        forecast = conditioned_values(denominator, support, scores)
        if forecast["status"] != "supported":
            return forecast
        if not math.isfinite(row[reference]):
            return dict(status="unknown", reason="random_evidence_mass_unavailable")
        evidence.append(denominator - float(row[reference]))
        probabilities.append(forecast["probabilities"])
        logs.append([v if v is not None else -math.inf for v in forecast["log_probabilities"]])
    chains = np.asarray(probabilities).reshape(len(posterior["chains"]), -1, len(cells))
    return integral(posterior, dimensions, projections, axes, chains, logs, evidence, support)


def design_batch(target, posterior, targets, rows, random, dimensions, projections, axes, integral):
    # Insertion order preserves the request order. Only a complete evidence
    # vector AND its conditioning contract authorize reuse of an integral.
    unique = {}
    slots = [unique.setdefault((tuple(row), tuple(sorted(columns))), len(unique))
             for row, columns in zip(rows, random, strict=True)]
    draws = torch.tensor([d for c in posterior["chains"] for d in c["draws"]], dtype=torch.float64)
    count = len(draws)
    width = math.prod(dimensions)
    work = Counter(designs=len(rows), distinct_designs=len(unique), draws=count,
                   requested_draws=len(rows)*count, requested_outcomes=len(rows)*count*width)
    answers = []
    for image, plans in planned_batches(target.model, unique, count, width, targets, dimensions):
        values = image.run(target, draws, work)
        answers.extend(predict(plan, values, posterior, dimensions, projections, axes, integral) for plan in plans)
        del values
    report = measured_work.get()
    if report is not None:
        # An entirely unsupported menu still declares its zero physical work.
        for key in ("mass_calls", "mass_blocks", "mass_values", "mass_padding"):
            report.setdefault(key, 0)
        report.update(work)
    return [answers[slot] if slot == i else deepcopy(answers[slot]) for i, slot in enumerate(slots)]
