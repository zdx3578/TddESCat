"""Three horizons share a precommitted branch. A later one-step prediction is a separate comparator."""

from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from tests.bench.v21_unseen_protocol import require


HORIZONS = (2, 3, 5)


def difference(predicted, actual):
    require(predicted.shape == actual.shape, "incomparable image shape")
    mask = predicted != actual
    if not mask.any():
        return None
    y, x = divmod(int(mask.argmax()), mask.shape[1])
    return dict(x=x, y=y, predicted=int(predicted[y, x]), actual=int(actual[y, x]), errors=int(mask.sum()))


def ordered_difference(forecast, actual):
    for n, (a, b) in enumerate(zip(forecast, actual), 1):
        error = difference(a, b)
        if error:
            return dict(window=n, **error)
    if len(forecast) != len(actual):
        return dict(window=min(len(forecast), len(actual))+1, expected=len(forecast), actual=len(actual))
    return None


@dataclass
class Verdict:
    endpoint: bool | None
    explicit: bool
    order: bool | None
    length: bool | None
    prior: bool | None
    endpoint_error: dict | None
    order_error: dict | None
    prior_error: dict | None
    expected: int | None
    actual: int


def settle(proposal, item):
    if proposal is None:
        return Verdict(None, False, None, None, None, None, None, None, None, len(item.frames))
    prior_error = difference(proposal.before, item.prior)
    prior = prior_error is None
    exact = end_error = None
    if proposal.endpoint is not None:
        end_error = difference(proposal.endpoint, item.frames[-1])
        exact = end_error is None
    good = path_error = None
    if proposal.frames:
        path_error = ordered_difference(proposal.frames, item.frames)
        good = path_error is None
    length = proposal.count == len(item.frames) if proposal.count is not None else None
    require(good is not True or (exact is True and length is True), "ordered output without endpoint")
    return Verdict(exact, proposal.origin in ("net", "hold"), good, length, prior,
                   end_error, path_error, prior_error, proposal.count, len(item.frames))


def quality(results, field):
    """Known, correct, known contradiction, first unknown, first wrong. No unknown is ever a hit."""
    flags = [getattr(item, field) for item in results]
    missing = next((k for k, value in enumerate(flags, 1) if value is None), None)
    error = next((k for k, value in enumerate(flags, 1) if value is False), None)
    return dict(complete=missing is None, exact=missing is None and error is None,
                missing=missing, error=error)


def firsts(results):
    data = {}
    for field in ("endpoint", "order", "length", "prior"):
        value = quality(results, field)
        if value["missing"] is not None:
            data[f"{field}_unknown"] = value["missing"]
        if value["error"] is not None:
            k = value["error"]
            row = results[k-1]
            issue = getattr(row, field + "_error", None)
            if field == "length":
                issue = dict(expected=row.expected, actual=row.actual)
            data[f"{field}_error"] = dict(depth=k, **(issue or {}))
    return data


def boundaries(section):
    for k, event in enumerate(section, 1):
        if k > 1 and event.reset:
            return k, "reset"
        if event.boundary:
            return k, event.boundary
    return None, None


