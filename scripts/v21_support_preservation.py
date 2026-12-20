"""Question about observed four-connected supports on paid public transitions."""
from collections import defaultdict
import json

from scripts.v14_public_prefix import continuous_history
from scripts.v20_target_audit import require
from tests.bench.v14_computation_process import canonical, digest
from tests.bench.v14_numeric_process import components


def anchors(frame):
    out = defaultdict(list)
    for pigment, cells in components(frame):
        left, top = map(min, zip(*cells))
        key = digest(sorted([x-left, y-top, pigment] for x, y in cells))
        out[key].append([left, top])
    return {k: sorted(v) for k, v in out.items()}


def bind_supports(pairs):
    before = [anchors(p["before"]) for p in pairs]
    roles = sorted(set.intersection(*(set(v) for v in before)))
    if not roles:
        return None
    bindings, strategies = [], []
    for r, source in zip(pairs, before, strict=True):
        final = anchors(r["after"])
        positions = [source[k] for k in roles]
        missing = []
        for key, cells in zip(roles, positions, strict=True):
            actual = {tuple(p) for p in final.get(key, ())}
            missing.append([p for p in cells if tuple(p) not in actual])
        bindings.append(dict(event=r["event"], anchors=positions, missing=missing))
        strategies.append(dict(event=r["event"], retained=[i for i, lost in enumerate(missing, 1) if not lost]))
    return dict(roles=roles, needs=[dict(support=i+1) for i in range(len(roles))],
                strategies=strategies, bindings=bindings)


def support_problems(capture):
    buckets, gaps = defaultdict(list), defaultdict(int)
    segment, previous = 0, None
    records, game, groups = capture["records"], capture["game"], capture["groups"]
    for key, row in records.items():
        event, after = row["event"], json.loads(row["response"])
        before, previous = previous, after
        if not event["action"]["id"]:
            segment += 1
            continue
        prior = event["before_ref"]
        if not before or not before["frame"] or not after["frame"]:
            segment += 1
            gaps["unread"] += 1
            continue
        if not continuous_history(event, before, after):
            segment += 1
            gaps["boundary"] += 1
            continue
        require(prior in records and json.loads(records[prior]["response"]) == before, "Nonadjacent predecessor")
        if not groups.get(key) or not groups.get(prior):
            gaps["missing_group"] += 1
            continue
        context = (segment, tuple(sorted(before["available_actions"])))
        buckets[context].append(dict(event=key, before=prior, action=event["action"],
                                     group=groups[key], prior_group=groups[prior]))
    problems, targets = [], []
    for (segment, menu), sources in sorted(buckets.items()):
        if len({canonical(r["action"]) for r in sources}) < 2:
            gaps["no_alternative"] += len(sources)
            continue
        pairs, inputs = [], []
        for r in sources:
            entries = dict(before=records[r["before"]], after=records[r["event"]])
            pairs.append(dict(event=r["event"], **{k: json.loads(v["response"])["frame"][-1]
                                                    for k, v in entries.items()}))
            inputs.append(dict(game=game, **entries))
        fixed = bind_supports(pairs)
        if not fixed:
            gaps["no_common_role"] += len(sources)
            continue
        problems.append(dict(use="support", game=game, command=None, segment=segment, menu=list(menu),
                             sources=sources, **fixed))
        # Do not give the second implementation a role key, count, binding
        # or observed loss. It reopens the original hashed response bytes.
        targets.append(dict(use="support", game=game, inputs=inputs))
    return problems, targets, dict(gaps)


def checked_bindings(problems, computed):
    keys = ("roles", "needs", "bindings", "strategies")
    for p, check in zip((p for p in problems if p["use"] == "support"), computed, strict=True):
        refs = [{k: r[k] for k in ("event", "before", "action")} for r in p["sources"]]
        expected = dict(game=p["game"], menu=p["menu"], receipts=refs, **{k: p[k] for k in keys})
        require(canonical(check) == canonical(expected), "Changed original support binding")
        require(len(set(p["roles"])) == len(p["needs"]) and p["roles"] == sorted(p["roles"]),
                "Aliased support type")
        ids = [s["event"] for s in p["sources"]]
        require(ids == [r["event"] for r in p["strategies"]] and len(ids) == len(set(ids))
                and len({canonical(r["action"]) for r in refs}) >= 2,
                "Reused support evidence")
        for r, b in zip(p["strategies"], p["bindings"], strict=True):
            require(r["event"] == b["event"] and len(b["anchors"]) == len(b["missing"]) == len(p["roles"])
                    and all(b["anchors"]) and all(set(map(tuple, lost)) <= set(map(tuple, seen))
                                                  for lost, seen in zip(b["missing"], b["anchors"], strict=True))
                    and r["retained"] == [j for j, lost in enumerate(b["missing"], 1)
                                                               if not lost], "Lost original occurrence")
