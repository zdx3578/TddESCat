"""Replay a six-receipt Julia exercise without reading the Julia process state."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from scripts.v22_binding_semantics import LANGUAGE
from scripts.v22_factor_uses import Review
from scripts.v22_operational import require


def wire(tables, proof):
    target = proof["certificate"]["target"]
    for program in [*proof["programs"], target["known"], target["answer"]]:
        code = ";".join(",".join(map(str, [node["symbol"], node["port"], *node["args"]])) for node in program)
        for columns, _ in tables:
            data = ["".join(str(int(bit)) for bit in col) for col in columns]
            yield "|".join([LANGUAGE, "before", "1", "1", "11", "12", "1", *data, code])


def replay(events, sink=None):
    def capture(tables, proof):
        sink.extend(wire(tables, proof))

    version = events[0]["record"]["factor_uses"]["version"]
    require(version in (6, 7, 8), "no exact binding protocol")
    review = Review(version=version, observe_binding=capture if sink is not None else None)
    counts = Counter()
    for e in events:
        record = e["record"]
        order = record["search_experiment"]
        proposal = review.prepare(order, np.asarray(e["before"], dtype=np.uint8), record)
        counts.update(review.settle(proposal, order, e["paid"], e["feedback"], e["data"], e["groups"]))
    return counts


def audit(path, export):
    data = path.read_bytes()
    events = [json.loads(line) for line in data.splitlines()]
    lines = []
    counts = replay(events, lines)
    require(counts["factor_checked"] == 6 and counts["factor_binding_generated"] == 1 and
            counts["factor_transfer_compared"] == 2 and counts["factor_transfer_frame_net"] > 0,
            "no independent use and removal")
    mutations = [
        ("version", lambda item: item["certificate"].update(language="unknown")),
        ("target", lambda item: item["certificate"]["target"].update(covered=0)),
        ("truth", lambda item: item["certificate"]["values"].__setitem__(0, 0)),
        ("alternative", lambda item: item["programs"].clear()),
        ("witness", lambda item: item["witnesses"].pop()),
        ("owner", lambda item: item["certificate"]["owners"].__setitem__(0, 0)),
        ("cost", lambda item: item.update(tested=item["tested"]+1)),
    ]
    rejected = []
    for key, change in mutations:
        tampered = deepcopy(events)
        change(tampered[3]["feedback"]["binding"]["proof"])
        try:
            replay(tampered)
        except ValueError:
            rejected.append(key)
    require(len(rejected) == len(mutations), "undetected mutation")
    require(len(lines) >= 6, "missing audited teaching table")
    if export:
        export.write_text("\n".join(lines)+"\n")
    return dict(input_sha256=sha256(data).hexdigest(), checked=counts, rejected=rejected, wires=len(lines))


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("session", type=Path)
    parser.add_argument("--wire", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.session, args.wire), sort_keys=True))
