"""Rebuild short-circuit extents and eligible single-choice neighbours."""
from itertools import groupby

from scripts.v19_method_order import read
from tests.bench.v14_computation_process import canonical, digest


def incidence(task, program):
    # Independent first stopping position. An empty list is a completed
    # comparison with zero reads. An interrupted cell has no entry.
    eq = program["op"] == "equal"
    stop = program["quantifier"] == "any"
    for j, strategy in enumerate(task["strategies"], 1):
        options = read(strategy, program["right"])
        for i, need in enumerate(task["needs"], 1):
            key = read(need, program["left"])
            witness = next((k for k, y in enumerate(options, 1) if ((key == y) == eq) == stop), None)
            value = stop if witness is not None else not stop
            yield j, i, len(options) if witness is None else witness, value


def measured_extents(task, audit):
    def conversion(path):
        return {k: v for k, v in path["program"].items() if k != "recovery"}

    lengths = []
    for program, _ in groupby(audit["paths"], key=conversion):
        lengths.extend(n for j, i, n, _ in incidence(task, program))
    partial = audit["execution"]["interrupted"]
    if partial is not None:
        for j, i, n, _ in incidence(task, partial):
            if (j, i) == (partial["row"], partial["column"]):
                break
            lengths.append(n)
    return lengths


def expected_peer(task, audit, field):
    p = audit["paths"][-1]["program"]
    names = {"quantifier": "quantifiers", "recovery": "recoveries"}
    options = audit["execution"]["generator"]["body"][names[field]]
    alternate = next((op for op in options if op != p[field]), None)
    peer = dict(field=field, alternative=alternate, attempt=None, mode="unavailable", reads=[],
                conflict=None, accepted=None)
    if alternate is None:
        return peer
    other = dict(p, **{field: alternate})
    for i, row in enumerate(audit["paths"], 1):
        if row["program"] == other:
            return dict(peer, mode="primary", attempt=i, accepted=row["accepted"])
    if field == "quantifier":
        for j, i, n, actual in incidence(task, other):
            peer["reads"].append(n)
            expected = task["needs"][i-1]["action"]["id"] not in task["strategies"][j-1]["menu"]
            if actual != expected:
                return dict(peer, mode="after_freeze", accepted=False, conflict=dict(row=j, column=i, actual=actual))
    # The only accepted recovery is the original requirement. An unchanged
    # incidence can reuse the checked lower proof, never change its outcome.
    return dict(peer, mode="after_freeze", accepted=other["recovery"] == "requirement")


def checked_pairs(task, audit):
    data = audit["pairs"]
    lengths = measured_extents(task, audit)
    seal = digest(dict(problem=audit["problem"], generator=audit["execution"]["generator"]["definition"],
                       status=audit["status"], paths=audit["paths"], interrupted=audit["execution"]["interrupted"],
                       reads=lengths))
    alternatives = []
    if audit["status"] == "verified":
        alternatives = [expected_peer(task, audit, field) for field in ("quantifier", "recovery")]
    elapsed = data.get("elapsed_ns")
    expected = dict(version=1, seal=seal, reads=lengths, elapsed_ns=elapsed, alternatives=alternatives)
    if (len(lengths) != audit["work"] or type(elapsed) is not int or elapsed < 0
            or canonical(expected) != canonical(data)):
        raise ValueError("Changed primary fold, unpaid suffix or single-field comparison")
    return data


def checked_pair_window(session, body):
    discovery = body["discovery"]
    version = session.get("method_pair_version", 0)
    marker = discovery.get("method_pair_version", 0)
    if (type(version) is not int or version not in (0, 1) or type(marker) is not int or marker != version
            or version and session.get("recursive_discovery_version") != 7):
        raise ValueError("Changed method-pair protocol")
    factors = session.get("method_factor_version", 0)
    required = factors in (1, 2) and "modifier" in discovery
    if (type(factors) is not int or factors not in (0, 1, 2) or factors and version != 1
            or required != ("factors" in discovery)
            or required and discovery["factors"].get("version", 1) != factors):
        raise ValueError("Unbound search attribution or missing comparison")
    reader = session.get("cover_reader_version", 0)
    lineage = (discovery.get("generator") or {}).get("version")
    if (type(reader) is not int or reader not in (0, 1) or reader and lineage != 3
            or bool(reader) != ("reader_revision" in discovery)):
        raise ValueError("Missing or unexpected learned reader")
    menu = discovery.get("menu", {})
    for tasks, results in ((body["preservation_problems"], discovery["methods"]),
                           (menu.get("problems", ()), menu.get("methods", ()))):
        for task, result in zip(tasks, results, strict=True):
            audit = result["audit"]
            if ("pairs" in audit) != (version == 1 and "execution" in audit):
                raise ValueError("Missing or unbound method comparison")
            attributed = required and results is menu.get("methods") and "execution" in audit
            if ("price" in audit) != attributed or ("order_reference" in audit) != (
                    attributed and audit.get("primary") == "learned_order"):
                raise ValueError("Missing or misplaced original search order")
            if "pairs" in audit:
                checked_pairs(task, audit)
