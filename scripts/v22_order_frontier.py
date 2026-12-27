"""Replay a frozen association recall. This measures ordering, never action credit."""
from collections import Counter
import re

from scripts.v22_health import identity, require


def _hint_scores(info, names):
    # The subordinate support postings are frozen before tie-breaking.
    # Index by sorted instance id, never by the claimed output positions.
    hints = info["shape_hints"]
    require(type(hints) is list and len(hints) in (0, 2), "invalid support hints")
    scores = Counter()
    for hint in hints:
        indexes = hint["positions"]
        require(re.fullmatch("[0-9a-f]{64}", hint["hint"]) and indexes == sorted(set(indexes))
                and all(type(i) is int and 1 <= i <= len(names) for i in indexes),
                "invalid support posting")
        scores.update(names[i-1] for i in indexes)
    return scores


def _guard_use(info, ordered):
    use = info["guard_use"]
    if use is None:
        return None
    inputs = use["input"]
    require(set(use) == {"scope", "rule", "slot", "input", "order"}
            and isinstance(use["rule"], str) and use["rule"]
            and type(use["slot"]) is int and use["slot"] > 0
            and inputs and set(inputs) == set(ordered) and inputs[-1] == info["contrasts"]["ref"],
            "changed guard domain, query or owner")
    rank = {name: i for i, name in enumerate(ordered)}
    positions = sorted(range(1, len(inputs)+1), key=lambda i: rank[inputs[i-1]])
    require(identity(positions) == identity(use["order"]), "lost or reordered guard occurrence")
    return dict(owner=identity([use["scope"], use["rule"], use["slot"]]),
                occurrences=len(inputs), reordered=positions != list(range(1, len(inputs)+1)))


def check_ranking(info, known, possible, exact, functional, contexts, base, report):
    """Called after independent truth, prefix, binding, deletion and context checks."""
    names = sorted(info["eligible"])
    ranked = info["ranked"]
    require(sorted(ranked) == names, "discarded or repeated association instance")
    scores = _hint_scores(info, names)
    support = [{r["instance"] for r in rows} for rows in known]
    compatible = [{r["instance"] for r in rows} for rows in possible[base:]]
    votes = {i: [0 if i in yes else 1 if i in maybe else 2
                 for yes, maybe in zip(support[base:], compatible, strict=True)] for i in names}
    require(identity([votes[i] for i in ranked]) == identity(info["projection_votes"]),
            "projection disagreement or unknown suppressed")
    intrinsic = set.intersection(*support[:base])
    axes = tuple(range(len(compatible)))

    def reorder(selected, *, contextual=True):
        def priority(i):
            found = {votes[i][j] for j in selected}
            tier = 0 if found == {0} else 2 if found == {2} else 1
            full = i in intrinsic and (not selected or found == {0})
            return (not full, i not in functional, tier, contexts.get(i, 1) if contextual else 1, -scores[i], i)
        return sorted(names, key=priority)

    require(exact & set(names) == {i for i in names if i in intrinsic and not any(votes[i])},
            "association binding changed across projections")
    require(ranked == reorder(axes), "association ranking differs from the common answers")
    guard = _guard_use(info, ranked)
    if report is None:
        return

    def difference(order):
        moved = [i for i, (a, b) in enumerate(zip(ranked, order, strict=True)) if a != b]
        first = moved[0] if moved else None
        return dict(moved=len(moved), first=None if first is None else
                    dict(position=first+1, actual=ranked[first], without=order[first]))

    contrasts = info["contrasts"]
    removals = [dict(columns=a["columns"], witnesses=a["deletions"],
                     **difference(reorder([k for k in axes if k != j])))
                for j, a in enumerate(contrasts["alternatives"])]
    pending = {r["id"]: r["reason"] for r in contrasts["unresolved"]}
    rival = {i: pending.get(i, "eligible") for i in contrasts["eligible"]}
    rival.update({i: r for i, r in pending.items() if r in ("same_subject", "contained_subject")})
    for i in (info.get("spatial") or {}).get("conflicts", []):
        rival.setdefault(i, "spatial")
    # A neutral or unresolved rival is not a verified exclusion. Unknown
    # outcomes/objects do not supply negative examples for a success rate.
    unresolved = [i for i in sorted(rival) if set(votes[i]) != {2} and contexts.get(i) != 2]
    first = unresolved[0] if unresolved else None
    covered = len(rival)-len(unresolved)
    context = info["context"] or {}
    reference = contrasts["ref"]
    report.update(
        status="checked", instance=reference, guard=guard,
        action=int(info["requests"][0]["domain"].split("/")[2]),
        definition=identity([a["columns"] for a in removals] + [
            [context["predicates"][j-1] for j in a["selected"]] for a in context.get("alternatives", [])
            if context["status"] == "covered"]),
        population=len(names), projection_count=len(axes), removals=removals,
        conflicts=sum(0 in v and 2 in v for v in votes.values()),
        unknown=sum(1 in v for v in votes.values()),
        context_conflicts=sum(0 in v and 2 in v for v in context.get("answers", [])),
        opportunity=len(rival), separated=covered, missing=sum(i not in rival for i in pending),
        separation_complete=not unresolved if rival else None,
        first_error=None if not first else dict(instance=first, reason=rival[first], event=info["eligible"][first],
                                                votes=votes[first], context=contexts.get(first)),
        without_projections=difference(reorder(())), without_context=difference(reorder(axes, contextual=False)),
        without_both=difference(reorder((), contextual=False)),
    )


def order_frontier(info, sequence, cutoff):
    """Read one verified orders/recall body and public sequence at its recorder cutoff.

    A caller can also pass frontier={} to order_read to reuse that same full check.
    Older receipts are still verified but supply no counterfactual effect.
    """
    from tests.bench.v14_program_process import Evidence, order_read

    result = dict(status="unobserved", event=info["query_event"], cutoff=cutoff)
    order_read(info, Evidence(), {}, sequence, cutoff, frontier=result)
    return result


def frontier_observations(readings, cutoff):
    """One boolean per comparable guard/action for Monitor.record at this cutoff.

    Multiple calls or occurrences at one step cannot pad the five-opportunity
    windows. The owner includes trial scope, rule and port. Monitor.boundary
    handles the attempt/reset boundary in the ordinary observation stream.
    """
    observations = {}
    for row in readings:
        require(row["cutoff"] == cutoff, "association readings crossed a frozen step")
        if row["status"] != "checked" or row["guard"] is None or row["separation_complete"] is None:
            continue
        signal = "order_separation_" + row["guard"]["owner"] + "_" + str(row["action"])
        observations[signal] = observations.get(signal, True) and row["separation_complete"]
    return observations
