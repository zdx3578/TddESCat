"""Verify secondary terminal proposals against an authenticated original caller."""
from collections import Counter, defaultdict
from hashlib import sha256

import numpy as np

from scripts.v22_operational import digest, require


RULE = "terminal_unavailable/repeated_same_typed_input/changed/v1"


def frontier(masks, labels, matches, prior):
    # Independent finite set calculation. A tied profile is never discarded
    # just because another branch has more examples or more matched ports.
    require(len(matches) == len(labels) == len(set(matches)) >= 2, "missing terminal matches")
    if len(set(labels)) == 1:
        if labels[0] == prior:
            return dict(mode="unchanged")
        return dict(mode="strict", value=labels[0], support=matches, keys=[])
    profiles = defaultdict(list)
    for i, key in enumerate(masks):
        profiles[frozenset(key)].append(i)
    keys = [k for k in profiles if not any(k < other for other in profiles)]
    selected = sorted(i for key in keys for i in profiles[key])
    values = {labels[i] for i in selected}
    if len(values) != 1:
        return dict(mode="conflict")
    value = values.pop()
    if value == prior:
        return dict(mode="unchanged")
    if any(len(profiles[key]) < 2 for key in keys):
        return dict(mode="insufficient")
    return dict(mode="diagnostic", value=value, keys=sorted(sorted(k) for k in keys),
                support=[matches[i] for i in selected])


def check_source(prefix, r, retired):
    sites = r["sites"]
    members, values = next(prefix.groups(focus=[sites[0]]), (None, None))
    require(sites == members, "changed original terminal group")
    (status, path, active, _, _), repairs, removed = prefix.rebound_query(values, members, retired)
    if status == "known" and values[active[0]] and values[active[0]]//256 != r["prior"]:
        status = "inapplicable"
    require(r["status"] == status and r["path"] == path and r["support"] == [i+1 for i in active] and
            [e["id"] for e in repairs] == r["causes"] and not removed and
            prefix.projection(values, r["prior"]) is None, "unbound or already served terminal request")


def candidate(prefix, r, indices, retired, counts):
    sites = r["sites"]
    require(sites and r["value"] is None and r["id"] == digest([sites, 0, r["prior"], None]) and
            all(prefix.current[k-1] == r["prior"] for k in sites), "stale terminal scope")
    if r["projection"] is not None:
        return "projected"
    if r["id"] in retired or not retired.isdisjoint(r["causes"]) or r.get("withdrawn"):
        return "withdrawn"
    if not indices:
        return "no_command"
    counts["prior_tests"] += len(indices)
    matches = [i for i in indices if prefix.samples[i-1].prior[sites[0]-1] == r["prior"]]
    if len(matches) < 2:
        return "singleton" if matches else "no_prior"
    labels, masks = [], []
    counts["outcomes"] += len(sites)*len(matches)
    for i in matches:
        s = prefix.samples[i-1]
        label = int(s.windows[-1][sites[0]-1])
        require(all(s.prior[k-1] == r["prior"] and s.windows[-1][k-1] == label for k in sites),
                "mixed terminal histories")
        labels.append(label)
    if len(set(labels)) > 1:
        for i in matches:
            mask = []
            for j, (lag, k, v) in enumerate(r["path"], 1):
                counts["guard_tests"] += 1
                observed = prefix.value(i-1, (lag, k))
                if observed < 0:
                    return "unmeasured"
                if observed == v:
                    mask.append(j)
            masks.append(mask)
    outcome = frontier(masks, labels, matches, r["prior"])
    if "value" not in outcome:
        return outcome["mode"]
    check_source(prefix, r, retired)
    keys = [[r["path"][j-1] for j in key] for key in outcome["keys"]]
    program = digest([RULE, outcome["mode"], prefix.command, sites, r["prior"], outcome["value"], keys])
    if program in retired:
        return "retired"
    return dict(caller=r["id"], matches=matches, program=program,
                **{k: r[k] for k in ("status", "sites", "prior", "causes", "path")}, **outcome)


def candidates(prefix, issue, retired=()):
    retired = set(retired)
    reads = [s.before for s in prefix.samples]+[issue["before"]]
    frame = prefix.current.reshape(-1, prefix.width)
    require(issue["command"] == prefix.command and issue["reads"] == reads and reads[0] == issue["anchor"] and
            issue["extent"] == list(frame.shape) and issue["image"] == sha256(frame.tobytes(order="F")).hexdigest() and
            issue["seal"] == digest({k: v for k, v in issue.items() if k != "seal"}) and
            len(reads) == len(set(reads)) and retired.isdisjoint(reads) and
            all(s.event == reads[i+1] for i, s in enumerate(prefix.samples)), "broken rebinding prefix")
    selected = [r for r in issue["rows"] if r["status"] in ("unseen", "inapplicable")]
    counts, rows = Counter(), []
    if selected:
        indices = [i for i, s in enumerate(prefix.samples, 1) if s.command == prefix.command]
        counts["command_tests"] = len(prefix.samples)
        for r in selected:
            answer = candidate(prefix, r, indices, retired, counts)
            mode = answer if isinstance(answer, str) else answer["mode"]
            counts[r["status"]+"."+mode] += 1
            if not isinstance(answer, str):
                rows.append(answer)
    require(len({r["caller"] for r in rows}) == len(rows), "duplicated missing terminal group")
    body = dict(version=1, control=False, source=issue["seal"], before=issue["before"], command=prefix.command,
                extent=issue["extent"], reads=reads if rows else [], counts=counts, rows=rows)
    identifier = "generated-read/rebind/"+digest(body)
    require(identifier not in retired, "retired terminal use")
    return dict(body, id=identifier)


def validate_binding(prefix, issue, claim, retired=()):
    expected = candidates(prefix, issue, retired)
    require(digest(expected) == digest(claim), "changed terminal claim")
    return expected


def settlement(claim, frame, event):
    require(event not in claim["reads"] and event != claim["before"] and
            (frame is None or frame.size == np.prod(claim["extent"])), "misaligned terminal receipt")
    uses = []
    for r in claim["rows"]:
        actual = None if frame is None else [int(frame[i-1]) for i in r["sites"]]
        status = "unknown" if actual is None else (
            "supported" if actual == [r["value"]]*len(r["sites"]) else "refuted")
        uses.append(dict(caller=r["caller"], program=r["program"], status=status, actual=actual))
    return dict(id=claim["id"], event=event, uses=uses)
