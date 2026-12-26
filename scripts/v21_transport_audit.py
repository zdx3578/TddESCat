"""Rebind the Julia operator against the original public prefix, independently of its ticket."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from scripts.v21_dimension_program import identify, require
from scripts.v21_rebound_actions import candidates, learned_roles, ports

LIBRARY = Path(__file__).resolve().parents[1]/"julia/TddESCat/src/TransportLibrary.json"


@lru_cache(maxsize=1)
def compiled_catalog():
    raw = LIBRARY.read_bytes()
    library = json.loads(raw)
    require(library["version"] == 1 and "*" in library["exclusions"], "invalid transport vocabulary")
    for label, policy in library["exclusions"].items():
        require(identify({k: v for k, v in policy.items() if k != "digest"}) == policy["digest"],
                "changed policy content")
        require(policy["guard"]["when"] == {"experienced": False}
                and policy["guard"]["suppliers"] and label not in policy["guard"]["suppliers"],
                "invalid learned guard")
        seen = set()
        for item in policy["operators"]:
            a, b = item["ports"]
            require(len(set(item["suppliers"])) >= 2 and label not in item["suppliers"]
                    and (a, b) not in seen and a in range(5) and b in range(5) and item["power"] in range(4),
                    "unverified reciprocal command")
            seen.add((a, b))
    return sha256(raw).hexdigest(), library["exclusions"]


def contract():
    return dict(version=1, library=compiled_catalog()[0])


def projection(game):
    library, plans = compiled_catalog()
    key = sha256(game.split("-")[0].encode()).hexdigest()
    return library, plans.get(key, plans["*"])


def expand(p, width, before):
    def site(i):
        return [i % width, i//width]

    return dict(offset=list(p.role.offset), delta=list(p.delta),
                members=sorted(map(site, p.role.members)),
                changes=sorted([*site(i), before[i], v] for i, v in p.edits))


def agreement(ticket, items):
    """Every selected member read must have gone through the native equalizer."""
    proof = ticket["category"]
    if proof is None:
        return
    expected = Counter((e[2], e[2]) for item in items for e in item["changes"])
    observed = Counter()
    for eq in proof["equalizers"]:
        for index in eq["selected"]:
            observed[tuple(eq["basis"][index-1])] += eq["weights"][index-1]
    require(expected <= observed, "missing native target readings")


def original_domain(ticket, final):
    proof = ticket["transport"]
    if proof is None:
        return final
    extra = set(map(tuple, proof["extra"]))
    require(len(extra) == len(proof["extra"]) and (extra or proof["version"] == 2) and extra <= final, "uncommitted transport claims")
    return final-extra


class TransportAudit:
    """Isolation breaks a trajectory. It does not unlearn independent command experience."""
    def __init__(self):
        self.experienced = set()
        self.previous = None

    def prepare(self, ticket, game, key, screen, width, raw, command):
        if not ticket or ticket.get("version", 0) < 48:
            return
        require("transport" in ticket, "missing transport commitment")
        prediction = ticket["forecast"]
        require(tuple(prediction["command"]) == command, "mismatched transport command")
        net = [tuple(row[1:]) for row in prediction["edits"] if row[0] == 0]
        require(len(net) == len({row[:2] for row in net}) == prediction["predicted"], "overlapping net")
        proof = ticket["transport"]
        original = original_domain(ticket, set(net))
        if proof is not None and proof["version"] == 2:
            from tests.bench.v22_transfer_audit import verify_assignment
            return verify_assignment(ticket, command, original, set(net), screen, width)
        menu = ports(raw)
        if (command in self.experienced or self.previous is None or self.previous[0] != key
                or prediction["expects_empty"] or command[0] not in menu):
            require(proof is None, "transport outside its precondition")
            return
        event, start, old, before = self.previous
        require(len(before) == len(screen), "invalid prior transport extent")
        library, policy = projection(game)
        table = {tuple(p["ports"]): p for p in policy["operators"]}
        base = {y*width+x: v for x, y, _, v in original}
        roles = learned_roles(before, screen, width, event, old)
        bound = candidates(roles, menu, command, screen, width, base, {k: p["power"] for k, p in table.items()})
        if not bound:
            require(proof is None, "unsupported transport")
            return
        programs = [table[p.ports] for p in bound]
        items = sorted([expand(p, width, screen) for p in bound], key=lambda i: i["members"][0])
        extra = sorted({tuple(e) for i in items for e in i["changes"]}-original)
        if ticket["version"] >= 53 and ticket.get("registration"):
            import numpy as np
            from scripts.v21_viewport_audit import checked_domain
            unknown = checked_domain(np.frombuffer(screen, np.uint8).reshape(-1, width), ticket)["unknown"]
            if any(unknown[y, x] for x, y, _, _ in extra):
                require(proof is None, "transfer into unobserved scenery")
                return
        require(proof is not None and {start, event} <= set(ticket["reads"]),
                "missing transport or evidence")
        expected = dict(version=1, library=library, policy=policy["digest"], guard=policy["guard"]["proof"],
                        source=event, start=start, previous=list(old), program=programs[0]["proof"],
                        ports=programs[0]["ports"], power=programs[0]["power"], items=items,
                        extra=list(map(list, extra)))
        require(identify(proof) == identify(expected), "altered public transport")
        require(not any(tuple(row[1:]) in extra for row in prediction["confirmed"]), "premature confirmation")
        agreement(ticket, items)

    def observe(self, command, start, key, screen, aligned):
        if aligned:
            self.experienced.add(command)
            self.previous = (key, start, command, screen)
        else:
            self.previous = None


def check_settlement(ticket, settled, aligned, width, result):
    if not ticket or ticket.get("version", 0) < 48:
        return
    proof = ticket["transport"]
    expected = None
    if proof is not None:
        expected = dict(status="boundary", program=proof["program"])
        if aligned:
            def matched(e):
                return result[e[1]*width+e[0]] == e[3]
            expected.update(status="settled", hits=sum(map(matched, proof["extra"])),
                            added=len(proof["extra"]),
                            confirmed=[all(map(matched, record["changes"])) for record in proof["items"]])
    require(settled and "transport" in settled and identify(settled["transport"]) == identify(expected),
            "changed transport outcome")
