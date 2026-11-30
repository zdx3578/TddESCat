"""Finite controlled predictive-state realization using measured Hankel entries."""

from collections import Counter, defaultdict

import numpy as np


def spectral_history(episodes):
    # Reserve entire episodes. A prefix shared by two recordings does not turn
    # overlapping suffixes of the same intervention into independent validation.
    cut = max(1, len(episodes) * 4 // 5)
    training, validation = episodes[:cut], episodes[cut:]
    result = {
        "method": "controlled-empirical-hankel-svd",
        "status": "incomplete",
        "scope": "observed_one_step_tests",
        "training_events": [s["event"] for ep in training for s in ep["steps"]],
        "validation_events": [s["event"] for ep in validation for s in ep["steps"]],
    }
    counts = defaultdict(lambda: defaultdict(Counter))
    outputs = defaultdict(set)
    for episode in training:
        past = ()
        for step in episode["steps"]:
            action, outcome = step["input"], step["output"]
            counts[past][action][outcome] += 1
            outputs[action].add(outcome)
            past += ((action, outcome),)
    tests = sorted((a, o) for a in outputs for o in outputs[a])
    basis = [past for past, cells in counts.items() if set(cells) == outputs.keys()]
    result.update(tests=[list(test) for test in tests], complete_prefixes=len(basis))
    if not tests or () not in basis or not validation:
        return {**result, "reason": "missing_initial_tests_or_independent_episodes"}

    def probability(past, action, outcome):
        observations = counts[past][action]
        return observations[outcome] / observations.total()

    h = np.array([[1.0, *(probability(past, *test) for test in tests)] for past in basis])
    _, singular, vt = np.linalg.svd(h, full_matrices=False)
    tol = np.finfo(float).eps * max(h.shape) * singular[0]
    rank = int((singular > tol).sum())
    coordinates = h @ vt[:rank].T
    states = dict(zip(basis, coordinates, strict=True))
    omega = vt[:rank, 0]
    operators = {}
    result.update(rank=rank, rank_tolerance=tol, singular_values=singular.tolist())
    for test in tests:
        source, successor = [], []
        for past in basis:
            weight = probability(past, *test)
            shifted = states.get(past + (test,))
            if weight == 0 or shifted is not None:
                source.append(states[past])
                successor.append(weight * shifted if weight else np.zeros(rank))
        if not source or np.linalg.matrix_rank(source) < rank:
            return {**result, "reason": "missing_shifted_tests", "test": list(test)}
        op, _, _, _ = np.linalg.lstsq(source, successor, rcond=None)
        if not np.allclose(np.asarray(source) @ op, successor, atol=1e-8, rtol=1e-8):
            return {**result, "reason": "basis_not_closed", "test": list(test)}
        operators[test] = op

    scores = []
    for episode in validation:
        state = states[()].copy()
        for step in episode["steps"]:
            action, actual = step["input"], step["output"]
            if action not in outputs or actual not in outputs[action]:
                return {**result, "reason": "unmeasured_heldout_test", "event": step["event"]}
            mass = {o: float(state @ operators[action, o] @ omega) for o in outputs[action]}
            if min(mass.values()) < -1e-10 or not np.isclose(sum(mass.values()), 1.0, atol=1e-8):
                return {**result, "reason": "invalid_heldout_distribution", "event": step["event"]}
            if mass[actual] <= 0:
                return {**result, "reason": "heldout_zero_likelihood", "event": step["event"]}
            scores.append(-np.log(mass[actual]))
            state = (state @ operators[action, actual]) / mass[actual]
    if not scores:
        return {**result, "reason": "empty_holdout"}
    return {
        **result, "status": "validated_observed_tests",
        "initial": states[()].tolist(), "termination": omega.tolist(),
        "operators": [{"test": list(test), "matrix": op.tolist()} for test, op in operators.items()],
        "heldout_log_loss": float(np.mean(scores)),
    }
