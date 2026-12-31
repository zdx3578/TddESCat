"""Recompute eligibility and legal replay from raw publicly ordered windows."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import struct

import numpy as np

from python.compute.src.tddesc_compute.worker import digest as wire_digest
from scripts.v22_factor_edits import abstract
from scripts.v22_operational import digest, require
from scripts.v22_pure_programs import RELATION, VERSION, audit_edit, demand, verify

ARCHIVE = "1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05"


SOURCES = ("RelationEditors.jl", "PurePrograms.jl", "PureEvaluation.jl", "PureProduct.jl", "PureContracts.jl")
CODE = Path(__file__).resolve().parents[2] / "julia" / "TddESCat" / "src"
BUILD = digest([sha256((CODE / name).read_bytes()).hexdigest() for name in SOURCES])


def projection_proof(graph, role):
    nodes, uses = [], []
    for n in graph:
        op, args, out, axis = n["symbol"].split("/")
        types = ["finite/"+k for k in args.split(".") if k]
        nodes.append(dict(op=op, port=n["port"], axis=int(axis), args=n["args"], inputs=types,
                          result="finite/"+out, version=1, effect="pure"))
    for i, node in enumerate(nodes, 1):
        uses.append([dict(consumer=i+1 if i < len(nodes) else 0, port=1, sort=node["result"])])
    ports = [dict(slot=1, sort="finite/3", role=role)]
    body = dict(version=VERSION, phase="receipt", handler=RELATION, ports=ports, nodes=nodes,
                root=len(nodes), output="finite/2")
    proof = dict(status="verified", body=body, uses=uses, reads=[[1]], definition=digest(body))
    require(verify(proof) == graph, "wire mismatch")
    return proof


def observations(stream):
    while header := stream.read(28):
        game, tick, action, x, y, _, n = struct.unpack("<7i", header)
        frames = np.frombuffer(stream.read(n*4096), dtype=np.uint8).reshape(n, 64, 64)
        equal = frames[:-1] == frames[1:]
        command = (action, x, y)
        origin = digest([game, command, sha256(frames[0].tobytes(order="F")).hexdigest()])
        yield game, tick, command, origin, equal


def unary(graph, word):
    # Restrict this independent checker to a chain with one projection.
    expected = dict(symbol="input//3/0", port=1, args=[])
    require(graph and digest(graph[0]) == digest(expected), "changed projection source")
    mask = 3
    values = word
    for i, n in enumerate(graph[1:], 1):
        op = n["symbol"]
        require(digest(n) == digest(dict(symbol=op, port=0, args=[i])), "broken chain")
        if op == f"complement/{mask}/{mask}/0":
            values = [not v for v in values]
        else:
            require(mask == 3 and op == "image/3/2/1", "unsupported projection")
            mask, values = 2, [any(values)]
    require(mask == 2, "missing projection")
    return values[0]


def verify_editor(proof):
    example = dict(old=proof["weak"], replacement=proof["strong"])
    for word in ([False], [True], [False, True], [True, False]):
        require(unary(example["old"], word) == any(word)
                and unary(example["replacement"], word) == all(word), "unverified repair")
    # The two teachers use different roles but the same one table port.
    body = abstract(example, example, 1)
    require(body["occurrences"] == [1, 1, 1], "lost port sharing")
    body.update(phase="receipt", headers=[3], output=2, sorts=["finite/3"])
    claim = dict(definition=wire_digest(body), parents=proof["parents"], through=proof["through"],
                 depth=1, prior=None, lineage=[], definitions=[], roots=proof["roots"])
    require(proof["id"] == "relation-editor/"+digest(claim), "unbound editor lineage")


def audit(source, issued):
    with source.open("rb") as stream:
        require(sha256(stream.read()).hexdigest() == ARCHIVE, "wrong public input")
    counts, gains = Counter(), Counter()
    parents, seen, failures, teachings, tested = {}, set(), {}, {}, set()
    rule, proof, programs = None, None, {}
    first = None
    with source.open("rb") as stream, issued.open() as log:
        for epoch, (raw, row) in enumerate(zip(observations(stream), map(json.loads, log), strict=True), 1):
            game, tick, cmd, origin, equal = raw
            init = not np.all(equal) and np.any(equal) and len(equal) == 1
            desired = equal.all(axis=0)
            provisional = equal.any(axis=0)
            wrong = int(np.count_nonzero(desired != provisional))
            fresh, ready = origin not in seen, game in parents
            seen.add(origin)
            if init:
                parents.setdefault(game, origin)
            identity = dict(event=f"{game}/{tick}", origin=origin, cmd=cmd, epoch=epoch, fresh=fresh,
                            layers=len(equal), wrong=wrong, fixed=0, ready=ready)
            require(digest({k: row[k] for k in identity}) == digest(identity), "unproved visible words")
            if first is None and wrong:
                first = dict(game=game, tick=tick, mixed=wrong)
            counts.update(events=1, windows=len(equal), positions=desired.size, original_errors=wrong,
                          changed_events=wrong > 0, singleton=len(equal) == 1, singleton_errors=wrong*(len(equal) == 1))
            transfer = ready and fresh and rule is not None and game not in teachings
            require(bool(row["call"]) == transfer, "wrong application scope")
            if transfer:
                answer = sha256(desired.astype(np.uint8).tobytes(order="F")).hexdigest()
                if game not in programs:
                    programs[game] = [projection_proof(proof[k], game) for k in ("weak", "strong")]
                view = dict(roles=[game], phase="receipt", headers=[3], complete=True,
                            domain=[len(equal), desired.size], inputs=[equal.ravel(order="F").tolist()])
                request = demand(view, "agreement", at=2*epoch-1, parent=str(game), roots=[origin], build=BUILD)
                audit = audit_edit(*programs[game], view, request, rule)
                require(audit["before"]["status"] == "refuted" and audit["after"]["status"] == "proved"
                        and audit["after"]["output"] == digest(desired.ravel(order="F").tolist()),
                        "wrong scope or result")
                require(row["call"] == dict(rule=rule, base=wrong, output=answer, acceptance=audit["id"]),
                        "wrong editor application")
                tested.add(game)
                gains[game] += int(wrong > 0)
                counts.update(calls=1, transfer_errors_removed=wrong, transfer_events_changed=wrong > 0)
            publish = False
            if ready and fresh and rule is None and game not in teachings:
                if game not in failures:
                    if wrong:
                        failures[game] = origin
                else:
                    teachings[game] = [parents[game], failures[game], origin]
                    publish = len(teachings) == 2
            require(bool(row["publication"]) == publish, "premature correction")
            if publish:
                proof = row["publication"]
                roots = [s for group in teachings.values() for s in group]
                require(sorted(roots) == proof["roots"] and len(set(roots)) == len(roots)
                        and sorted(map(str, teachings)) == proof["parents"] and proof["through"] == 2*epoch,
                        "crossed teaching evidence")
                verify_editor(proof)
                rule = proof["id"]
    require(rule and counts["events"] == 6954 and counts["singleton_errors"] == 0, "missing repair")
    return dict(**counts, rule=rule, first=first, taught=list(teachings), heldout_parents=len(tested),
                public_roots=len(seen), corrections_by_game=gains, build=BUILD,
                without_largest_gain=gains.total()-max(gains.values(), default=0),
                artifact=sha256(issued.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("issued", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.source, args.issued), sort_keys=True))
