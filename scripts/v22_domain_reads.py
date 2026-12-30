"""Independent reconstruction of terminal reads on a typed subdomain.

Membership is recomputed from raw edits. Outcomes are taken directly from
paid public windows, including no-change and non-supporting observations.
Neither the learner's grouping nor its proposed guard set is trusted.
"""

from hashlib import sha256
from itertools import combinations

import numpy as np

from scripts.v22_operational import digest, require


RULE = "inseparable_terminal/full_command_and_member_prior/unanimous_two/v1"


def proof(inputs, target, outputs, value):
    # Enumerate all four restrictions independently of the native
    # obstruction search. Erasure opens every other admissible proof.
    bad = [i for i, answer in enumerate(outputs, 1) if answer != value]

    def counterexample(ports):
        return next((i for i in bad if all(inputs[i-1][j-1] == target[j-1] for j in ports)), None)

    choices = [list(k) for n in range(3) for k in combinations((1, 2), n)]
    admissible = [key for key in choices if counterexample(key) is None]
    minimal = sorted(k for k in admissible if all(not set(s) < set(k) for s in admissible))
    require(minimal and [] not in minimal, "unsupported domain proof")
    witnesses = [[[j, counterexample(set(key)-{j})] for j in key] for key in minimal]
    rebound = [next((key for key in minimal if j not in key), None) for j in (1, 2)]
    return dict(keys=minimal, witnesses=witnesses, rebound=rebound, opponents=bad)


def domain_row(prefix, sites, old, retired):
    ids = np.asarray(sites, dtype=int)-1
    n = len(prefix.samples)
    veto = old["conflict"]
    a, b = [i-1 for i in veto]
    prior = old["prior"]
    target = (prefix.command, (prior,)*len(sites))
    require(0 <= a < b < n and not prefix.ports(a, b) and
            tuple(prefix.current[ids]) == target[1], "missing old veto or member")
    inputs, outputs = [], []
    for sample in prefix.samples:
        previous = tuple(int(v) for v in sample.prior[ids])
        values = {int(v) for v in sample.windows[-1][ids]}
        require(len(values) == len(set(previous)) == 1, "incomplete domain membership")
        inputs.append((sample.command, previous))
        outputs.append(values.pop())
    require(outputs[a] != outputs[b], "erased original terminal disagreement")
    support = [i for i, key in enumerate(inputs, 1) if key == target]
    split, value = [], None
    if support:
        first = support[0]
        other = next((i for i in support if outputs[i-1] != outputs[first-1]), None)
        if other is not None:
            split = [first, other]
    if set(veto).intersection(support):
        status = "veto"
    elif split:
        status = "conflict"
    elif len(support) < 2:
        status = "singleton" if support else "no_support"
    else:
        status = "known"
        value = outputs[support[0]-1]
    program = digest([RULE, prefix.command, sites, prior, value])
    if old["id"] in retired or program in retired:
        status = "withdrawn" if old["id"] in retired else "retired"
        value = None
    return dict(caller=old["id"], sites=sites, prior=prior, veto=veto, support=support, split=split, status=status,
                program=program, value=value, proof=None if value is None else proof(inputs, target, outputs, value))


def domain_reads(prefix, issue, retired=()):
    retired = set(retired)
    samples = prefix.samples
    reads = [s.before for s in samples]+[issue["before"]]
    frame = prefix.current.reshape(-1, prefix.width)
    require(issue["seal"] == digest({k: v for k, v in issue.items() if k != "seal"}) and
            issue["extent"] == list(frame.shape) and issue["image"] == sha256(frame.tobytes(order="F")).hexdigest() and
            issue["command"] == prefix.command and issue["anchor"] == reads[0] and issue["reads"] == reads and
            len(set(reads)) == len(reads) and retired.isdisjoint(reads), "changed surface or source")
    for i, sample in enumerate(samples):
        successor = samples[i+1].prior if i+1 < len(samples) else prefix.current
        require(sample.event == reads[i+1] and sample.windows and np.array_equal(sample.windows[-1], successor),
                "discontinuous domain history")
    groups = list(prefix.groups())
    require(len(groups) == len(issue["rows"]), "missing terminal caller")
    rows = []
    for (sites, edits), old in zip(groups, issue["rows"], strict=True):
        (status, path, active, _, conflict), repairs, removed = prefix.rebound_query(edits, sites, retired)
        require((status == "inseparable") == (old["status"] == "inseparable"), "illegitimate domain question")
        if status != "inseparable":
            continue
        require(sites == old["sites"] and old["id"] == digest([sites, 0, old["prior"], None]) and
                old["value"] is None and old["path"] == path and old["support"] == [i+1 for i in active] and
                old["conflict"] == conflict and old["causes"] == [r["id"] for r in repairs] and
                old.get("withdrawn", []) == removed, "unbound terminal question")
        rows.append(domain_row(prefix, sites, old, retired))
    if not rows:
        return None
    body = dict(version=1, control=False, source=issue["seal"], before=issue["before"],
                command=prefix.command, rows=rows)
    identifier = "generated-read/domain/" + digest(body)
    require(identifier not in retired, "retired domain issue")
    return dict(body, id=identifier)


def audit_domain(prefix, issue, claim, retired=()):
    expected = domain_reads(prefix, issue, retired)
    require(digest(claim) == digest(expected), "wrong, forged or absent terminal domain prediction")
    return expected


def settle_domain(claim, frame, event):
    if claim is None:
        return None
    require(event and event != claim["before"], "detached domain answer")
    uses = []
    for row in claim["rows"]:
        if row["status"] != "known":
            continue
        actual = None if frame is None else [int(frame[i-1]) for i in row["sites"]]
        status = "unknown" if actual is None else (
            "supported" if actual == [row["value"]]*len(row["sites"]) else "refuted")
        uses.append(dict(caller=row["caller"], program=row["program"], status=status, actual=actual))
    return dict(id=claim["id"], event=event, uses=uses)
