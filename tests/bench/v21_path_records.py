"""Independently reconstruct conditional paths from the root pixel binding and fixed queries."""

from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
import gzip
import json

import numpy as np

from scripts.v21_ordered import check_order
from tests.bench.v21_ordered_audit import parse_net, parse_order
from tests.bench.v21_path_freeze import ORDER_COLUMNS, anchor, commands, split
from tests.bench.v21_unseen_protocol import (
    RESET, Issue, canonical, combine, development, digest, events, require,
)


@dataclass
class Forecast:
    origin: str
    before: np.ndarray
    endpoint: np.ndarray | None
    frames: list
    count: int | None
    next: str


@dataclass
class Observation:
    number: int
    command: tuple
    menu: tuple
    prior: np.ndarray
    frames: list
    boundary: str | None
    reset: bool
    proposals: list


def interpret(row, prior, history, step, command, depth):
    require(sha256(prior.tobytes()).hexdigest() == row["before"], "projected prestate mismatch")
    ids = [int(s) for s in row["dependencies"].split(",")] if row["dependencies"] else []
    require(ids == sorted(set(ids)) and all(-depth < s < step for s in ids), "unissued reference")
    require(all(s >= 0 or s in (1-depth, 2-depth) for s in ids), "foreign speculative dependency")
    net = parse_net(row["net"])
    order = parse_order(row)
    projected = check_order(order, prior, net, row["net"] == "hold", history.keys(), command, history)
    require(all(int(s) in ids for s in order["sources"] + order["counterexamples"]), "missing phase read")
    endpoint = None
    origin = "unknown"
    if command[0] != 7 and (row["net"] != "unknown" or projected):
        origin = "ordered" if row["net"] == "unknown" else "hold" if row["net"] == "hold" else "net"
        endpoint = prior.copy()
        height, width = endpoint.shape
        for x, y, old, new in net:
            require(0 <= x < width and 0 <= y < height and endpoint[y, x] == old and old != new and 0 <= new <= 255,
                    "invalid net preimage")
            endpoint[y, x] = new
        require(not projected or np.array_equal(endpoint, projected[-1]), "alternate endpoint")
    signature = "-" if endpoint is None else sha256(endpoint.tobytes()).hexdigest()
    require(row["after"] == signature, "projected endpoint mismatch")
    return Forecast(origin, prior, endpoint, projected, order["count"], row["next"])


def boundary(previous, item, action):
    if action[0] == 7:
        return "isolated"
    if item.current[0] != "NOT_FINISHED":
        return "terminal"
    if item.current[1] != previous.current[1]:
        return "level"
    if item.current[2:] != previous.current[2:]:
        return "extent"
    return None if item.aligned else "reset_flag"


def expected_next(plan, sequence, index, menu):
    if sequence[index][0] == 7:
        return "isolated"
    if plan.endpoint is None:
        return "no_prestate"
    if index + 1 == len(sequence):
        return "complete" if len(sequence) == 5 else "tail"
    action, x, y = sequence[index + 1]
    if action == 7:
        return "next_isolated"
    if action not in menu:
        return "next_menu"
    if action == 6 and not (0 <= x < plan.before.shape[1] and 0 <= y < plan.before.shape[0]):
        return "next_extent"
    return "continue"


def selected(stream, names, identity):
    """Consume the complete published baseline, including unselected rows in a pilot."""
    full = sha256()
    header = stream.readline()
    full.update(header)
    for line in stream:
        full.update(line)
        if line.split(b"\t", 1)[0].decode() in names:
            yield line
    require(full.hexdigest() == identity, "published baseline drift")


def checked_packets(name, item, sequence, cursor, history, prior, expected, totals):
    if not sequence:
        return [], []
    packets = [cursor[k].readline() for k in ("frozen.tsv", "programs.tsv")]
    require(packets[0] == next(expected[0]), "root forecast differs from prior publication")
    require(all(split(p)[:2] == [name, str(item.step)] for p in packets), "reordered commitment")
    start = np.frombuffer(prior.image, dtype=np.uint8).reshape(prior.height, prior.width)
    plans = []
    for depth, command in enumerate(sequence, 1):
        line = cursor["paths.tsv"].readline()
        row = dict(zip(cursor["fields"], split(line), strict=True))
        require((row["capture"], int(row["step"]), int(row["depth"])) == (name, item.step, depth)
                and tuple(int(row[k]) for k in ("action", "column", "row")) == command,
                "wrong projected action")
        if depth == 1:
            require(split(packets[0])[-1] == row["net"], "root endpoint drift")
            require([row[k] for k in ORDER_COLUMNS] == split(next(expected[1])), "root ordered commitment drift")
        plan = interpret(row, start, history, item.step, command, depth)
        require(plan.next == expected_next(plan, sequence, depth-1, prior.menu), "unexpected termination")
        plans.append(plan)
        packets.append(line)
        totals["queries"] += 1
        for k in ("equalizers", "comparisons", "matches"):
            totals[k] += int(row[k])
            if depth > 1:
                totals["projected_" + k] += int(row[k])
        if plan.next != "continue":
            return plans, packets
        start = plan.endpoint
    raise ValueError("incomplete projected horizon")


