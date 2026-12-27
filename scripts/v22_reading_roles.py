"""Rebuild the actual finite response domains, including jobs with no published program."""
from collections import Counter

import numpy as np

from scripts.v22_health import identity, require
from scripts.v22_operational import (
    conflict, exposure_rows, features, legal, match, members, projection, response_frontier,
    role_scope_cuts, unique_site,
)
from scripts.v22_reader_check import generated_sections, policy_word


def role_jobs(report, history, frame, menu):
    """Enumerate by public membership and visibility, before consulting any returned offers."""
    if report["stamp"]["locked"]:
        return
    image = np.asarray(frame, dtype=np.uint8)
    source = [dict(history[key], prior=np.asarray(history[key]["prior"], dtype=np.uint8),
                   after=np.asarray(history[key]["after"], dtype=np.uint8)) for key in report["events"]]
    patterns = members(source, report.get("member_version", 1))
    palette = set(np.unique(image).tolist())
    for pattern in sorted(patterns):
        if any(c not in palette for _, _, c in pattern):
            continue
        origins = sorted(patterns[pattern])
        sites = [o for o in origins if match(image, pattern, o)]
        translated = not sites
        exposure = set()
        if translated:
            point = unique_site(image, pattern)
            if point is None:
                continue
            sites = [point]
            if report.get("translation_review"):
                exposure = exposure_rows(source, pattern, point)
        rows = []
        base = tuple(c for _, _, c in pattern)
        contrast = set()
        for r in source:
            scope = sorted(origins + sites) if r["event"] in exposure else origins
            for o in scope:
                if match(r["prior"], pattern, o):
                    rows.append((r, o))
                    if o in origins and r["command"][0] in menu:
                        contrast.add(output(pattern, r, o) == base)
        yield dict(pattern=pattern, origins=origins, locations=sites, rows=rows,
                   translated=translated, contrast=len(contrast) == 2)


def output(pattern, row, origin):
    return tuple(int(row["after"][origin[1]+y, origin[0]+x]) for x, y, _ in pattern)


def clashes(inputs, values, axes):
    """One earliest opposing pair per equivalence class, never across classes."""
    groups = {}
    for i, row in enumerate(inputs, 1):
        key = projection(row, axes)
        members_in_class = groups.setdefault(key, {})
        members_in_class.setdefault(values[i-1], i)
    return {key: list(v.values())[:2] for key, v in groups.items() if len(v) > 1}


def cuts_for(pattern, rows, inputs, values, family):
    if None in values:
        return role_scope_cuts(pattern, rows, inputs, values, family)
    return [[conflict(inputs, values, [other for other in key if other != name])
             for name in key] for key in family]


def table_for(job, history):
    pattern, rows = job["pattern"], job["rows"]
    inputs, values, _, reader, family = response_frontier(pattern, rows, history)
    actual = [output(pattern, r, o) for r, o in rows]
    initial = clashes(inputs, actual, ["command", "radius"])
    blocked = clashes(inputs, actual, sorted(inputs[0])) if None in values else {}
    atoms = [(r["event"], o) for r, o in rows]
    table = dict(inputs=inputs, values=values, reader=reader, family=family, atoms=atoms,
                 initial=initial, blocked=blocked, actual=actual)
    if all(v is None for v in values):
        return dict(table, status="blocked", pairs=list(blocked.values()))
    if not set(family[0]) & {"command", "radius", "generated", "offsets"}:
        return dict(table, status="no_action_axis")
    cuts = cuts_for(pattern, rows, inputs, values, family)
    indices = []
    for axes in family:
        index = {}
        for row, value in zip(inputs, values, strict=True):
            key = projection(row, axes)
            require(index.setdefault(key, value) == value, "conflicting family authority")
        indices.append(index)
    points = [(r["command"][1]-o[0], r["command"][2]-o[1]) for r, o in rows] if reader else []
    return dict(table, status="fitted", cuts=cuts, indices=indices, points=points,
                address_code=reader["policies"][0]["code"] if reader else None)


