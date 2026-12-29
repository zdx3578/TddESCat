"""Compute necessary total bounds from a pre-action finite program.

The diagnostic is read-only. It does not modify a receipt, suppress an
application, or turn missing independent evidence into a paid verdict.
"""
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require


def contribution(program, row):
    sig = program["sig"]
    values = []
    for op, a, b, slot in program["code"]:
        if op == 0:
            require(1 <= a <= len(row) and not b, "foreign projection")
            v = row[a-1]
        else:
            require(0 < op <= len(sig["operations"]) and 0 < a <= len(values)
                    and 0 <= b <= len(values), "unbound expression")
            kind, _, right, result, *table = sig["operations"][op-1]
            require(slot == result and kind in (1, 2, 3) and (b == 0) == (kind == 2), "ill-typed primitive")
            x = values[a-1]
            if kind == 1:
                v = int(x == values[b-1])
            elif kind == 2:
                v = table[x]
            else:
                v = table[x*sig["sizes"][right-1]+values[b-1]]
        require(1 <= slot <= len(sig["sizes"]) and 0 <= v < sig["sizes"][slot-1], "bad finite value")
        values.append(v)
    require(all(1 <= r <= len(values) for r in program["roots"]), "foreign root")
    return [values[i-1] for i in program["roots"]]


def visible_shape(program, row):
    """Canonicalize in the visible context, even if late operands occur first."""
    sig = program["sig"]
    required = program["language"]["required"]
    nominal = program["language"]["nominal"]
    names = {}
    pattern = []
    for x, t, late in zip(row, sig["inputs"], sig["available"], strict=True):
        if late:
            continue
        if t not in required:
            pattern.append(0)
        elif t in nominal:
            atoms = names.setdefault(t, {})
            pattern.append(atoms.setdefault(x, len(atoms)))
        else:
            pattern.append(x)
    return pattern


def envelope(capability, ports):
    """A necessary interval for the sum on any nonempty subset of outputs."""
    program = capability["proof"]["program"]
    require(ports and len(ports) == len(set(ports)) and
            all(type(i) is int and 1 <= i <= len(program["roots"]) for i in ports), "invalid selected output")
    lo = hi = 0
    for group in capability["plan"]["groups"]:
        n = group["weights"]
        require(type(n) is int and n > 0, "empty or negative orbit")
        counts = []
        for index, row in enumerate(program["domain"], 1):
            if visible_shape(program, row) != group["key"]:
                continue
            # An unobserved shape can increase open, never totals.
            if index not in program["observed"]:
                counts.append(0)
            else:
                answer = contribution(program, row)
                counts.append(sum(answer[p-1] for p in ports))
        require(counts, "no possible completion")
        lo += min(counts)*n
        hi += max(counts)*n
    return lo, hi


def inspect_bounds(capability, plan, paid):
    checks = {}
    for c in plan["calls"]:
        if c["purpose"] != "aggregate":
            continue
        for n in c["members"]:
            lower, upper = envelope(capability, [n])
            key = (c["id"], n)
            require(key not in checks, "duplicate aggregate invocation")
            checks[key] = dict(id=c["id"], member=n, expected=c["expected"], generation=c["generation"],
                               lower=lower, upper=upper, excluded=not lower <= c["expected"] <= upper)
    counts = Counter()
    examples = {}
    unique = {}
    for u in paid["uses"]:
        if u["purpose"] != "aggregate":
            continue
        for member in u["members"]:
            case = checks.pop((u["id"], member))
            require(u["expected"] == case["expected"] and u["generation"] == case["generation"],
                    "unrelated count payment")
            status = u["status"]
            require(status in ("supported", "refuted", "unknown"), "missing count status")
            actual = u["actual"]
            if status != "unknown":
                require(case["lower"] <= actual <= case["upper"] and
                        (case["expected"] == actual) == (status == "supported"), "actual outside finite range")
            counts["issued"] += 1
            counts[status] += 1
            unique.setdefault(member, set()).add(case["expected"])
            if case["excluded"]:
                counts["excluded"] += 1
                counts["excluded_"+status] += 1
                counts["excluded_generation_"+str(case["generation"])] += 1
                examples.setdefault(status, dict(case, event=paid["event"], status=status, actual=actual))
    require(not checks, "unaccounted prediction")
    if len(unique) > 1 and all(len(values) == 1 for values in unique.values()):
        total = sum(next(iter(values)) for values in unique.values())
        lo, hi = envelope(capability, list(unique))
        if not lo <= total <= hi:
            counts["jointly_excluded_events"] += 1
            if not counts["excluded"]:
                counts["joint_only_events"] += 1
                examples["joint_only"] = dict(event=paid["event"], ports=sorted(unique), total=total, lower=lo, upper=hi)
    return dict(counts=dict(counts), examples=examples)


def from_verified_history(directory, *, legacy=None):
    """First reopen original public commands and verify every M1 and M4 payment."""
    from tests.bench.v22_revision_review import review_revisions
    from tests.bench.v22_gain_tasks import population

    trace = directory/"review.jsonl.gz"
    before = file_digest(trace)
    source = json.loads((directory/"frozen.json").read_bytes())
    build = Path(source["command"][-1]).parents[1]
    review_revisions(directory, population(), build, legacy=legacy)
    counts, cases = Counter(), {}
    with gzip.open(trace) as lines:
        for name in sorted(source["captures"]):
            c = Counter()
            sample = {}
            for i in range(1, 51):
                item = json.loads(next(lines))
                plan = item["issue"]
                get = inspect_bounds(plan["ticket"].get("capability"), plan["plan"], item["closed"]["receipt"])
                c.update(get["counts"])
                for k, example in get["examples"].items():
                    sample.setdefault(k, dict(example, ordinal=i))
            cases[name] = dict(counts=dict(c), examples=sample)
            counts.update(c)
        require(next(lines, None) is None, "extra historical count record")
    require(file_digest(trace) == before, "source changed during inspection")
    return dict(trace=before, cases=cases, totals=dict(counts), scope="necessary_count_bounds_only")


if __name__ == "__main__":
    import argparse
    from tests.bench.v22_revision_review import legacy_argument

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revisions", type=Path)
    legacy_argument(parser)
    args = parser.parse_args()
    print(json.dumps(from_verified_history(args.revisions, legacy=args.legacy_source), sort_keys=True, indent=2))
