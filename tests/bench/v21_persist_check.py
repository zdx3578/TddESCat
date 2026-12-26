"""Verify each branch's signed CAP questions against its projected input and prior receipts."""

from collections import Counter
from hashlib import sha256

from tests.bench import v21_advance_compare as c
from tests.bench.v21_persist_diagrams import coordinates, projection, quotient, vectors
from tests.bench.v21_persist_past import Copies, read_cycles
from tests.bench.v21_persist_roles import basis, contact_answers, read, track_answers
from tests.bench.v21_unseen_protocol import require


def signature(role):
    return [r.number for r, _, _ in role.observed]


def evidence_held(role, image, site, value):
    width = role.width
    for r, _, _ in role.observed:
        if read(r.pixels, width, site) == read(r.result, width, site) == value:
            return True
    pose = role.decode(image)
    if role.name == "track":
        if site in pose.cells:
            if value == role.args[1]:
                return any(a.active == b.active for _, a, b in role.observed)
            if value == role.args[2]:
                return any(a.others.keys() & b.others.keys() for _, a, b in role.observed)
        return False
    offset = (site[0]-pose.active[0], site[1]-pose.active[1])
    if offset in role.mask:
        for r, a, b in role.observed:
            p = a.active[0]+offset[0], a.active[1]+offset[1]
            if a.active == b.active and read(r.pixels, width, p) == read(r.result, width, p) == value:
                return True
    return False


def diagrams(account, row, image, roles, copies, command, previous, cycles):
    sites = {}
    approved = {}
    for kind, a, b, claim in c.fields(row["diagrams"]):
        if kind in ("contact_site", "track_site"):
            name = kind.split("_")[0]
            role = roles[name]
            left = coordinates(a, image, role.width)
            right = coordinates(b, image, role.width, True)
            require(right == role.decode(image).cells, "omitted support member")
            require(name not in sites, "repeated binding")
            sites[name] = projection(account, kind, left, right, vectors(claim, 4))
            continue
        receipts = vectors(a, 3)
        value = int(b)
        outcome = tuple(map(int, claim.split(":")))
        if kind.startswith("cycle_"):
            require(kind in cycles and cycles.pop(kind) == (receipts, value), "unsourced clock residue")
            require(quotient(account, kind, receipts, value, outcome), "divergent clock")
        elif kind.startswith("period_"):
            require(copies is not None, "unbound cycle")
            pose = copies.role.decode(image)
            reference = copies.hypotheses(kind, pose, command, previous)
            require(receipts == reference and value == 1, "changed trajectory options")
            if not quotient(account, kind, receipts, value, outcome):
                approved["track"] = False
        else:
            name = kind.split("_")[0]
            require(name in roles and sites.get(name) is True, "unbound empirical question")
            if name == "contact":
                expected = contact_answers(kind, roles[name], image, command)
            else:
                expected = track_answers(kind, roles[name], image, command, copies)
            require(receipts == expected, "unfunded " + kind)
            require(name not in approved, "repeated question")
            approved[name] = quotient(account, kind, receipts, value, outcome)
    return sites, approved


def conditions(row, prior, after, roles, sites, approved, tally, refuted):
    active, evaluated = set(), set()
    stops = {"unbound", "unreadable", "disputed", "misaligned", "nonunique", "unconfirmed", "copies",
             "failed_return", "unbounded", "motion", "ambiguous", "overlap"}
    effects = {"issued", "conflict", "unmeasured", "overlap", "occluded", "unstable", "ambiguous", "opposed",
               "no_return", "busy", "boundary", "empty"}
    for name, stop, ids, content in c.fields(row["conditions"]):
        require(name in roles and name not in refuted, "reused stopped condition")
        role = roles[name]
        tally[name+"_"+stop] += 1
        if ids != "-":
            require(list(map(int, ids.split(":"))) == signature(role), "wrong evidence range")
            if stop != "bound":
                require(stop in effects and name in active and name not in evaluated, "unbound response")
                evaluated.add(name)
        else:
            require(stop in stops and content == "-" and name not in active, "missing evidence")
            refuted.add(name)
        if stop == "bound":
            require(sites.get(name) is True and name not in active, "invalid binding")
            members = coordinates(content, prior, role.width, True)
            require(members == role.decode(prior).cells, "incomplete bound support")
            active.add(name)
        elif stop in ("issued", "conflict"):
            require(name in active and approved.get(name) is True, "missing empirical permission")
            issued = coordinates(content, prior, role.width)
            require(issued, "empty issuance")
            for point, value in issued.items():
                held = value == read(prior, role.width, point)
                if held:
                    require(evidence_held(role, prior, point, value), "unsupported hold")
                tally[stop+("_held" if held else "_writes")] += 1
                if stop == "issued":
                    tally["retained" if read(after, role.width, point) == value else "superseded"] += 1
        else:
            require(content == "-", "paint after refusal")
    require(all(not ok or name in evaluated for name, ok in approved.items()), "outcome detached from support")


def verify_conditions(account, tape, index, old, path):
    item = tape[index]
    root = path[0]
    tally = Counter()
    roles = {}
    for spec in c.fields(root["basis"]):
        role = basis(spec, item, tape)
        require(role.name not in roles, "duplicate basis")
        roles[role.name] = role
        tally[role.name+"_bases"] += 1
        tally[role.name+"_readings"] += len(role.observed)
    copies = Copies(roles["track"]) if "track" in roles else None
    cycles = read_cycles(tape, item, old[0], root)
    tally["extended"] += len(c.fields(root["cycles"]))
    image = item.pixels
    refuted = set()
    for j, row in enumerate(path):
        require(not j or not row["basis"] and not row["cycles"], "new root program")
        require(j or not row["conditions"], "changed root binding")
        require(sha256(image).hexdigest() == row["before"], "not the projected image")
        command = tape[index+j].command
        previous = tape[index+j-1].command if j else None
        sites, approved = diagrams(account, row, image, roles, copies, command, previous, cycles)
        require(not cycles, "missing root cycle")
        target = bytearray(image)
        if row["net"] not in ("unknown", "hold"):
            for entry in row["net"].split():
                x, y, a, b = map(int, entry.split(","))
                require(read(target, item.width, (x, y)) == a, "altered input pixel")
                target[item.width*y+x] = b
        conditions(row, image, target, roles, sites, approved, tally, refuted)
        image = bytes(target)
    return tally
