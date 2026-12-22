"""Recover public split/merge parents and memberships from the two original raster domains."""

from collections import defaultdict
import json

from scripts.v21_scoped_claims import digest


def parent_overlaps(frame, other, parents, neighbors):
    labels = {xy: n for n, (_, group) in enumerate(neighbors) for xy in group}
    for ink, cells in parents:
        changed = set()
        survivors = defaultdict(list)
        for x, y in cells:
            if other[y][x] == ink:
                survivors[labels[x, y]].append((x, y))
            else:
                changed.add((x, y))
        if changed and len(survivors) > 1:
            yield ink, cells, changed, [*survivors.values(), changed]


def partition_witness(event, phase, side, ink, cells, changed, parts, left, right):
    source = event["event_id"]
    before = event["before_ref"]
    ordinal = phase + int(side == "merge")
    members = sorted((sorted((x, y, ink) for x, y in part) for part in parts),
                     key=lambda part: json.dumps(part, separators=(",", ":")))
    grouping = digest(dict(event=source if ordinal else before, phase=ordinal, members=members))
    witness = dict(event=source, before_ref=before, phase=phase, side=side, grouping=grouping)
    action = event["action"]
    origin = "command"
    if action["id"] == 6:
        contact = action["x"], action["y"]
        origin = "contact" if contact in cells else "remote"
        if origin == "contact":
            witness["point"] = list(contact)
    actual = sorted((x, y, left[y][x], right[y][x]) for x, y in changed)
    witness["evidence"] = dict(locator=list(min(changed)), changes=digest(actual), writes=len(actual), origin=origin)
    return witness


def phase_partitions(event, prior, response, *, isolated=False):
    from scripts.v14_public_validation import transition_condition_continuous
    from tests.bench.v14_numeric_process import components, shape

    if isolated or event["action"]["id"] == 7 or not transition_condition_continuous(event, prior, response):
        return []
    left = prior["frame"][-1]
    groups = None
    rows = []
    for phase, right in enumerate(response["frame"]):
        if len(left) != len(right) or len(left[0]) != len(right[0]):
            break
        if left == right:
            continue
        if groups is None:
            groups = components(left)
        following = components(right)
        for side, a, b, parents, children in (("split", left, right, groups, following),
                                               ("merge", right, left, following, groups)):
            for ink, cells, changed, parts in parent_overlaps(a, b, parents, children):
                template = shape(ink, cells)
                x0, y0 = min(x for x, _ in cells), min(y for _, y in cells)
                witness = partition_witness(event, phase, side, ink, cells, changed, parts, left, right)
                refs = ["partition-role/" + digest([template, sorted((x-x0, y-y0) for x, y in part)])
                        for part in parts]
                rows.append(dict(witness=witness, members=sorted(refs)))
        left, groups = right, following
    return sorted(rows, key=lambda row: digest(row["witness"]))


def checked_partitions(session, decision, event, prior, response, check):
    protocol = session.get("phase_partition_version", 0)
    if type(protocol) is not int or protocol not in (0, 1) or decision.get("phase_partition_version", 0) != protocol:
        raise ValueError("Changed partition observation protocol")
    if not protocol:
        if "phase_partitions" in check:
            raise ValueError("Unversioned partition witnesses")
        return []
    if session["frozen"] or event["completion"] != "confirmed":
        raise ValueError("Unconfirmed or frozen role revision")
    expected = phase_partitions(event, prior, response, isolated="isolated_probe" in decision)
    if check.get("phase_partitions") != expected:
        raise ValueError("Partition omitted or changed a parent, member, action or phase")
    return expected