def read_query(pattern, table, origin, command, previous):
    """Agreement is over complete output vectors, including the held members."""
    reader = table["reader"]
    row = features(pattern, origin, command, previous)
    if reader:
        point = command[1]-origin[0], command[2]-origin[1]
        row["generated"] = policy_word(table["address_code"], pattern, point)
    missing, disputed, outputs = [], [], {}
    for j, (key, index) in enumerate(zip(table["family"], table["indices"], strict=True), 1):
        k = projection(row, key)
        if k not in index:
            missing.append(j)
        elif index[k] is None:
            disputed.append(j)
        else:
            outputs.setdefault(index[k], j)
    if len(outputs) > 1:
        disputed.extend(list(outputs.values())[:2])
    policy_missing, policy_conflict = [], []
    if reader:
        policy = generated_sections(reader, pattern, table["points"], table["values"], point)
        policy_missing = policy["missing"]
        if policy["conflict"]:
            policy_conflict = [items[0] for items in policy["claims"].values()][:2]
        if policy["answer"] is not None and policy["answer"] not in outputs:
            policy_conflict = [1]
    answer = next(iter(outputs), None) if not (missing or disputed or policy_missing or policy_conflict) else None
    return dict(primary=projection(row, table["family"][0]),
                missing=missing, disputed=disputed, missing_policy=policy_missing,
                disputed_policy=policy_conflict, answer=answer, radius=row["radius"], offsets=row["offsets"])


def inverse_commands(job, table, menu):
    """Invert one signed offset using actual members, then check all nearest ties."""
    shape = job["pattern"]
    base = tuple(p[2] for p in shape)
    generated = any("generated" in key for key in table["family"])
    seen, commands = set(), set()
    for (row, site), inputs, value in zip(job["rows"], table["inputs"], table["values"], strict=True):
        a, x, y = row["command"]
        if site not in job["origins"] or a not in menu or value is None or value == base:
            continue
        if a != 6:
            commands.add((a, -1, -1))
        elif generated:
            commands.add((6, x-site[0], y-site[1]))
        else:
            offsets = inputs["offsets"]
            if offsets in seen:
                continue
            seen.add(offsets)
            dx, dy = offsets[0]
            for u, v, _ in shape:
                command = (6, u+dx, v+dy)
                if features(shape, (0, 0), command, 0)["offsets"] == offsets:
                    commands.add(command)
    return sorted(commands)


def negative_available(job, table, image, origin, menu, previous, held):
    for (r, old), value, f in zip(job["rows"], table["values"], table["inputs"], strict=True):
        if value != held:
            continue
        a, x, y = r["command"]
        alt = (6, x-old[0]+origin[0], y-old[1]+origin[1]) if a == 6 else (a, -1, -1)
        if not legal(alt, image, menu):
            continue
        projected = read_query(job["pattern"], table, origin, alt, previous)
        if projected["answer"] == held and projected["primary"] == projection(f, table["family"][0]):
            return True
    return False


