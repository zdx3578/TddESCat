"""Refine cheap monitoring guards from missed, independently certified conflicts.

The fixed checker owns the compatibility relation. A proposed guard can only
request an earlier check. It cannot clear a finding, grant control or change
what counts as a defect.
"""
from collections import Counter
from functools import lru_cache
from itertools import combinations
from pathlib import Path
import json

from .projection_learning import digest


def observe(decision, check):
    comparison = check.get("effect_comparison") or {}
    category = check.get("action_category") or {}
    return frozenset(k for k, value in {
        "isolated": category.get("status") == "isolated",
        "pending": comparison.get("status") == "pending",
        "owns_seed": comparison.get("seed") is not None and comparison["seed"] == check["event_ref"],
        "trial": check.get("repeat_confirmation"),
        "repeat": decision.get("repeat_confirmation"),
        "study": decision.get("effect_comparison"),
        "control": decision.get("controlled_response"),
    }.items() if value)


def incompatible(facts):
    # This independent obligation is monotone: observing more claims cannot
    # legalize a conflict. It is never inferred from the rate of failures.
    continuous = {"pending", "owns_seed", "trial", "repeat", "study", "control"}
    return "isolated" in facts and bool(continuous & facts)


def propose(witnesses):
    """Positive minimal conjunctions, validated against the abstract contract.

    This proof is restricted to upward-closed violations. No candidate over
    an unknown or absent value can be published as an affirmative guard.
    """
    accepted, rejected = set(), Counter()
    training = {}
    for identity, facts, missed in witnesses:
        row = (frozenset(facts), missed)
        if not identity or identity in training and training[identity] != row:
            raise ValueError("Changed inspection evidence")
        if type(missed) is not bool or incompatible(row[0]) != missed:
            raise ValueError("Uncertified training label")
        training[identity] = row
    normal = [facts for facts, missed in training.values() if not missed]
    if not normal:
        raise ValueError("Missing adjacent normal inspections")
    for facts, missed in training.values():
        if not missed:
            continue
        for size in range(1, len(facts)+1):
            for columns in combinations(sorted(facts), size):
                guard = frozenset(columns)
                if any(prior <= guard for prior in accepted):
                    continue
                if any(guard <= fields for fields in normal):
                    rejected["normal_collision"] += 1
                elif not incompatible(guard):
                    rejected["unproved"] += 1
                else:
                    accepted.add(guard)
    if not accepted:
        raise ValueError("No verified new inspection")
    guards = sorted(sorted(s) for s in accepted)
    return {"guards": guards, "rejected": dict(rejected), "version": digest(guards)}


@lru_cache(maxsize=1)
def learned_guards():
    # Reconstruct and prove the finite guards when the ordinary reviewer
    # starts. Keep the old verdict and exact origin separate from the rule.
    rows = json.loads(Path(__file__).with_name("inspection_witnesses.json").read_bytes())
    program = propose((r["sha256"], r["facts"], r["missed"]) for r in rows)
    return tuple(map(frozenset, program["guards"])), program["version"]


def obligation_conflict(decision, check):
    category = check.get("action_category") or {}
    # Every admissible rule requires this positive fact. Skip all remaining
    # input generation on the ordinary path.
    if category.get("status") != "isolated":
        return None
    facts = observe(decision, check)
    guards, version = learned_guards()
    matched = [sorted(g) for g in guards if g <= facts]
    if not incompatible(facts):
        return None
    return dict(version=version, matched=matched, facts=sorted(facts),
                route="learned" if matched else "new_counterexample")
