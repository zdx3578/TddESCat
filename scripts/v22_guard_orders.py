"""Finite support and individual erasures for independently reissued read programs.

The domain is the ordered observations accepted by the original program.  In
particular a necessary test here means necessary among its certified read
bindings.  There is no intervention on the environment or search for a better
command.  This module is an observer and has no catalogue of expected tests.
"""

from scripts.v22_generated_reads import read_factor
from scripts.v22_operational import require


def cuts(prefix, row):
    """One opposing observation per test in every materialized minimal key.

    Prefix.verify_rows has already checked the uncompressed family on the
    original support.  A key with another representative is checked here even
    on the opposing row.  An unsupported cell never serves as a difference.
    """
    proof = row["conditions"]
    require(row["status"] == "known" and proof["status"] in ("factored", "complete") and
            row["support"] and row["sites"], "unsigned erasure")
    first = row["support"][0]-1
    left = prefix.samples[first]
    guards = proof["guards"]
    keys = proof["keys"]
    site = row["sites"][0]
    # An identity outcome keeps the *current* prior, not necessarily the
    # same colour that happened to be present on its supporting step.
    require((int(left.windows[-1][site-1]) if site in left.edits else row["prior"]) == row["value"],
            "support outside the prediction")
    cols = [prefix.column((a, b)) for a, b, _ in guards]
    choices = {}
    for i, (key, witnesses) in enumerate(zip(keys, proof["witnesses"], strict=True), 1):
        require(key == [k for k, _ in witnesses] and sorted(set(key)) == key, "wrong key or witness order")
        for k, w in witnesses:
            lag, slot, value = guards[k-1]
            col = cols[k-1]
            right = prefix.samples[w-1]
            require(0 < w <= len(prefix.samples) and col[first] == col[-1] == value and
                    col[w-1] not in (value, -1) and left.edits.get(site) != right.edits.get(site),
                    "erasure has no opposing event")
            other = [cols[j-1][w-1] for j in key if j != k]
            require(all(x in (-1, guards[j-1][2]) for x, j in
                        zip(other, (j for j in key if j != k), strict=True)), "opponent differs on a retained test")
            group = proof["aliases"][k-1]
            require(group[0] == guards[k-1], "detached test representative")
            if k not in choices:
                choices[k] = next((n for n, candidate in enumerate(keys, 1) if k not in candidate), None)
            alternate = choices[k]
            alias = group[1] if len(group) > 1 else None
            if alias:
                a, b, v = alias
                alt = prefix.column((a, b))
                require((a, b) != (lag, slot) and alt[first] == alt[-1] == v and alt[w-1] not in (-1, v),
                        "alias failed on an original support")
            if alternate:
                require(any(cols[j-1][w-1] not in (-1, guards[j-1][2]) for j in keys[alternate-1]),
                        "alternative key failed on the opposing observation")
            complete = -1 not in other
            status = "alias" if alias else "key" if alternate else "required" if complete else "partial"
            yield dict(key=i, guard=k, test=[lag, slot, value], observed=col[w-1], support=first+1,
                       witness=w, complete=complete, alias=alias, alternative=alternate, status=status,
                       loss="domain" if left.prior[site-1] != right.prior[site-1] else "output")


def paid_effect(row, observed):
    """Count one terminal location once, even with many source programs."""
    if observed is None:
        return dict(boundary=len(row["sites"]))
    value, prior = row["value"], row["prior"]
    good = held = 0
    for i in row["sites"]:
        actual = int(observed[i-1])
        good += actual == value
        held += actual == prior
    difference = value != prior
    n = len(row["sites"])
    return dict(correct=good, wrong=n-good, to_hold_wrong=good if difference else 0,
                to_hold_right=held if difference else 0, both_wrong=n-good-(held if difference else 0))


def _labels(values):
    table = {}
    return [table.setdefault(x, len(table)) for x in values]


def _common(a, b):
    """Connected components of the two actual partitions, without a Cartesian product."""
    parent = list(range(len(a)))

    def root(i):
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for values in (a, b):
        first = {}
        for i, v in enumerate(values):
            parent[root(i)] = root(first.setdefault(v, i))
    return _labels(map(root, range(len(a))))


def joint_order(prefix, row, key):
    """Drop either of two observed ports while holding the rest in common.

    On the shared complete support, compute the common coarsening, the two
    projections and the joint refinement.  A strict diamond requires actual
    failures in both directions.  Missing rows are reported separately.
    """
    require(len(key) >= 2 and sorted(set(key)) == key, "repeated axis or absent joint test")
    guards = row["conditions"]["guards"]
    ports = [tuple(guards[i-1][:2]) for i in key]
    require(len(set(ports)) == len(ports), "one port cannot count as two axes")
    columns = [prefix.column(p)[:-1] for p in ports]
    support, left, right = [], [], []
    for i, record in enumerate(zip(*columns, strict=True)):
        if -1 in record:
            continue
        support.append(i)
        left.append(record[:1]+record[2:])
        right.append(record[1:])
    a, b = _labels(left), _labels(right)
    joint = _labels(zip(a, b, strict=True))
    common = _common(a, b)
    for fine, coarse in ((joint, a), (joint, b), (a, common), (b, common)):
        require(not support or read_factor(fine, coarse)["status"] == "factor", "invalid recovery square")
    witnesses = []
    for k, (x, y) in enumerate(((a, b), (b, a))):
        answer = read_factor(x, y)
        if answer["status"] == "conflict":
            pair = [support[i-1] for i in answer["witness"]]
            witnesses.append(dict(retained=key[k], omitted=key[1-k],
                                  events=[prefix.samples[i].event for i in pair],
                                  values=[[col[i] for col in columns] for i in pair]))
    blocks = [len(set(seq)) for seq in (common, a, b, joint)]
    return dict(blocks=blocks, strict=len(witnesses) == 2, support=len(support), key=key,
                omitted=len(prefix.samples)-len(support), witnesses=witnesses)
