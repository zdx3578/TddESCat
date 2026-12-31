"""Replay the read wake transcript with no access to Julia object state."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from scripts.v22_binding_obligations import open_read, settle_read
from scripts.v22_factor_bindings import verify_binding
from scripts.v22_factor_uses import Review
from scripts.v22_operational import digest, require


def scenario(visible):
    review = Review(version=8)

    def teacher(name, stamp, role):
        truth = [role == 2, role == 4]
        last = [7, 8] if role == 2 else [8, 7]
        raw = [[1, 1], [2, 2], [1, 3], [3, 1], [7, 7], last if visible else [8, 8]]
        old = [dict(symbol="input//1/0", port=1, args=[])]
        replacement = [dict(symbol="input//1/0", port=role, args=[])]
        roots = []
        for t in (stamp, stamp+2):
            j = (t+1)//2
            entries = [f"e{j}", f"g{j}"]
            roots.extend(entries)
            review.witnesses[name][t] = dict(roots=set(entries), x=dict(images=raw, sites=[1, 2]), truth=truth)
        return dict(parent=name, training=[stamp], issued=stamp+1, settled=stamp+2, old=old,
                    replacement=replacement, roots=sorted(roots), ancestor=None, predecessor=old)

    a, b = teacher("a", 5, 2), teacher("b", 9, 4)
    job = digest(["S", None, "a", "b", 7, 11, sorted(a["roots"]+b["roots"])])
    review.bindings.append((job, "S", a, b, 9, 2, True))
    return review


def replay(data):
    visible = data["visible"]
    review = scenario(visible)
    count = Counter()

    def order(n):
        return dict(anchor="e1", build="test", catalog="v", before=f"e{n}", reads=[f"e{i}" for i in range(1, n+1)])

    verify_binding(review, data["paid"], 11, True, count, order(6))
    old = open_read(review, order(6), None)
    require(digest(old) == digest(data["old"]), "wrong first read")
    if visible:
        issue = old
    else:
        settle_read(review, old, dict(id=old["id"], binding=old["binding"], state="unresolved", schema=None), count)
        require(open_read(review, order(7), None) is None, "repeated empty scan")
        prefix = [[1, 9], [1, 9]]+[[9, 1]]*4
        issue = open_read(review, order(7), prefix)
    require(digest(issue) == digest(data["issue"]), "changed active reader")
    settle_read(review, issue, data["settled"], count)
    verify_binding(review, data["emitted"], issue["at"]+1, True, count, order(6 if visible else 7))
    require(not review.waiting_reads and count["factor_binding_generated"] == 1, "unconsumed expansion")
    return count


def audit(rows):
    require([s["visible"] for s in rows] == [True, False], "missing expected scopes")
    rejected = 0
    for s in rows:
        replay(s)
        for name, field in [("issue", "columns"), ("old", "key"), ("settled", "schema"),
                            ("issue", "before"), ("issue", "sources"), ("emitted", "link")]:
            altered = deepcopy(s)
            altered[name][field] = None
            try:
                replay(altered)
            except ValueError:
                rejected += 1
    require(rejected == 12, "accepted changed wake")
    return dict(checked=len(rows), rejected=rejected)


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--issued", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit([json.loads(line) for line in args.issued.read_text().splitlines()])))