def review_roles(report, history, frame, menu):
    """Return one item per anchored fit. Attach physical row ordinals only after deriving them."""
    image = np.asarray(frame, dtype=np.uint8)
    source = {key: history[key] for key in report["events"]}
    require(len(source) == len(report["events"]) and len(source) == report["stamp"]["settled"],
            "duplicated or missing fit source")
    previous = source.get(report["stamp"]["before"], {}).get("command", (0,))[0]
    review = report.get("reading_review")
    if review is not None:
        require(type(review["version"]) is int and review["version"] == 1 and set(review) == {"version", "rows"},
                "invalid role review protocol")
    joint = report.get("joint") or {}
    programs = {i: p for i, p in enumerate(report["programs"], 1)}
    programs.update({-i: p for i, p in enumerate(joint.get("programs", ()), 1)})
    published = {tuple(map(tuple, p["pattern"])): p for p in programs.values()}
    require(len(programs) == len(published), "repeated published role")
    proposals = {}
    for o in [*report["offers"], *joint.get("rejected", ())]:
        key = programs[o["program"]]["version"], tuple(o["origin"]), tuple(o["command"])
        require(key not in proposals, "repeated directional proposal")
        proposals[key] = o
    expected = []
    work = Counter()
    for slot, job in enumerate(role_jobs(report, source, image, menu), 1):
        if not job["contrast"]:
            work["no_contrast"] += 1
            continue
        table = table_for(job, source)
        pattern = job["pattern"]
        p = published.pop(pattern, None)
        status = table["status"]
        witness = dict(slot=slot, status=status)
        work["fits" if status == "fitted" else "no_action_read"] += 1
        queries = []
        if status == "blocked":
            witness["pairs"] = table["pairs"]
        if status == "fitted":
            cuts = table["cuts"]
            extra = [] if None in table["values"] else [pair for family in cuts[1:] for pair in family]
            witness.update(extra=extra, unknown=0, conflict=0, both=0)
            if p:
                require(identity(table["atoms"]) == identity(p["atoms"]) and identity(p["origins"]) == identity(job["origins"])
                        and identity(p["alternatives"]) == identity(table["family"])
                        and p["axes"] == p["alternatives"][0], "stale role source or missing competing family")
                require(((review is None and "scope_deletions" not in p) or
                         identity(p.get("scope_deletions", [])) == identity(cuts if None in table["values"] else []))
                        and p["deletions"] == [conflict(table["inputs"], table["values"], [a for a in p["axes"] if a != name])
                                               for name in p["axes"]], "missing role deletion")
                body = {k: p[k] for k in ("pattern", "origins", "alternatives", "axes", "exposure", "reader",
                                         "scope_deletions", "axis_agreement", "membership") if k in p}
                table["version"] = identity(dict(program=body, atoms=table["atoms"]))
                require(p["version"] == table["version"],
                        "stale role version")
                policy = dict(p.get("reader") or {})
                policy.pop("agreement", None)
                require(policy == (table["reader"] or {}), "changed directional programs")
            commands = inverse_commands(job, table, menu)
            held = tuple(c for _, _, c in pattern)
            supported = {(projection(f, table["family"][0]), f["command"])
                         for f, v in zip(table["inputs"], table["values"], strict=True)
                         if v is not None and v != held}
            for origin in job["locations"]:
                rival = negative_available(job, table, image, origin, menu, previous, held)
                for a, u, v in commands:
                    cmd = (a, u+origin[0], v+origin[1]) if a == 6 else (a, u, v)
                    if not legal(cmd, image, menu):
                        continue
                    result = read_query(pattern, table, origin, cmd, previous)
                    if result["missing"] or result["disputed"]:
                        reason = ("both" if result["missing"] and result["disputed"] else
                                  "unknown" if result["missing"] else "conflict")
                        witness[reason] += 1
                    offered = proposals.pop((p["version"], origin, cmd), None) if p else None
                    eligible = rival and result["answer"] is not None and result["answer"] != held and (
                        result["primary"], a) in supported
                    require(eligible == bool(offered), "missing or foreign eligible role consumer")
                    if offered:
                        require(result["answer"] is not None, "conflicting or missing reader released")
                        targets = [(origin[0]+x, origin[1]+y, old, new)
                                   for (x, y, old), new in zip(pattern, result["answer"], strict=True)]
                        require(identity(targets) == offered["target"], "directional result lost target members")
                    queries.append(dict(command=cmd, origin=origin, offer=offered, **result))
        else:
            require(p is None, "role published on unavailable domain")
        expected.append(witness)
        yield dict(slot=slot, job=job, table=table, program=p, queries=queries, declared=review is not None)
    require(not proposals and not published, "foreign or unsupported role proposal")
    if review is not None:
        require(identity(review["rows"]) == identity(expected), "missing or altered competition or blocked role witness")
    for name in ("fits", "no_action_read"):
        require(work[name] == report["counts"].get(name, 0), "missing role producer "+name)