def classify(section, results, later, horizon):
    """Partition every starting dispatch. All reasons up to the first boundary remain observable."""
    position, boundary = boundaries(section)
    tail = len(section) < horizon
    reason = boundary or ("tail" if tail else "comparable")
    base = section[0]
    stats = Counter(starts=1, tail=int(tail), crosses_reset=int(any(r.reset for r in section[1:])),
                    has_action7=int(any(r.command[0] == 7 for r in section)),
                    includes_terminal=int(any(r.boundary == "terminal" for r in section)),
                    includes_level=int(any(r.boundary == "level" for r in section)),
                    includes_parameter=int(any(r.command[0] == 6 for r in section)),
                    menu_changed=int(any(r.menu != base.menu for r in section)),
                    menu_disallows=int(any(r.command[0] not in base.menu for r in section)))
    if reason != "comparable":
        stats["excluded_" + reason] += 1
        return stats, dict(why=reason, depth=position or len(section)+1)
    require(len(results) == len(later) == horizon, "incomplete comparison")
    stats.update(comparable=1, windows=sum(r.actual for r in results), multi=int(any(r.actual > 1 for r in results)),
                 known_predecessors=int(all(r.prior is not None for r in results)),
                 accurate_predecessors=int(all(r.prior is True for r in results)))
    signatures = {}
    for label in ("endpoint", "order", "length"):
        q = quality(results, label)
        refresh = quality(later, label)
        signatures[label] = q["exact"]
        stats[label+"_complete"] += q["complete"]
        stats[label+"_all"] += q["exact"]
        stats[label+"_wrong"] += int(q["error"] is not None)
        stats[label+"_unknown"] += int(q["missing"] is not None)
        stats[label+"_fresh_roots"] += refresh["exact"]
        stats[label+"_fresh_only"] += refresh["exact"] and not q["exact"]
        stats[label+"_frozen_only"] += q["exact"] and not refresh["exact"]
        for kind in ("missing", "error"):
            if q[kind] is not None:
                stats[f"{label}_first_{kind}_{q[kind]}"] += 1
    nonempty = not np.array_equal(base.prior, section[-1].frames[-1])
    valid = all(row.explicit for row in results)
    end = signatures["endpoint"]
    explicit = valid and end
    order = signatures["order"]
    final = results[-1].endpoint is True
    stats.update(explicit_complete=int(valid), explicit_all=int(explicit), final_known=int(results[-1].endpoint is not None),
                 final_exact=int(final), final_only=int(final and not end), all_via_order=int(end and not explicit),
                 exact_end_inexact_order=int(end and not order), nonempty=int(nonempty),
                 nonempty_final=int(final and nonempty), nonempty_all=int(end and nonempty),
                 nonempty_order=int(order and nonempty), multi_order=int(order and any(r.actual > 1 for r in results)))
    if len(base.proposals) < horizon:
        stats["stop_" + base.proposals[-1].next] += 1
    signature = dict(why=reason, **signatures, explicit=explicit, final=final, nonempty=nonempty)
    return stats, signature


def review_game(name, rows, emit):
    """One factual comparison per issued node, reused across the overlapping windows."""
    total = defaultdict(Counter)
    by_action = defaultdict(lambda: defaultdict(Counter))
    stops = Counter()
    fresh = [settle(row.proposals[0], row) if not row.boundary else None for row in rows]
    for i, root in enumerate(rows):
        section = rows[i:i+max(HORIZONS)]
        cut, why = boundaries(section)
        active = section[:cut-1] if cut else section
        signed = root.proposals
        require(0 < len(signed) <= len(section), "unexpected horizon")
        stop = signed[-1].next
        stops[stop] += 1
        results = [fresh[i]] if active else []
        for j in range(1, len(active)):
            results.append(settle(signed[j] if j < len(signed) else None, active[j]))
        outcomes = {}
        for n in HORIZONS:
            scores, summary = classify(section[:n], results[:n], fresh[i:i+n], n)
            total[n].update(scores)
            by_action[root.command[0]][n].update(scores)
            outcomes[n] = summary
        emit(dict(capture=name, step=root.number, length=len(signed), stopped=stop,
                  first_boundary=why, boundary_at=cut, first=firsts(results), horizons=outcomes))
    return dict(totals=total, by_first_action=by_action, stops=stops)


def aggregate(records):
    grouped = defaultdict(Counter)
    by_action = defaultdict(lambda: defaultdict(Counter))
    stops = Counter()
    for result in records:
        stops.update(result["stops"])
        for n, values in result["totals"].items():
            grouped[int(n)].update(values)
        for action, strata in result["by_first_action"].items():
            for n, values in strata.items():
                by_action[int(action)][int(n)].update(values)
    require(set(grouped) == set(HORIZONS), "missing horizons")
    for n, stats in grouped.items():
        excluded = sum(v for k, v in stats.items() if k.startswith("excluded_"))
        require(stats["starts"] == sum(stops.values()) == stats["comparable"] + excluded, "lost start")
        require(stats == sum((r[n] for r in by_action.values()), Counter()), "lost action class")
        require(stats["order_all"] <= stats["endpoint_all"] <= stats["final_exact"] <= stats["comparable"],
                "nonmonotone exactness counts")
        for task in ("endpoint", "order", "length"):
            ready = stats[task+"_complete"]
            require(ready + stats[task+"_unknown"] == stats["comparable"] and stats[task+"_all"] <= ready and
                    stats[task+"_fresh_roots"] - stats[task+"_fresh_only"] ==
                    stats[task+"_all"] - stats[task+"_frozen_only"], "inconsistent accounting")
    return dict(totals=grouped, by_first_action=by_action, stops=stops)