def trajectory(path, cursor, expected, totals):
    name = path.name.removesuffix(".jsonl.gz")
    tape = commands(path)
    tip = combine(name.encode(), canonical(tape))
    previous = None
    history = {}
    rows = []
    restart = False
    for item in events(path):
        if isinstance(item, Issue):
            action = item.command
            if action == RESET:
                restart = True
                sequence = []
                totals["reset"] += 1
            else:
                sequence = tape[item.step-1:item.step+4]
                require(sequence and action == sequence[0], "incorrect extracted action")
                totals["dispatch"] += 1
            plans, packets = checked_packets(name, item, sequence, cursor, history, previous, expected, totals)
            tip = combine(tip, item.wire().encode(), canonical(sequence), *packets)
            require(cursor["ledger"].readline() == canonical([name, item.step, sequence, tip.hex()]) + b"\n",
                    "prefix chain disagreement")
            continue
        tip = combine(tip, item.wire().encode())
        frames = list(np.frombuffer(item.pixels, dtype=np.uint8).reshape(-1, item.height, item.width))
        if previous is None or previous.current[1] != item.current[1]:
            history.clear()
        if action != RESET:
            why = boundary(previous, item, action)
            require((why is None) == item.aligned, "inconsistent boundary")
            totals[why or "continuous"] += 1
            totals["level_changes"] += int(previous.current[1] != item.current[1])
            totals["terminal_replies"] += int(item.current[0] != "NOT_FINISHED")
            totals["menu_changes"] += int(previous.menu != item.menu)
            if item.aligned:
                history[str(item.step)] = action, plans[0].before, frames
            rows.append(Observation(item.step, action, previous.menu, plans[0].before, frames, why, restart, plans))
            restart = False
        previous = item
    require(len(rows) == len(tape), "incomplete trajectory")
    return rows


def verify(folder, experiment, ordered, receive):
    signed = json.loads((folder / "sealed.json").read_bytes())
    source = signed["source"]
    batch = source["batch"]
    reference = anchor(ordered, batch)
    require(source["reference"] == digest(ordered / batch / "manifest.json"), "changed reference")
    solver = {k: v for k, v in reference["code"].items()
              if (k.endswith(".jl") and k not in ("freeze.jl", "v21_generated_freeze.jl"))
              or k in ("v21_cap_fibers.g", "v21_cap_stream.py")}
    require(len(solver) == 50 and all(source["model"].get(k) == v for k, v in solver.items()) and
            source["policy"] == "known_commands_projected_previous_prefix_rules_v1", "different path predictor")
    required = {"identity.json", "issued.jsonl.gz", "frozen.tsv", "programs.tsv", "paths.tsv", "native.txt"}
    require(required <= signed["files"].keys() and all("/" not in k for k in signed["files"]),
            "missing or invalid signed files")
    for name, expected in signed["files"].items():
        require(digest(folder / name) == expected["sha256"], "changed commitment " + name)
    identity = json.loads((folder / "identity.json").read_bytes())
    identity.pop("launch")
    require(identity == source, "changed identity")
    files = [development(experiment, batch) / name for name in sorted(source["archives"])]
    names = {p.name.removesuffix(".jsonl.gz") for p in files}
    require(files and (signed["pilot"] or source["archives"] == reference["captures"]), "incomplete batch")
    require(all(digest(p) == source["archives"][p.name] == reference["captures"][p.name] for p in files),
            "changed public inputs")
    totals = Counter()
    with ExitStack() as stack:
        expected = [selected(stack.enter_context(gzip.open(ordered / batch / name, "rb")), names, key)
                    for name, key in (("frozen.tsv.gz", reference["frozen"]),
                                      ("ordered.tsv.gz", reference["phases"]["ordered.tsv"]))]
        cursor = {name: stack.enter_context((folder / name).open("rb"))
                  for name in ("frozen.tsv", "programs.tsv", "paths.tsv")}
        for name, handle in cursor.items():
            header = split(handle.readline())
            if name == "paths.tsv":
                fields = header
        cursor["ledger"] = stack.enter_context(gzip.open(folder / "issued.jsonl.gz", "rb"))
        cursor["fields"] = fields
        for path in files:
            receive(path.name.removesuffix(".jsonl.gz"), trajectory(path, cursor, expected, totals))
        require(all(next(stream, None) is None for stream in expected), "trailing root forecast")
        require(all(handle.read(1) == b"" for k, handle in cursor.items() if k != "fields"), "trailing prediction")
    require(all(totals[k] == v for k, v in signed["counts"].items()), "accounting mismatch")
    require(all(digest(p) == source["archives"][p.name] for p in files), "changed public inputs at exit")
    return totals
