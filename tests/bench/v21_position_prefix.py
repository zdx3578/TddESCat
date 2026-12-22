"""Reconstruct every eligible click field from the original time-ordered evidence."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v14_public_prefix import ordered_event_paths, receipt_boundary
from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_computation_process import frame_identity
from tests.bench.v14_numeric_process import components
from tests.bench.v21_role_functions import CONFIG, validate_fit, weights
import numpy as np


def require(ok, message):
    if not ok:
        raise ValueError("Position prefix " + message)


def domains(prior, prev):
    frame = prior["frame"][-1]
    w, h = len(frame[0]), len(frame)
    grouped = defaultdict(list)
    for c, cells in components(frame):
        ox, oy = min(x for x, _ in cells), min(y for _, y in cells)
        shape = sorted((x-ox, y-oy) for x, y in cells)
        grouped[c, semantic_digest(shape)].append(((ox, oy), cells))
    for (c, role), bindings in grouped.items():
        if len(bindings) != 1:
            continue
        anchor, cells = bindings[0]
        scope = dict(game=prior["game_id"], level=prior["levels_completed"], role=role, action=6, pigment=c,
                     history=[prev], size_xy=[w, h], window="last", effect="support_changed")
        yield scope, anchor, cells


def eligible(root_table):
    rows = [(xy, value) for xy, value, _, _ in root_table.values() if value is not None]
    return len({xy for xy, _ in rows}) >= 2 and len({val for _, val in rows}) == 2


def check_field(scope, origin, cells, table, row, posted):
    ox, oy = origin
    w, h = scope["size_xy"]
    require(row["scope"] == scope and row["origin"] == list(origin), "changed position scope")
    sx = max(x for x, _ in cells) - ox + 1
    sy = max(y for _, y in cells) - oy + 1
    periods = (2 * (2*w - sx) - 1, 2 * (2*h - sy) - 1)
    known = sorted(k for k, (_, value, _, _) in table.items() if value is not None)
    reads = sorted({ref for k in known for ref in table[k][2:]})
    require(known == row["training"]["known"] and reads == row["reads"], "changed or unconfirmed training roots")
    cases = [(xy, value) for xy, value, _, _ in table.values()]
    occupied = {table[k][0] for k in known}
    targets = [(x-ox, y-oy) for y in range(h) for x in range(w) if (x-ox, y-oy) not in occupied]
    require(len(targets) == row["legal"], "legal domain or support changed")
    winner = validate_fit(row["training"], row["proposal"], cases, periods, targets)
    selected = {tuple(b) for model in row["training"]["models"] for b in model["choices"]}
    collapsed = (len(selected) < 2 or
                 any(all(b[i] == 1 for b in selected) and len(occupied) < limit-1
                     for i, limit in enumerate((w, h))))
    scans = len(targets)
    if collapsed:
        scans = 0
    elif not winner and targets:
        inputs = np.array([table[k][0] for k in known])
        for b in selected:
            support = weights(np.array(targets), inputs, periods, b).sum(axis=1)
            missing = np.flatnonzero(support <= CONFIG["tolerance"] * len(cases))
            if len(missing):
                scans = min(scans, int(missing[0])+1)
    require(row["evaluated"] == scans and row["collapsed"] is collapsed, "changed pixel work")
    action = None if winner is None else {"id": 6, "x": ox + winner["point"][0], "y": oy + winner["point"][1]}
    require(action == row["action"], "unbound or aliased proposal")
    exact = None
    if posted["id"] == 6:
        p = posted["x"] - ox, posted["y"] - oy
        actual = [v for point, v in cases if point == p and v is not None]
        exact = dict(value=sum(actual), support=len(actual), ratio=sum(actual)/len(actual) if actual else None)
    require(exact == row["exact"], "unmeasured position gained exact support")
    return action


def replay(prefix, stream, seen, counts, consumer=None):
    public = Path(prefix["public"])
    game = prefix["game"]
    source = json.loads((public / "arc-source.json").read_bytes())
    pins = json.loads((Path(__file__).parents[2] / "config/official-public25-sources.json").read_bytes())
    require(source["game_id"] == game and source["environment"] == "official_offline_http"
            and source["catalog_sha256"] == pins["catalog_sha256"]
            and source["game_source_sha256"] == pins["games"][game]["source_sha256"]
            and source["metadata_sha256"] == pins["games"][game]["metadata_sha256"], "wrong public source")
    prior = None
    root = ""
    tables = defaultdict(dict)
    activated = set()
    actions = opportunities = 0
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        if event["sequence"] > prefix["limit"]:
            break
        posted = event["action"]
        code = posted["id"]
        roles = []
        if prior:
            before, obs = prior
            previous_root = root
            root = semantic_digest(dict(prefix=root, game=game.split("-")[0], levels_completed=obs["levels_completed"],
                                        state=obs["state"], frames=[frame_identity(f) for f in obs["frame"]],
                                        available_actions=obs["available_actions"], action=posted))
            if code in range(1, 7):
                actions += 1
                if 6 in obs["available_actions"]:
                    opportunities += 1
                    row = json.loads(next(stream))
                    require(row["kind"] == "trial" and row["before"] == before["event_id"], "reordered command")
                    trace = {semantic_digest(r["scope"]): r for r in row["trace"]}
                    require(len(trace) == len(row["trace"]), "repeated question")
                    roles = list(domains(obs, before["action"]["id"]))
                    for scope, origin, cells in roles:
                        key = semantic_digest(scope)
                        table = tables[key]
                        if not eligible(table):
                            continue
                        activated.add(key)
                        require(key in trace, "omitted disagreement")
                        checked = trace.pop(key)
                        proposed = check_field(scope, origin, cells, table, checked, posted)
                        counts["raw_reads"] += 1
                        counts["legal"] += checked["legal"]
                        counts["evaluated"] += checked["evaluated"]
                        counts["collapsed"] += checked["collapsed"]
                        address = (root, key)
                        answer = proposed, checked["exact"]
                        if address in seen:
                            require(seen[address] == answer, "repeated prefix changed")
                            continue
                        seen[address] = answer
                        counts["unique_reads"] += 1
                        counts["proposed"] += proposed is not None
                        counts["same_command"] += posted == proposed
                        counts["exact_support"] += bool(answer[1] and answer[1]["support"])
                    require(not trace, "invented position scope")
                    if consumer:
                        consumer(prefix, root, event, row, obs, previous_root)
        check_command_binding(public, event, game, previous=prior)
        current = public_response(public, event)
        if prior and code == 6:
            frame = obs["frame"][-1]
            require(code in obs["available_actions"] and 0 <= posted["y"] < len(frame)
                    and 0 <= posted["x"] < len(frame[0]), "unavailable command")
            readable = (receipt_boundary(event, obs, current) == "continuous" and current["state"] == "NOT_FINISHED"
                        and all(len(f) == len(frame) and all(len(v) == len(frame[0]) for v in f)
                                for f in current["frame"]))
            for scope, (ox, oy), cells in roles:
                value = None
                if readable:
                    value = any(current["frame"][-1][y][x] != scope["pigment"] for x, y in cells)
                table = tables[semantic_digest(scope)]
                require(root not in table, "duplicate contribution")
                table[root] = ((posted["x"]-ox, posted["y"]-oy), value, before["event_id"], event["event_id"])
        prior = event, current
    end = json.loads(next(stream))
    require((end["kind"], end["game"], end["opportunities"], end["actions"], end["initialized"]) ==
            ("end", game, opportunities, actions, len(activated)), "incorrect coverage")
    counts["actions"] += actions
    counts["menus"] += opportunities


def audit(stream, consumer=None):
    counts = Counter()
    seen = {}
    for line in stream:
        prefix = json.loads(line)
        require(prefix["kind"] == "prefix", "missing prefix")
        counts["prefixes"] += 1
        replay(prefix, stream, seen, counts, consumer)
    require(counts["prefixes"] > 0, "empty input")
    counts["unique_commands"] = len({ref for ref, _ in seen})
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    with args.input.open() as data:
        print(json.dumps(audit(data), sort_keys=True))
