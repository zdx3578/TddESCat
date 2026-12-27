"""Recompute all phase proposals and read positions from pre-action public roles."""
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import tomllib

import numpy as np

from scripts.v14_public_validation import semantic_digest
from scripts.v21_order_transfer import canon, family, order_prefix, require, training_set


CONFIG = Path(__file__).parents[2] / "config/v21_role_vectors.toml"
AXES = ("set", "attribute", "condition", "object", "mechanism", "time")


class Phases:
    def __init__(self, cfg):
        require(cfg["version"] == 1 and cfg["generator"] == "sha256-big-endian-u32-phase-v1", "wrong phase version")
        self.d = cfg["dimensions"]
        self.tol = cfg["tie_tolerance"]
        self.word = lru_cache(maxsize=16384)(self.word)

    def word(self, tag, value):
        raw = b"".join(hashlib.sha256(canon(["phase-v1", self.d, tag, value, i]).encode()).digest()
                       for i in range((self.d+7)//8))
        nums = np.frombuffer(raw, dtype=">u4")[:self.d]
        return np.exp(2j*np.pi*nums/2**32)

    def structure(self, bindings):
        result = np.zeros(self.d, dtype=np.complex128)
        for k, v in bindings:
            result += self.word("role", k) * self.word("attribute", v)
        return result

    def score(self, bindings, alternatives):
        vector = self.structure(bindings)
        norm = np.linalg.norm(vector)
        unbound = {}
        cache = {}
        available = {k for k, v in bindings}
        scores = []
        for option in alternatives:
            terms = []
            for k, v in option:
                if k not in available:
                    continue
                if k not in unbound:
                    unbound[k] = vector / self.word("role", k)
                if (k, v) not in cache:
                    cache[k, v] = (np.vdot(self.word("attribute", v), unbound[k]).real /
                                   (norm * np.sqrt(self.d))) if norm > self.tol else None
                terms.append(cache[k, v])
            scores.append(sum(terms)/len(terms) if terms and norm > self.tol else None)
        chunks = []
        if None in scores:
            chunks = [list(range(1, 1+len(scores)))]
        else:
            for j in sorted(range(1, 1+len(scores)), key=lambda i: -scores[i-1]):
                if not chunks or scores[chunks[-1][-1]-1] - scores[j-1] > self.tol:
                    chunks.append([])
                chunks[-1].append(j)
        return dict(order=[k for group in chunks for k in sorted(group)], ties=list(map(len, chunks)),
                    scores=scores, unbindings=len(unbound), scalar_products=len(cache))


def tokens(role, action):
    a, b = min(x for x, _ in role.cells), min(y for _, y in role.cells)
    shape = semantic_digest(sorted((x-a, y-b) for x, y in role.cells))
    point = action["id"] == 6
    words = [("focus", shape), ("interface", "point" if point else "button")]
    if point:
        words.append(("relative-point", canon([action["x"]-a, action["y"]-b])))
    return words + axis_tokens(role)


@lru_cache(maxsize=8192)
def axis_tokens(role):
    words = []
    for k, cells in zip(AXES, role.axes):
        if cells is None:
            continue
        if not cells:
            words.append((k, "empty"))
        elif k == "time":
            words.extend((f"time/{i}", value) for i, value in enumerate(cells, 1))
        else:
            words.extend((k, value) for value in sorted(cells))
    return words


def match_scores(actual, recomputed, tol):
    require(len(actual) == len(recomputed), "changed score count")
    for x, y in zip(actual, recomputed):
        require((x is y is None) or (x is not None and y is not None and abs(x-y) < tol/4), "changed phase score")


def direct_order(target, source):
    def rank(i):
        r = source[i-1][1].role
        flags = tuple(x is not None and x == y for x, y in zip(target.axes, r.axes))
        return (not all(flags), not (flags[2] and flags[4]), not flags[3], not flags[1], not flags[5], -sum(flags))
    return sorted(range(1, 1+len(source)), key=rank)


def check_positions(raw, order, selected, source):
    eligible = set(selected["compatible"])
    projected = {i for h in selected["hypotheses"] for i in h["hits"]}
    active = {i for h in selected["hypotheses"] if not h["withdrawn"] for i in h["hits"]}
    walked = [source[i-1][0] for i in order]
    require(next((i for i in walked if i in eligible), None) == raw["first_joint"], "incorrect first joint row")
    for key, rows in (("first_eligible", eligible), ("first_projection", projected), ("first_read", active)):
        position = next((n for n, i in enumerate(walked, 1) if i in rows), None)
        require(position == raw[key], "incorrect first admissible proof")
    for key in ("time", "bytes", "gctime"):
        require(np.isfinite(raw[key]) and raw[key] >= 0, "unpriced role order")


def check_guard_phases(cert, events, observation, *, root=None):
    """Reread each rebound component, independent of the Julia similarity and ranking."""
    from dataclasses import replace
    from scripts.v14_public_prefix import receipt_boundary
    from scripts.v21_order_transfer import role_inputs
    from tests.bench.v14_numeric_process import guard_role_order

    report = cert["role_recall"]
    mapping = guard_role_order(cert)
    views = cert["incidence_views"]
    require(views and all(v["operands"] == views[0]["operands"] for v in views),
            "guard role has no common occurrence witness")
    operands = views[0]["operands"]
    require(len(operands) == len(mapping), "missing guard source")
    history = {}

    def previous(ref):
        if ref not in history:
            codes, seen, key = [], set(), ref
            while key is not None and key != root:
                require(key not in seen, "cyclic guard command history")
                seen.add(key)
                event = events[key]
                code, before = event["action"]["id"], event["before_ref"]
                if code not in range(1, 7) or before is None:
                    break
                prior, current = observation(before), observation(key)
                h, w = len(prior["frame"][-1]), len(prior["frame"][-1][0])
                if (receipt_boundary(event, prior, current) != "continuous" or current["state"] != "NOT_FINISHED"
                        or any(len(f) != h or any(len(r) != w for r in f) for f in current["frame"])):
                    break
                codes.append(code)
                key = before
            history[ref] = tuple(reversed(codes))
        return history[ref]

    def occurrence(pos):
        i = mapping[pos-1]
        operand, row = operands[i], cert["comparison"][i]
        eid, before = row["event_ref"], row["before_ref"]
        event = events[eid]
        require(event["before_ref"] == before == operand["before"] and eid == operand["event"]
                and event["completion"] == "confirmed",
                "unverified guard occurrence")
        return eid, before, event["action"], operand

    def features(pos, *, optional=False):
        _, before, action, operand = occurrence(pos)
        prior = observation(before)
        frame, support = prior["frame"][-1], operand["support"]
        require(not operand.get("grouping"), "grouped guard occurrence")
        cells = {(x, y) for x, y, _ in support}
        if optional and action["id"] == 6 and (action["x"], action["y"]) not in cells:
            return None
        roles = role_inputs(prior, action, previous(before), {})
        if not (cells and len(cells) == len(support) and min(cells) in roles
                and cells == roles[min(cells)].cells and all(frame[y][x] == c for x, y, c in support)):
            require(optional, "inexact guard members")
            return None
        role = roles[min(cells)]
        # The trial reader has no closed command menu or mechanism observation.
        role = replace(role, axes=(*role.axes[:2], None, role.axes[3], None, role.axes[5]))
        key = (prior["game_id"], prior["guid"], prior["levels_completed"], len(frame), len(frame[0]),
               action["id"], role.key)
        return key, tokens(role, action), (frame, previous(before), action)

    # A source ignored in the proposed permutation can close the exact
    # binding or supply a competing match. Rebuild the full source domain.
    query = report["query"]
    target, words, reference = features(query)
    eid, before, action, operand = occurrence(query)
    binding = sorted(operand["support"])
    others = {}
    for pos in range(1, len(mapping)+1):
        ref, prior, command, arg = occurrence(pos)
        if (ref == eid or prior == before or command["id"] != action["id"] or arg.get("grouping")
                or len(arg["support"]) != len(binding)):
            continue
        require(command != action or sorted(arg["support"]) != binding, "existing exact guard binding")
        item = features(pos, optional=True)
        if item is not None and item[0] == target and item[2] != reference:
            others[pos] = item[1]
    require(list(others) == report["positions"], "foreign or omitted guard binding")
    score = Phases(tomllib.loads(CONFIG.read_text())["symbols"]).score(words, list(others.values()))
    require(score["order"] == report["order"] and score["ties"] == report["ties"], "inconsistent phase response")
    return dict(query=report["query"], inspected=len(others), first=report["first_valid"])


def check_phases(paths, limit, proposals, verified):
    # The reference was checked by scripts.v21_order_transfer. Reconstruct
    # the action domain again and align every role to that exact comparison.
    catalog = training_set(paths, limit)
    cfg = tomllib.loads(CONFIG.read_text())["symbols"]
    phases = Phases(cfg)
    stats = Counter()
    for path in paths:
        for q, roles in order_prefix(path, limit):
            if q is None:
                continue
            test = json.loads(next(proposals))
            original = json.loads(next(verified))["frozen"]
            reference = {tuple(p["site"]): p for p in original.pop("proposals") if p["observed"]}
            trials = test.pop("trials")
            require(original == test == q and len(trials) == len(reference), "changed cohort")
            for row in trials:
                site = tuple(row["site"])
                selected = reference.pop(site)
                role = roles[site]
                key = role.key
                frozen = [r for r in catalog[key] if family(r.game) != family(q["game"])]
                source = [(i, r) for i, r in enumerate(frozen, 1) if r.value is not None]
                require(row["n"] == len(source) and row["key"] == key, "changed posting")
                target = tokens(role, q["action"])
                # Exact template and relative point are enforced by the common
                # key. All roles use the local relative point, never raw x/y.
                prefix = target[:3] if q["action"]["id"] == 6 else target[:2]
                supplied = [prefix + axis_tokens(r.role) for _, r in source]
                vector = phases.score(target, supplied)
                expected = direct_order(role, source)
                actual = row["phase"]
                match_scores(actual["scores"], vector.pop("scores"), phases.tol)
                require(all(actual[k] == v for k, v in vector.items()), "altered ties, order or phase work")
                require(row["exact"]["order"] == expected, "altered direct comparison")
                for mode in ("exact", "phase"):
                    raw = row[mode]
                    check_positions(raw, raw["order"], selected, source)
                    stats[mode+"_seconds"] += raw["time"]
                    stats[mode+"_allocated"] += raw["bytes"]
                stats["questions"] += 1
                stats["reordered"] += expected != actual["order"]
                stats["dot_products"] += actual["scalar_products"]
                stats["unbindings"] += actual["unbindings"]
                a, b = row["exact"]["first_read"], actual["first_read"]
                if a is not None:
                    stats["usable"] += 1
                    stats["exact_visits"] += a
                    stats["phase_visits"] += b
                    stats["earlier" if b < a else "later" if b > a else "same"] += 1
            require(next(verified, None) is not None and not reference, "missing role coverage")
    require(next(proposals, None) is None and next(verified, None) is None, "unbound phase receipts")
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("proposals", type=Path)
    parser.add_argument("verified", type=Path)
    parser.add_argument("limit", type=int)
    parser.add_argument("public", type=Path, nargs="+")
    args = parser.parse_args()
    with args.proposals.open() as p, args.verified.open() as v:
        print(json.dumps(check_phases(args.public, args.limit, p, v), sort_keys=True))
