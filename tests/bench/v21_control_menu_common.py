"""Small certificates for the absence of one command satisfying all registered members."""

from collections import Counter
from pathlib import Path
import subprocess

from tests.bench.v21_control_protocol import digest, require


def terms(width, roles):
    """Keep one representative of identical predicates. Minimize a refutation by deletion."""
    unique = {}
    for member, ids in enumerate(roles):
        unique.setdefault(frozenset(ids), member)
    order = sorted(unique, key=lambda row: (len(row), unique[row]))
    active = frozenset(range(width))
    path = []
    for row in order:
        if active.issubset(row) and path:
            continue
        active = active & row
        path.append(row)
        if not active:
            break
    if not active:
        for row in reversed(path.copy()):
            rest = [s for s in path if s != row]
            if rest and not frozenset.intersection(*rest):
                path.remove(row)
        for row in path:
            rest = [s for s in path if s != row]
            require(not rest or frozenset.intersection(*rest), "redundant obstruction")
    answer = frozenset(range(width))
    counts = []
    payload = [width]
    for row in path:
        payload.extend(2 if i in row else 1 for i in range(width))
        answer &= row
        counts.append(len(answer))
    require(path and answer == active and frozenset.intersection(*order) == answer,
            "predicate reduction changed the joint answer")
    claim = dict(tests=[unique[v] for v in path], distinct=len(order), sizes=counts,
                 roles=len(roles), surviving=sorted(active))
    return tuple(payload), claim


def joint(rows, gap, roots):
    table, claims = {}, []
    counts = Counter()
    for result in rows:
        groups = result["classes"]
        n = len(groups[0]["labels"])
        masks = [set() for _ in range(n)]
        for i, label in enumerate(groups):
            require(len(label["labels"]) == n, "changed goal size")
            for j in label["hits"]:
                masks[j].add(i)
        payload, claim = terms(len(groups), masks)
        require(claim["surviving"] == [i for i, c in enumerate(groups) if c["hit"]],
                "different common action")
        claim["index"] = table.setdefault(payload, len(table))
        claims.append(claim)
        counts.update(groups=1, roles=n, reduced=len(claim["tests"]), classes=len(groups))
    script = Path(__file__).with_suffix(".g")
    command = [gap, "-l", roots, "-K", "640m", "-o", "576m", "-b", "-q", "-r", "-A", "--quitonbreak",
               "--alwaystrace", script]
    text = "".join(" ".join(map(str, query))+"\n" for query in table)+"end\n"
    proc = subprocess.run(command, capture_output=True, text=True, input=text, check=True)
    header, *body = proc.stdout.splitlines()
    require(not proc.stderr and header.startswith("native ") and len(body) == len(table), "CAP control proof absent")
    projections = []
    for reply in body:
        prefix, remaining = reply.split(":")
        projections.append(dict(sizes=list(map(int, prefix.split())),
                                surviving=[int(i)-1 for i in remaining.split()]))
    for claim in claims:
        actual = projections[claim["index"]]
        require(all(claim[key] == v for key, v in actual.items()), "inconsistent member intersection")
    return dict(driver=digest(script), checker=digest(Path(__file__)), counts=counts, inputs=list(table),
                projections=projections, bindings=claims, versions=header.split()[1:])
