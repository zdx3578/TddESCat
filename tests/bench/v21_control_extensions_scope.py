"""Post-registration permission analysis only. No new action is offered or scored."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v21_control_extensions_compile as contacts
from tests.bench import v21_control_extensions_dispatch as dispatch
from tests.bench import v21_control_extensions_freeze as freeze
from tests.bench.v21_control_cap_inputs import records, stamp
from tests.bench.v21_control_protocol import digest, require, save
from tests.bench.v21_target_control_terms import support


def representative(members, width):
    """Match the 4-connected colour component probe including the coordinate tie-break."""
    cells = [(i % width, i//width) for i in members]
    sx = min(x for x, _ in cells)+max(x for x, _ in cells)
    sy = min(y for _, y in cells)+max(y for _, y in cells)
    return min(cells, key=lambda p: ((2*p[0]-sx)**2 + (2*p[1]-sy)**2, *p))


def contexts(q, ledger, row):
    h, w = q["extent"]
    pixels = bytes.fromhex(q["before"])
    domains = {}
    enriched = []
    for offered in row["menu"]:
        command = tuple(offered["command"])
        code, x, y = command
        require(code == 6 and code in q["menu"] and 0 <= x < min(w, 64) and 0 <= y < min(h, 64),
                "unbound command")
        site = x+y*w
        if site not in domains:
            group = {}
            support(site, pixels, w, h, group)
            pivot = representative(group, w)
            digest_members = stamp(sorted(group))
            for i in group:
                domains[i] = (pivot, len(group), digest_members)
        pivot, area, proof = domains[site]
        enriched.append(dict(command=command, representative=(6, *pivot), at_probe=(x, y) == pivot,
                             area=area, members=proof, earlier=[e.step for e in ledger.by_command.get(command, ())]))
    return enriched


def inspect(opts):
    certificate = dispatch.gate(opts.signed, opts.verified, opts.pin)
    data, counts = [], defaultdict(Counter)
    series = contacts.openings(opts.public, opts.frozen)
    for (q, ledger, _), row, plan in zip(series, records(opts.signed/"readings.jsonl.gz"),
                                         records(opts.signed/"agenda.jsonl.gz"), strict=True):
        require(q["prefix"] == row["prefix"] == plan["prefix"] and stamp(row) == plan["readings"],
                "different intervention records")
        if not plan["branches"]:
            continue
        evidence = contexts(q, ledger, row)
        chosen = {}
        for arm in freeze.ARMS:
            index = plan["arms"][arm]
            if index is None:
                continue
            role = row["candidates"][index]
            position = evidence[role["index"]]
            covered = {c["index"] for c in row["candidates"]
                       if freeze.available(arm, c) and evidence[c["index"]]["at_probe"]}
            counts[arm].update(chosen=1, representative=position["at_probe"],
                               same_coordinate_in_history=bool(position["earlier"]),
                               eligible_representatives=len(covered),
                               alternative_required=not position["at_probe"] and bool(covered),
                               no_representative=not covered)
            chosen[arm] = dict(position, kind=role["kind"], alternatives=sorted(covered))
        data.append(dict(game=q["game"], step=q["step"], prefix=q["prefix"], candidates=chosen))
    require(len(data) == certificate["counts"]["selected"], "missing scope check")
    save(opts.output, dict(registered=opts.pin, checker=digest(Path(__file__)), counts=counts, details=data))
    print(digest(opts.output), dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("public", "frozen", "signed", "verified", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--pin", required=True)
    inspect(parser.parse_args())
