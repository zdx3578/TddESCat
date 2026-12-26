"""Independently verify finite readouts actually returned to the live learner."""
from collections import Counter
import re


def require(test, message):
    if not test:
        raise ValueError(message)


def integer(x):
    return type(x) is int


def positive(x):
    return integer(x) and x > 0


def ordered_rows(rows, arity):
    require(isinstance(rows, list) and rows and all(isinstance(row, list) and len(row) == arity
            and all(map(integer, row)) for row in rows) and all(a < b for a, b in zip(rows, rows[1:])),
            "Noncanonical native action input")
    return tuple(map(tuple, rows))


def minimal(rows):
    # Exhaustive subset order, forward incidence index and no GAP masks.
    for i, mask in enumerate(sorted(range(128), key=lambda v: (v.bit_count(), v)), 1):
        classes = {}
        keep = [k for k in range(7) if mask & (1 << k)]
        for row in rows:
            key = tuple(row[k] for k in keep)
            sign = row[7]
            prev = classes.setdefault(key, row)
            if prev != row and (sign == 3 or prev[7] != sign):
                break
        else:
            return mask, len(classes), i
    raise ValueError("Inconsistent finite row indices")


def verify_category(proof):
    counts = Counter()
    require(isinstance(proof, dict) and set(proof) == {"version", "versions", "covers", "equalizers"}
            and integer(proof["version"]) and proof["version"] == 1, "Invalid native action proof")
    versions = proof["versions"]
    require(isinstance(versions, list) and len(versions) == 3 and all(
        isinstance(v, str) and re.fullmatch(r"[0-9]+([.-][0-9]+)+", v) for v in versions), "Invalid CAP versions")
    require(isinstance(proof["covers"], list) and isinstance(proof["equalizers"], list),
            "Missing finite action questions")
    seen = set()
    for p in proof["covers"]:
        require(isinstance(p, dict) and set(p) == {"rows", "mask", "unresolved", "classes", "diagrams", "uses"}
                and all(integer(p[k]) for k in ("mask", "unresolved", "classes", "diagrams", "uses"))
                and p["uses"] > 0, "Invalid action cover")
        rows = ordered_rows(p["rows"], 8)
        require(rows not in seen and all(a[:-1] != b[:-1] for a, b in zip(rows, rows[1:])),
                "Repeated native cover or polarity sample")
        seen.add(rows)
        signs = Counter(row[7] for row in rows)
        pos, neg = signs[1]+signs[3], signs[2]+signs[3]
        require(set(signs) <= {1, 2, 3} and pos and neg, "Missing cover polarity")
        mask, classes, limit = minimal(rows)
        require((p["mask"], p["unresolved"], p["classes"]) == (mask, signs[3], classes)
                and 1 <= p["diagrams"] <= limit, "Wrong native action separation")
        counts.update(cap_covers=p["uses"], cap_distinct_covers=1, cap_pairs=pos*neg*p["uses"],
                      cap_inseparable=signs[3]*p["uses"], cap_quotient_diagrams=p["diagrams"])
    seen.clear()
    for p in proof["equalizers"]:
        require(isinstance(p, dict) and set(p) == {"basis", "selected", "weights", "uses"}
                and positive(p["uses"]), "Invalid action equalizer")
        rows = ordered_rows(p["basis"], 2)
        require(rows not in seen, "Repeated native equalizer")
        seen.add(rows)
        weights, chosen = p["weights"], p["selected"]
        require(isinstance(weights, list) and len(weights) == len(rows)
                and all(integer(w) and w >= p["uses"] for w in weights), "Invalid action multiplicity")
        require(isinstance(chosen, list) and all(map(positive, chosen))
                and chosen == [i for i, (a, b) in enumerate(rows, 1) if a == b], "Wrong native agreement")
        counts.update(cap_equalizers=p["uses"], cap_distinct_equalizers=1, cap_compared=sum(weights),
                      cap_projected=len(rows), cap_agreed=sum(weights[i-1] for i in chosen))
    return counts


def verify_ticket(ticket, session, *, isolated=False):
    native = session.get("native_action_category")
    version = session.get("common_action_version", 0)
    if version < 45:
        require(native is None and (not ticket or "category" not in ticket), "Unversioned category backend")
        return Counter()
    if native is not None:
        require(isinstance(native, dict) and set(native) == {"version", "program", "binary"}
                and integer(native["version"]) and native["version"] == 1 and all(
                    isinstance(native[k], str) and re.fullmatch("[0-9a-f]{64}", native[k])
                    for k in ("program", "binary")), "Unsealed category program")
    if ticket is None:
        require(isolated, "Missing live category commitment")
        return Counter()
    require(ticket.get("version") == version and "category" in ticket
            and (native is None) == (ticket["category"] is None), "Changed category backend")
    return verify_category(ticket["category"]) if native else Counter()
