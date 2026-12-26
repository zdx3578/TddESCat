"""Expand the native classification onto every published target, branch and menu."""

import argparse
from collections import Counter
from pathlib import Path

from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import digest, require, save


def proof_inputs(root):
    data = read(root/"bounds.json")
    native = data["native"]
    require(native["proof"] == digest(root/"proof.json") and data["readings"] == digest(root/"openings.jsonl.gz"),
            "changed result")
    proof = read(root/"proof.json")
    entries = proof["members"]
    require(len(entries["inputs"]) == len(entries["codes"]) == native["readings"],
            "member cardinality")
    for values, code in zip(entries["inputs"], entries["codes"], strict=True):
        target, active, rival = values
        require(min(values) >= 0 and int(code) == 3*(1+(active != target))+1+(rival != target),
                "wrong physical atom")
    public = data["sdk"]
    coordinates = [(6, x, y) for y in range(public["height"]) for x in range(public["width"])]
    require(stamp(coordinates) == public["digest"] and len(coordinates) == public["count"],
            "missing command parameters")
    return data, proof, set(coordinates)


def measured(row, codes, counts):
    """Read equalizer membership in the compressed transcript, then expand all bindings."""
    q = row["target"]
    baseline = row["baseline"]
    reference = None
    for c in row["commands"]:
        if c["status"] != "continuous":
            require("readings" not in c and "hits" not in c, "a boundary is not a target answer")
            continue
        readings = c["readings"]
        require(len(readings) == len(q) and all(0 <= i < len(codes["inputs"]) for i in readings),
                "invalid reading IDs")
        counts.update(readings)
        matched = []
        actual = []
        control = []
        for pos, (obs, expected) in enumerate(zip(readings, q, strict=True)):
            b, selected, other = codes["inputs"][obs]
            require(b == expected[3], "different goal value")
            actual.append(selected)
            control.append(other)
            if int(codes["codes"][obs]) in (4, 5):
                matched.append(pos)
        if reference is None:
            reference = control
        require(reference == control and (c["command"] != baseline or actual == reference),
                "different control reading")
        require(matched == c["hits"], "incorrect target equality")
    require(reference is not None, "fixed reference absent")


def recheck(view, row, family, diagram, points):
    chosen = row["directed"]
    group = [c for c in row["commands"] if family == "observed" or c["source"] == ["old"]
             or (family == "directed" and c["command"] == chosen)]
    available = set(row["menu"])
    simple = {(k, -1, -1) for k in available if k in range(1, 6)}
    issued = {tuple(c["command"]) for c in group}
    contacts = {c for c in issued if c[0] == 6}
    legal = len(simple) + (len(points) if 6 in available else 0)
    require(len(issued) == len(group) and contacts <= points and (not contacts or 6 in available)
            and issued-contacts <= simple, "not a subset of the public menu")
    coverage = view["coverage"]
    require(coverage["allowed"] == legal and coverage["tested"] == len(issued)
            and coverage["ordinary"] == len(simple) and coverage["points"] == legal-len(simple)
            and coverage["isolated"] == int(7 in available)
            and coverage["untried_simple"] == len(simple-issued)
            and coverage["untried_click"] == legal-len(simple)-len(contacts), "misstated coverage")
    m = len(row["target"])
    opponents = [c for c in group if c["command"] == row["baseline"]]
    require(len(opponents) == 1 and opponents[0]["status"] == "continuous", "missing opponent")
    blocked = bool(opponents[0]["hits"])
    boundary = [c for c in group if c["status"] not in ("continuous", "missing")]
    missing = [c for c in group if c["status"] == "missing"]
    hits = [c["command"] for c in group if c["command"] != row["baseline"] and len(c.get("hits", ())) == m]
    truth = [blocked, bool(hits), len(issued) < legal, bool(missing), bool(boundary)]
    i = view["atom"]
    require(0 <= i < len(diagram["atoms"]) and truth == diagram["atoms"][i]
            and blocked == view["blocked"] and hits == view["hits"], "changed applicability")
    lower = not blocked and bool(hits)
    maximum = not blocked and any(truth[1:4])
    permissive = not blocked and any(truth[1:])
    code = int(lower)+2*int(maximum)+4*int(permissive)
    require(code == view["code"] == int(diagram["codes"][i]), "wrong native bound")
    return Counter(groups=1, lower=lower, upper=maximum, optimistic=permissive,
                   blocked=blocked, unknown=permissive and not lower,
                   exhausted=not permissive and not blocked, boundaries=len(boundary), missing=len(missing),
                   tested=len(issued), allowed=legal, isolated=7 in available, untried_click=coverage["untried_click"])


def check(root, out):
    data, proof, contacts = proof_inputs(root)
    families = {k: Counter() for k in ("old", "directed", "observed")}
    counts, fibers, scope = Counter(), Counter(), Counter()
    for row in records(root/"openings.jsonl.gz"):
        scope[row["status"]] += 1
        if row["status"] == "fixed":
            measured(row, proof["members"], counts)
            for family, totals in families.items():
                view = row["panels"][family]
                fibers[view["atom"]] += 1
                totals.update(recheck(view, row, family, proof["envelope"], contacts))
    require({str(k): v for k, v in counts.items()} == proof["multiplicity"] and
            {str(k): v for k, v in fibers.items()} == proof["fibers"], "binding multiplicity changed")
    for family, totals in families.items():
        require(all(v == data["totals"][family][k] for k, v in totals.items()), "aggregate mismatch")
    require(set(scope) == {"fixed", "original_boundary", "no_goal"}
            and all(data["scope"][k] == v for k, v in scope.items()), "changed denominator")
    save(out, dict(source=digest(Path(__file__)), bounds=digest(root/"bounds.json"),
                   scope=scope, families=families, bindings=sum(counts.values()), groups=sum(fibers.values())))
    print(digest(out), families["observed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    check(args.root, args.output)
